"""Direct (non-dbt) bypass for metric queries.

dbt-metricflow has no MySQL support, so metrics whose data source is MySQL are
executed through the ontology SQL compiler (OntologySqlCompiler) plus a
SQLAlchemy engine instead of dbt. PostgreSQL data sources can take the same
bypass: DIRECT_METRIC_BYPASS_TYPES lists the served data source types
(default 'mysql', e.g. 'mysql,postgresql' enables pgsql).

Any metric is recursively decomposed into leaf measure queries. Leaves are
normally aggregated by the request group-by; aggregate topics first probe the
materialized value and use that SQL only when a request group contains multiple
rows. Ratio / derived / cumulative semantics are combined in Python, aligning
rows on group-by key tuples. Data sources outside DIRECT_METRIC_BYPASS_TYPES
are not handled here: the public entry returns None and the caller falls through
to the dbt path.
"""

import ast
import calendar
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as dt_time, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import Engine
from starlette.concurrency import run_in_threadpool

from watchmen_auth import PrincipalService
from watchmen_model.admin import (
	DerivedAttribute, PhysicalTableMapping, TopicType, VirtualObject, VirtualObjectAttribute, VirtualOntology)
from watchmen_model.system import DataSource, DataSourceParam, DataSourceType
from watchmen_rest.util import raise_400

from watchmen_metricflow.model.metric_request import MetricQueryRequest
from watchmen_metricflow.model.metric_response import MetricFlowResponse
from watchmen_metricflow.model.dimension_response import (
	DimensionInfo, DimensionListResponse, MetricInfo, MetricListResponse)
from watchmen_metricflow.model.metrics import (
	MeasureReference, Metric, MetricRef, MetricType, MetricTypeParams, OffsetWindow)
from watchmen_metricflow.model.semantic import (
	AggregationType, Dimension, DimensionType, Measure, NodeRelation, SemanticModel,
	SemanticModelSourceType, TimeGranularity)
from watchmen_metricflow.ontology.engine_provider import OntologyRdsEngineProvider
from watchmen_metricflow.ontology.factor_type_resolver import FactorTypeResolver
from watchmen_metricflow.ontology.schema import OntologyGroupBy, OntologyOrderBy, OntologyQueryRequest
from watchmen_metricflow.ontology.security_layer import OntologySecurityLayer
from watchmen_metricflow.ontology.sql_compiler import OntologySqlCompiler
from watchmen_metricflow.ontology.table_factory import OntologyTableFactory
from watchmen_metricflow.service.meta_service import (
	get_data_source_service, get_topic_service, load_metric_meta_cached,
	normalize_metric, normalize_semantic_model)
from watchmen_metricflow.settings import ask_direct_bypass_types
from watchmen_metricflow.util.trans import trans_readonly

_GRANULARITIES = ('day', 'week', 'month', 'quarter', 'year')

logger = logging.getLogger(__name__)


def _decline(reasons: Optional[List[str]], reason: str) -> None:
	"""Log a bypass decline and record the reason for the caller to surface."""
	logger.info(f'Direct bypass declined: {reason}')
	if reasons is not None:
		reasons.append(reason)

_AGGREGATE_MAP = {
	AggregationType.COUNT.value: 'count',
	AggregationType.COUNT_DISTINCT.value: 'count_distinct',
	AggregationType.SUM.value: 'sum',
	AggregationType.AVERAGE.value: 'avg',
	AggregationType.MIN.value: 'min',
	AggregationType.MAX.value: 'max',
}

_OPERATOR_MAP = {
	'=': 'eq', '!=': 'ne', '>': 'gt', '>=': 'gte', '<': 'lt', '<=': 'lte', 'IN': 'in',
}

# {{ Dimension('name') }} / {{ Entity('name') }} / {{ TimeDimension('name', 'granularity') }}
# / {{ Metric('name') }} for post-aggregation measure filters
_WHERE_CONDITION_PATTERN = re.compile(
	r'^\s*\{\{\s*(Dimension|Entity|TimeDimension|Metric)\s*\(\s*[\'"]([^\'"]+)[\'"]'
	r'(?:\s*,\s*[\'"][^\'"]*[\'"])*\s*\)\s*\}\}\s*(=|!=|>=|<=|>|<|IN)\s*(.+?)\s*$',
	re.IGNORECASE)


# =============================================================================
# Bypass detection
# =============================================================================

class DirectModelSource:
	"""How one semantic model maps to a bypassed physical table."""

	def __init__(
			self, key: str, table_ref: str, data_source_id: Optional[str] = None,
			node_relation: Optional[NodeRelation] = None, aggregate_topic: bool = False) -> None:
		# connection identity; all models in one query must share the same key
		self.key = key
		# PhysicalTableMapping.topicName; raw:-prefixed for DB_DIRECT relations;
		# ``schema.table`` for pg so the table resolves outside search_path
		self.table_ref = table_ref
		self.data_source_id = data_source_id
		self.node_relation = node_relation
		self.aggregate_topic = aggregate_topic


class DirectQueryContext:
	"""Resolved context for a metric that can bypass dbt and query its data source directly."""

	def __init__(
			self, metric: Metric, metrics_by_name: Dict[str, Metric],
			semantic_models: List[SemanticModel], measure_models: Dict[str, SemanticModel],
			model_sources: Dict[str, DirectModelSource]) -> None:
		self.metric = metric
		self.metrics_by_name = metrics_by_name
		self.semantic_models = semantic_models
		# measure name -> owning semantic model
		self.measure_models = measure_models
		# semantic model name -> bypassed source binding
		self.model_sources = model_sources
		self.binding = next(iter(model_sources.values()))


def _metric_type_value(metric: Metric) -> str:
	metric_type = metric.type
	return metric_type.value if isinstance(metric_type, MetricType) else str(metric_type)


def _source_type_value(model: SemanticModel) -> Optional[str]:
	source_type = model.sourceType
	if isinstance(source_type, SemanticModelSourceType):
		return source_type.value
	return source_type


def _collect_tree_measures(
		metric_name: str, metrics_by_name: Dict[str, Metric], visited: set, out: set) -> bool:
	"""Collect measure names referenced (transitively) by a metric.

	Returns False when a referenced name is neither a known measure nor a known
	metric (the dbt path then owns the error reporting).
	"""
	metric = metrics_by_name.get(metric_name)
	if metric is None:
		return False
	if metric_name in visited:
		return True
	visited.add(metric_name)
	params = metric.type_params
	metric_type = _metric_type_value(metric)
	# measure-position refs are measure names by definition and are collected
	# as-is; a metric of the same name (e.g. auto-created from create_metric)
	# must not shadow them; metric-position refs recurse into the metric tree
	measure_refs: List[MeasureReference] = []
	direct_measures: List[MeasureReference] = []
	if metric_type == MetricType.SIMPLE.value:
		if params and params.measure:
			direct_measures.append(params.measure)
	elif metric_type == MetricType.CUMULATIVE.value:
		if params and params.measure:
			direct_measures.append(params.measure)
		# the metric UI saves cumulative metrics with their base under
		# cumulative_type_params (measure or metric), leaving params.measure empty
		cumulative_params = params.cumulative_type_params if params else None
		if cumulative_params is not None:
			if cumulative_params.measure is not None and cumulative_params.measure.name:
				direct_measures.append(cumulative_params.measure)
			if cumulative_params.metric is not None and cumulative_params.metric.name:
				base_name = cumulative_params.metric.name
				if base_name in metrics_by_name:
					if not _collect_tree_measures(base_name, metrics_by_name, visited, out):
						return False
				else:
					# tolerate a measure name placed under cumulative_type_params.metric
					direct_measures.append(cumulative_params.metric)
	elif metric_type == MetricType.RATIO.value:
		measure_refs = [ref for ref in (params.numerator, params.denominator) if ref]
	elif metric_type == MetricType.DERIVED.value:
		for ref in (params.metrics or []):
			if ref.name and ref.name in metrics_by_name:
				if not _collect_tree_measures(ref.name, metrics_by_name, visited, out):
					return False
			elif ref.name:
				# derived refs must be metrics; unknown names fail the bypass
				return False
		direct_measures = list(params.input_measures or [])
	for ref in direct_measures:
		if ref is None or not ref.name:
			continue
		out.add(ref.name)
	for ref in measure_refs:
		if ref is None or not ref.name:
			continue
		if ref.name in metrics_by_name:
			if not _collect_tree_measures(ref.name, metrics_by_name, visited, out):
				return False
		else:
			out.add(ref.name)
	return True


# normalization lives in meta_service (applied once by load_metric_meta_cached);
# kept as module aliases for backward compatibility within this module
_normalize_semantic_model = normalize_semantic_model
_normalize_metric = normalize_metric


def _data_source_type_value(value: Any) -> str:
	"""Lowercase DataSourceType value of either an enum member or a raw string."""
	return (value.value if isinstance(value, DataSourceType) else str(value)).strip().lower()


def _data_source_schema(data_source: DataSource) -> Optional[str]:
	"""The ``schema`` param of a data source, e.g. required to qualify pg tables."""
	for param in (data_source.params or []):
		name = getattr(param, 'name', None)
		value = getattr(param, 'value', None)
		if name and name.strip().lower() == 'schema' and value and value.strip():
			return value.strip()
	return None


def resolve_direct_context(
		metric: Metric, metrics: List[Metric], semantic_models: List[SemanticModel],
		binding_resolver: Callable[[SemanticModel], Optional[DirectModelSource]],
		decline_reasons: Optional[List[str]] = None
) -> Optional[DirectQueryContext]:
	"""Decide whether a metric can bypass dbt and run against its data source directly.

	Returns None when any measure in the metric's reference chain resolves to a
	data source outside DIRECT_METRIC_BYPASS_TYPES, a different data source than
	the other measures, or cannot be resolved at all. Decline reasons are logged
	and, when `decline_reasons` is given, appended there for the caller to surface.
	"""
	_normalize_metric(metric)
	metrics_by_name = {item.name: _normalize_metric(item) for item in metrics}
	measure_models: Dict[str, SemanticModel] = {}
	for model in semantic_models:
		for measure in _normalize_semantic_model(model).measures:
			# dbt errors out on duplicate measure names across models; the direct
			# path keeps the first binding but at least surfaces the ambiguity
			if measure.name in measure_models and measure_models[measure.name] is not model:
				logger.warning(
					f'Measure [{measure.name}] is defined in both semantic model '
					f'[{measure_models[measure.name].name}] and [{model.name}]; the first one wins.')
			measure_models.setdefault(measure.name, model)
	measure_names: set = set()
	if not _collect_tree_measures(metric.name, metrics_by_name, set(), measure_names):
		_decline(decline_reasons, f'metric [{metric.name}] reference chain contains '
		                          f'an unknown metric reference.')
		return None
	if not measure_names:
		_decline(decline_reasons, f'metric [{metric.name}] references no measures '
		                          f'(type=[{_metric_type_value(metric)}], '
		                          f'type_params=[{metric.type_params}]).')
		return None
	model_sources: Dict[str, DirectModelSource] = {}
	for name in measure_names:
		model = measure_models.get(name)
		if model is None:
			_decline(decline_reasons, f'measure [{name}] of metric [{metric.name}] '
			                          f'is not defined in any semantic model.')
			return None
		if model.name in model_sources:
			continue
		source = binding_resolver(model)
		if source is None:
			_decline(decline_reasons, f'semantic model [{model.name}] of metric [{metric.name}] '
			                          f'does not resolve to a bypass-enabled data source.')
			return None
		model_sources[model.name] = source
	if len({source.key for source in model_sources.values()}) != 1:
		# measures spread over different connections are not supported
		_decline(decline_reasons, f'measures of metric [{metric.name}] '
		                          f'spread over multiple data sources.')
		return None
	return DirectQueryContext(metric, metrics_by_name, semantic_models, measure_models, model_sources)


def _relation_table_name(relation_name: str) -> str:
	"""Take the table part of a dbt relation name (schema.table / `schema`.`table`)."""
	parts = [part.strip().strip('`"[]') for part in (relation_name or '').split('.') if part.strip()]
	if not parts:
		raise_400(f'Invalid relation name [{relation_name}] on DB_DIRECT semantic model.')
	return parts[-1]


def _production_binding_resolver(
		principal_service: PrincipalService
) -> Callable[[SemanticModel], Optional[DirectModelSource]]:
	bypass_types = ask_direct_bypass_types()
	topic_service = get_topic_service(principal_service)
	data_source_service = get_data_source_service(principal_service)
	# memoize meta lookups: several models of one query typically share the same
	# topic/data source, and find_by_id opens a meta transaction per call
	topic_cache: Dict[str, Any] = {}
	data_source_cache: Dict[str, Any] = {}

	def find_topic(topic_id: str):
		if topic_id not in topic_cache:
			topic_cache[topic_id] = trans_readonly(topic_service, lambda: topic_service.find_by_id(topic_id))
		return topic_cache[topic_id]

	def find_data_source(data_source_id: str):
		if data_source_id not in data_source_cache:
			data_source_cache[data_source_id] = trans_readonly(
				data_source_service, lambda: data_source_service.find_by_id(data_source_id))
		return data_source_cache[data_source_id]

	def resolver(model: SemanticModel) -> Optional[DirectModelSource]:
		source_type = _source_type_value(model)
		if source_type == SemanticModelSourceType.TOPIC.value:
			topic = find_topic(model.topicId)
			if topic is None:
				return None
			data_source = find_data_source(topic.dataSourceId)
			if data_source is None \
					or _data_source_type_value(data_source.dataSourceType) not in bypass_types:
				return None
			table_name = topic.name.strip().lower()
			# pg/oracle have no per-connection default database: qualify the topic
			# table with the schema configured on the data source (oracle falls
			# back to the username, same as the dbt profile in build_profile)
			data_source_type = _data_source_type_value(data_source.dataSourceType)
			schema = None
			if data_source_type == DataSourceType.POSTGRESQL.value:
				schema = _data_source_schema(data_source)
			elif data_source_type == DataSourceType.ORACLE.value:
				schema = _data_source_schema(data_source) or data_source.username
			if schema:
				table_name = f'{schema.strip()}.{table_name}'
			# physical table follows the topic storage convention topic_{name}
			return DirectModelSource(
				key=f'datasource:{topic.dataSourceId}',
				table_ref=table_name,
				data_source_id=topic.dataSourceId,
				aggregate_topic=getattr(topic, 'type', None) == TopicType.AGGREGATE)
		if source_type == SemanticModelSourceType.DB_DIRECT.value:
			node_relation = model.node_relation
			if isinstance(node_relation, dict):
				node_relation = NodeRelation.model_validate(node_relation)
			database_type = (node_relation.databaseType or '').lower()
			if database_type not in bypass_types:
				return None
			table_part = _relation_table_name(node_relation.relation_name)
			# qualify with the relation's schema so pg/oracle resolve the table
			# (oracle falls back to the username, its default schema); other
			# dialects keep the connection default, as before
			schema_name = ''
			if database_type == DataSourceType.POSTGRESQL.value:
				schema_name = (node_relation.schema_name or '').strip()
			elif database_type == DataSourceType.ORACLE.value:
				schema_name = (node_relation.schema_name or '').strip() \
				              or (node_relation.username or '').strip()
			if schema_name:
				table_part = f'{schema_name}.{table_part}'
			return DirectModelSource(
				key=f'node:{node_relation.host}:{node_relation.port}:{node_relation.database}',
				table_ref=OntologyTableFactory.EXPLICIT_TABLE_PREFIX + table_part,
				node_relation=node_relation)
		return None

	return resolver


# =============================================================================
# MetricFlow where DSL parsing
# =============================================================================

def _split_outside_quotes(text: str, separator_pattern: re.Pattern) -> List[str]:
	"""Split text on a separator regex, ignoring matches inside quotes."""
	parts: List[str] = []
	buffer: List[str] = []
	quote: Optional[str] = None
	index = 0
	while index < len(text):
		ch = text[index]
		if quote is not None:
			buffer.append(ch)
			if ch == quote:
				if index + 1 < len(text) and text[index + 1] == quote:
					buffer.append(text[index + 1])
					index += 2
					continue
				quote = None
			index += 1
			continue
		if ch in ('\'', '"'):
			quote = ch
			buffer.append(ch)
			index += 1
			continue
		match = separator_pattern.match(text, index)
		if match is not None:
			parts.append(''.join(buffer))
			buffer = []
			index = match.end()
			continue
		buffer.append(ch)
		index += 1
	parts.append(''.join(buffer))
	return parts


_AND_SPLIT_PATTERN = re.compile(r'\s+and\s+', re.IGNORECASE)
_CSV_SPLIT_PATTERN = re.compile(r'\s*,\s*')


def _parse_scalar_value(raw: str, where: str) -> Any:
	raw = raw.strip()
	if len(raw) >= 2 and raw[0] in ('\'', '"') and raw[-1] == raw[0]:
		quote = raw[0]
		return raw[1:-1].replace(quote * 2, quote)
	lower = raw.lower()
	if lower == 'true':
		return True
	if lower == 'false':
		return False
	try:
		return int(raw)
	except ValueError:
		pass
	try:
		return float(raw)
	except ValueError:
		pass
	raise_400(f'Unsupported filter value [{raw}] in where clause [{where}].')


def _parse_where_value(raw: str, where: str) -> Any:
	raw = raw.strip()
	if raw.startswith('(') and raw.endswith(')'):
		inner = raw[1:-1].strip()
		if not inner:
			raise_400(f'Empty IN list in where clause [{where}].')
		return [_parse_scalar_value(item, where) for item in _split_outside_quotes(inner, _CSV_SPLIT_PATTERN)]
	return _parse_scalar_value(raw, where)


def parse_where_conditions(where: Optional[str]) -> List[Tuple[str, str, str, Any]]:
	"""Parse where DSL into (reference type, name, operator, value) tuples."""
	if where is None or len(where.strip()) == 0:
		return []
	conditions: List[Tuple[str, str, str, Any]] = []
	for part in _split_outside_quotes(where, _AND_SPLIT_PATTERN):
		match = _WHERE_CONDITION_PATTERN.match(part)
		if match is None:
			raise_400(f'Unsupported where clause [{part.strip()}] in [{where}].')
		operator = _OPERATOR_MAP[match.group(3).upper()]
		value = _parse_where_value(match.group(4), where)
		conditions.append((match.group(1).lower(), match.group(2), operator, value))
	return conditions


def parse_where_filters(where: Optional[str]) -> List[Tuple[str, str, Any]]:
	"""Parse row-level dimension/entity/time conditions; metric conditions are handled after aggregation."""
	return [(name, operator, value) for kind, name, operator, value in parse_where_conditions(where)
	        if kind != 'metric']


def parse_measure_filters(where: Optional[str]) -> List[Tuple[str, str, Any]]:
	"""Parse post-aggregation metric conditions, which reference semantic-model measures."""
	return [(name, operator, value) for kind, name, operator, value in parse_where_conditions(where)
	        if kind == 'metric']


# =============================================================================
# Leaf query translation
# =============================================================================

class _GroupSpec:
	"""One output group-by column of a metric query."""

	def __init__(self, out_name: str, attr_name: str, granularity: Optional[str], is_time: bool) -> None:
		# original name from the request, used as the response column name
		self.out_name = out_name
		# attribute name on the synthetic virtual object
		self.attr_name = attr_name
		self.granularity = granularity
		self.is_time = is_time


def _normalize_granularity(granularity: Any) -> str:
	if isinstance(granularity, TimeGranularity):
		granularity = granularity.value
	value = str(granularity).strip().lower()
	if value.endswith('s') and value[:-1] in _GRANULARITIES:
		value = value[:-1]
	if value not in _GRANULARITIES:
		raise_400(f'Time granularity [{granularity}] is not supported.')
	return value


def _grain_suffix(name: str) -> Optional[str]:
	"""Normalized granularity when a dunder name segment is a granularity word.

	Mirrors dbt's StructuredLinkableSpecName.from_name: the trailing dunder
	segment of e.g. start_date__month is a time granularity, not a dimension.
	"""
	value = str(name).strip().lower()
	if value.endswith('s') and value[:-1] in _GRANULARITIES:
		value = value[:-1]
	return value if value in _GRANULARITIES else None


def _dimension_type_value(dimension: Dimension) -> Optional[str]:
	dimension_type = dimension.type
	if isinstance(dimension_type, DimensionType):
		return dimension_type.value
	return str(dimension_type) if dimension_type is not None else None


def _model_dimension(model: SemanticModel, name: str) -> Optional[Dimension]:
	return model.get_dimension_by_name(name)


def _models_have_time_dimension(models: List[SemanticModel], name: str) -> bool:
	"""True when some model backs `name` as a time dimension."""
	for model in models:
		dimension = _model_dimension(model, name)
		if dimension is not None:
			return _dimension_type_value(dimension) == DimensionType.TIME.value
	return False


def _models_have_dimension_or_entity(models: List[SemanticModel], name: str) -> bool:
	for model in models:
		if model.get_dimension_by_name(name) is not None or model.get_entity_by_name(name) is not None:
			return True
	return False


def _parse_group_specs(
		req: MetricQueryRequest, metric: Metric, force_time: bool,
		models: Optional[List[SemanticModel]] = None) -> List[_GroupSpec]:
	default_granularity = _normalize_granularity(req.time_granularity or metric.time_granularity or 'day')
	specs: List[_GroupSpec] = []
	seen: set = set()
	for item in (req.group_by or []):
		item = (item or '').strip()
		if not item:
			continue
		if item == 'metric_time' or item.startswith('metric_time__'):
			parts = item.split('__')
			granularity = _normalize_granularity(parts[1]) if len(parts) > 1 and parts[1] \
				else default_granularity
			key = ('metric_time', granularity)
			if key not in seen:
				seen.add(key)
				specs.append(_GroupSpec(item, 'metric_time', granularity, True))
		else:
			# dbt dunder names, following StructuredLinkableSpecName.from_name:
			# a trailing granularity segment marks a time dimension with an
			# explicit grain ([entity__]dimension__grain), otherwise the last
			# segment is the dimension of an entity-qualified (entity__dimension)
			# or plain name
			parts = item.split('__')
			grain = _grain_suffix(parts[-1]) if len(parts) >= 2 else None
			if grain is not None and models:
				# the trailing segment only looks like a granularity word; when the
				# middle segment is not a time dimension but the last segment is a
				# real dimension/entity (e.g. a categorical dimension named 'week'),
				# treat the last segment as the dimension
				if not _models_have_time_dimension(models, parts[-2]) \
						and _models_have_dimension_or_entity(models, parts[-1]):
					grain = None
			if grain is not None:
				attr_name = parts[-2]
				key = (attr_name, grain)
				if key not in seen:
					seen.add(key)
					specs.append(_GroupSpec(item, attr_name, grain, True))
			else:
				attr_name = parts[-1]
				key = (attr_name, None)
				if key not in seen:
					seen.add(key)
					specs.append(_GroupSpec(item, attr_name, None, False))
	if force_time and not any(spec.is_time for spec in specs):
		specs.append(_GroupSpec(f'metric_time__{default_granularity}', 'metric_time', default_granularity, True))
	return specs


def _resolve_time_expr(model: SemanticModel, measure: Optional[Measure]) -> str:
	time_dim_name = measure.agg_time_dimension if measure is not None else None
	defaults = model.defaults
	if not time_dim_name and defaults is not None:
		time_dim_name = defaults.get('agg_time_dimension') if isinstance(defaults, dict) \
			else defaults.agg_time_dimension
	if time_dim_name:
		dimension = model.get_dimension_by_name(time_dim_name)
		if dimension is not None:
			return dimension.expr
	time_dimensions = model.get_time_dimensions()
	if time_dimensions:
		return time_dimensions[0].expr
	raise_400(f'Semantic model [{model.name}] has no time dimension for metric_time.')


def _resolve_dimension_expr(model: SemanticModel, attr_name: str) -> str:
	dimension = model.get_dimension_by_name(attr_name)
	if dimension is not None:
		return dimension.expr
	entity = model.get_entity_by_name(attr_name)
	if entity is not None:
		return entity.expr
	raise_400(f'Dimension [{attr_name}] not found in semantic model [{model.name}].')


def _resolve_named_time_expr(model: SemanticModel, attr_name: str) -> str:
	"""Resolve the expr of a named time dimension (dbt granular variant base)."""
	dimension = model.get_dimension_by_name(attr_name)
	if dimension is not None and dimension.type == DimensionType.TIME.value:
		return dimension.expr
	raise_400(f'Time dimension [{attr_name}] not found in semantic model [{model.name}].')


def _filter_attr_name(raw_name: str, model: Optional[SemanticModel] = None) -> str:
	raw_name = raw_name.strip()
	if raw_name == 'metric_time' or raw_name.startswith('metric_time__'):
		return 'metric_time'
	parts = raw_name.split('__')
	# a [entity__]dimension__grain filter addresses the dimension, not the grain
	if len(parts) >= 2 and _grain_suffix(parts[-1]) is not None:
		if model is not None:
			# the trailing segment only looks like a granularity word; when the
			# middle segment is not a time dimension but the last segment is a real
			# dimension/entity, the filter addresses that dimension
			base_dimension = _model_dimension(model, parts[-2])
			is_time_base = base_dimension is not None \
				and _dimension_type_value(base_dimension) == DimensionType.TIME.value
			if not is_time_base and (
					model.get_dimension_by_name(parts[-1]) is not None
					or model.get_entity_by_name(parts[-1]) is not None):
				return parts[-1]
		return parts[-2]
	return parts[-1]


def _add_months(value: Any, months: int) -> Any:
	"""Shift a date/datetime by months, clamping the day to the target month."""
	total = value.year * 12 + value.month - 1 + months
	year, month_index = divmod(total, 12)
	day = min(value.day, calendar.monthrange(year, month_index + 1)[1])
	return value.replace(year=year, month=month_index + 1, day=day)


def _shift_datetime(value: Optional[datetime], count: int, granularity: str) -> Optional[datetime]:
	if value is None:
		return None
	if granularity == 'day':
		return value + timedelta(days=count)
	if granularity == 'week':
		return value + timedelta(weeks=count)
	if granularity == 'month':
		return _add_months(value, count)
	if granularity == 'quarter':
		return _add_months(value, count * 3)
	# year
	return _add_months(value, count * 12)


def _format_datetime(value: Any) -> str:
	if isinstance(value, datetime):
		return value.strftime('%Y-%m-%d %H:%M:%S')
	return str(value)


def _coerce_filter_value(column_name: str, value: Any) -> Any:
	"""Coerce a parsed filter value into a type the target column accepts.

	Column types are guessed by name (OntologyTableFactory.guess_column_kind);
	strict dialects (postgresql) reject cross-type comparisons such as
	``varchar = integer``, which mysql silently coerces.
	"""
	if value is None:
		return None
	if isinstance(value, list):
		return [_coerce_filter_value(column_name, item) for item in value]
	kind = OntologyTableFactory.guess_column_kind(column_name)
	if kind == 'string':
		if isinstance(value, bool):
			return 'true' if value else 'false'
		if isinstance(value, (int, float)):
			return str(value)
		return value
	if kind == 'numeric':
		if isinstance(value, bool):
			return int(value)
		if isinstance(value, str):
			try:
				return int(value)
			except ValueError:
				try:
					return float(value)
				except ValueError:
					return value
		return value
	# datetime: ISO strings bind natively on all supported dialects
	return value


def _normalize_range_bound(value: Any, other: Any) -> Any:
	"""Align date/datetime bounds so both ends of a range share one string format.

	Formatting a date as 'YYYY-MM-DD' and a datetime as 'YYYY-MM-DD HH:MM:SS' in
	the same between filter breaks comparisons on string-typed columns.
	"""
	if isinstance(value, datetime):
		return value
	if isinstance(value, date) and isinstance(other, datetime):
		return datetime.combine(value, dt_time.min)
	return value


def _build_filters(
		model: SemanticModel, measure: Measure, attributes: Dict[str, str],
		req: MetricQueryRequest, filter_strings: List[str],
		time_shift: List[Tuple[int, str]]) -> Dict[str, Any]:
	filters: Dict[str, Any] = {}
	for filter_string in filter_strings:
		for raw_name, operator, value in parse_where_filters(filter_string):
			attr_name = _filter_attr_name(raw_name, model)
			if attr_name not in attributes:
				attributes[attr_name] = _resolve_time_expr(model, measure) \
					if attr_name == 'metric_time' else _resolve_dimension_expr(model, attr_name)
			if attr_name in filters:
				raise_400(f'Conflicting filters on dimension [{attr_name}].')
			value = _coerce_filter_value(attributes[attr_name], value)
			filters[attr_name] = value if operator == 'eq' \
				else {'operator': operator, 'value': value}
	start_time, end_time = req.start_time, req.end_time
	for count, granularity in time_shift:
		start_time = _shift_datetime(start_time, -count, granularity)
		end_time = _shift_datetime(end_time, -count, granularity)
	if start_time is not None or end_time is not None:
		if 'metric_time' not in attributes:
			attributes['metric_time'] = _resolve_time_expr(model, measure)
		if 'metric_time' in filters:
			raise_400('Time range conflicts with a metric_time filter.')
		start_time = _normalize_range_bound(start_time, end_time)
		end_time = _normalize_range_bound(end_time, start_time)
		if start_time is not None and end_time is not None:
			filters['metric_time'] = {
				'operator': 'between', 'value': [_format_datetime(start_time), _format_datetime(end_time)]}
		elif start_time is not None:
			filters['metric_time'] = {'operator': 'gte', 'value': _format_datetime(start_time)}
		else:
			filters['metric_time'] = {'operator': 'lte', 'value': _format_datetime(end_time)}
	return filters


# upper bound of rows a leaf query may return; aggregate leaves log incomplete
# results at this cap, while aggregate-topic probes fall back to aggregation
_LEAF_ROW_LIMIT = 10000

# max worker threads for concurrent evaluation of independent metric subtrees
# (ratio numerator/denominator, derived metric references)
_LEAF_PARALLELISM = 4


def _topic_physical_field(field_name: str) -> str:
	return field_name.strip().replace('.', '_').lower()


def _build_leaf_query(
		specs: List[_GroupSpec], req: MetricQueryRequest, model: SemanticModel,
		measure: Measure, table_ref: str, filter_strings: List[str],
		time_shift: List[Tuple[int, str]],
		order_by: Optional[List[OntologyOrderBy]] = None,
		limit: Optional[int] = None, topic_source: bool = False
) -> Tuple[VirtualOntology, OntologyQueryRequest, str]:
	"""Build the synthetic ontology + query request for one leaf measure aggregation."""
	leaf_label = measure.name
	attributes: Dict[str, str] = {}
	for spec in specs:
		if spec.is_time:
			attributes[spec.attr_name] = _resolve_time_expr(model, measure) \
				if spec.attr_name == 'metric_time' \
				else _resolve_named_time_expr(model, spec.attr_name)
		else:
			attributes[spec.attr_name] = _resolve_dimension_expr(model, spec.attr_name)
	filters = _build_filters(model, measure, attributes, req, filter_strings, time_shift)
	if topic_source:
		attributes = {name: _topic_physical_field(expr) for name, expr in attributes.items()}

	agg_value = measure.agg.value if isinstance(measure.agg, AggregationType) else measure.agg
	aggregate = _AGGREGATE_MAP.get(agg_value)
	if aggregate is None:
		raise_400(f'Aggregation [{measure.agg}] of measure [{measure.name}] is not supported.')
	target_field = measure.expr
	if aggregate == 'count' and (target_field is None or target_field.strip() in ('', '*', '1')):
		target_field = None
	if target_field and topic_source:
		target_field = _topic_physical_field(target_field)

	fields = set(attributes.values())
	if target_field:
		fields.add(target_field)
	mapping = PhysicalTableMapping(
		topicName=table_ref, alias='base', kind='primary', fields=sorted(fields))
	virtual_object = VirtualObject(
		id='metric_leaf', name='metric_leaf',
		physicalTables=[mapping],
		attributes=[
			VirtualObjectAttribute(name=name, sourceTable='base', sourceField=expr)
			for name, expr in attributes.items()],
		derivedAttributes=[
			DerivedAttribute(name=leaf_label, aggregate=aggregate, path=[], targetField=target_field)])
	ontology = VirtualOntology(
		ontologyId='metric_leaf_ontology', name='metric_leaf',
		virtualObjects=[virtual_object], virtualLinks=[])
	request = OntologyQueryRequest(
		virtualObjectId='metric_leaf',
		filters=filters,
		fields=[],
		groupBy=[OntologyGroupBy(field=spec.attr_name, granularity=spec.granularity) for spec in specs],
		includeDerived=[leaf_label],
		orderBy=order_by or [],
		# OntologyQueryRequest caps limit at _LEAF_ROW_LIMIT; clamp the request limit into range
		limit=max(1, min(limit, _LEAF_ROW_LIMIT)) if limit is not None else _LEAF_ROW_LIMIT)
	return ontology, request, leaf_label


def _build_leaf_value_probe(
		specs: List[_GroupSpec], req: MetricQueryRequest, model: SemanticModel,
		measure: Measure, table_ref: str, filter_strings: List[str],
		time_shift: List[Tuple[int, str]], topic_source: bool = False
) -> Optional[Tuple[VirtualOntology, OntologyQueryRequest, str]]:
	"""Build a bounded, non-aggregating probe for an aggregate-topic measure."""
	leaf_label = measure.name
	target_field = (measure.expr or '').strip()
	if topic_source:
		target_field = _topic_physical_field(target_field)
	if target_field in ('', '*', '1'):
		return None
	attributes: Dict[str, str] = {}
	for spec in specs:
		if spec.is_time:
			attributes[spec.attr_name] = _resolve_time_expr(model, measure) \
				if spec.attr_name == 'metric_time' \
				else _resolve_named_time_expr(model, spec.attr_name)
		else:
			attributes[spec.attr_name] = _resolve_dimension_expr(model, spec.attr_name)
	if leaf_label in attributes:
		return None
	filters = _build_filters(model, measure, attributes, req, filter_strings, time_shift)
	if topic_source:
		attributes = {name: _topic_physical_field(expr) for name, expr in attributes.items()}
	mapping = PhysicalTableMapping(
		topicName=table_ref, alias='base', kind='primary',
		fields=sorted({*attributes.values(), target_field}))
	virtual_object = VirtualObject(
		id='metric_leaf', name='metric_leaf',
		physicalTables=[mapping],
		attributes=[
			*[VirtualObjectAttribute(name=name, sourceTable='base', sourceField=expr)
			  for name, expr in attributes.items()],
			VirtualObjectAttribute(name=leaf_label, sourceTable='base', sourceField=target_field)],
		derivedAttributes=[])
	ontology = VirtualOntology(
		ontologyId='metric_leaf_ontology', name='metric_leaf',
		virtualObjects=[virtual_object], virtualLinks=[])
	request = OntologyQueryRequest(
		virtualObjectId='metric_leaf',
		filters=filters,
		fields=[*[spec.attr_name for spec in specs], leaf_label],
		groupBy=[],
		includeDerived=[],
		orderBy=[],
		limit=_LEAF_ROW_LIMIT)
	return ontology, request, leaf_label


# =============================================================================
# Leaf series and Python-layer combination
# =============================================================================

class _Series:
	"""Leaf metric values keyed by normalized group-by key tuples."""

	def __init__(
			self, values: Optional[Dict[tuple, Any]] = None,
			display: Optional[Dict[tuple, tuple]] = None,
			time_index: Optional[int] = None, time_granularity: Optional[str] = None,
			fill: Any = None) -> None:
		self.values = values or {}
		# raw (un-normalized) group-by values per key, for response assembly
		self.display = display or {}
		self.time_index = time_index
		self.time_granularity = time_granularity
		# fill_Nones_with, applied when a key is missing during alignment
		self.fill = fill

	def at(self, key: tuple) -> Any:
		return self.values.get(key, self.fill)


def _normalize_value(value: Any) -> Any:
	return None if value is None else str(value)


def _to_time_key(value: Any, spec: _GroupSpec) -> Any:
	"""Render SQL-truncated or raw probe time values into one dialect-neutral key."""
	if not spec.is_time:
		return value
	if isinstance(value, date):
		return _format_time_key(value, spec.granularity)
	if isinstance(value, str):
		try:
			parsed = datetime.fromisoformat(value)
		except ValueError:
			return value
		return _format_time_key(parsed, spec.granularity)
	return value


def _rows_to_series(rows: List[Dict[str, Any]], specs: List[_GroupSpec], leaf_label: str,
		fill: Any = None) -> _Series:
	time_index = next((index for index, spec in enumerate(specs) if spec.is_time), None)
	time_granularity = specs[time_index].granularity if time_index is not None else None
	values: Dict[tuple, Any] = {}
	display: Dict[tuple, tuple] = {}
	for row in rows:
		raw_key = tuple(_to_time_key(row.get(spec.attr_name), spec) for spec in specs)
		key = tuple(_normalize_value(item) for item in raw_key)
		values[key] = row.get(leaf_label)
		if key not in display:
			display[key] = raw_key
	return _Series(values, display, time_index, time_granularity, fill)


def _probe_fallback_reason(rows: List[Dict[str, Any]], specs: List[_GroupSpec]) -> Optional[str]:
	if not rows:
		return 'empty probe result'
	if len(rows) >= _LEAF_ROW_LIMIT:
		return f'probe reached row cap [{_LEAF_ROW_LIMIT}]'
	seen = set()
	for row in rows:
		raw_key = tuple(_to_time_key(row.get(spec.attr_name), spec) for spec in specs)
		key = tuple(_normalize_value(item) for item in raw_key)
		if key in seen:
			return 'duplicate request group-by key'
		seen.add(key)
	return None


def _matches_measure_filter(actual: Any, operator: str, expected: Any) -> bool:
	if actual is None:
		return False
	if operator == 'eq':
		return actual == expected
	if operator == 'ne':
		return actual != expected
	if operator == 'gt':
		return actual > expected
	if operator == 'gte':
		return actual >= expected
	if operator == 'lt':
		return actual < expected
	if operator == 'lte':
		return actual <= expected
	if operator == 'in':
		return actual in expected
	return False


def _filter_measure_rows(
		rows: List[Dict[str, Any]], measure: Measure, filter_strings: List[str]) -> List[Dict[str, Any]]:
	conditions = [condition for filter_string in filter_strings
	              for condition in parse_measure_filters(filter_string) if condition[0] == measure.name]
	if not conditions:
		return rows
	return [row for row in rows if all(
		_matches_measure_filter(row.get(measure.name), operator, expected)
		for _, operator, expected in conditions)]


class _RunState:
	"""Per-request state shared by all leaf queries (specs, filters, executor)."""

	def __init__(
			self, context: DirectQueryContext, specs: List[_GroupSpec], req: MetricQueryRequest,
			execute: Callable[..., List[Dict[str, Any]]],
			mask_probe: Optional[Callable[
				[VirtualOntology, List[Dict[str, Any]]], List[Dict[str, Any]]]] = None) -> None:
		self.context = context
		self.specs = specs
		self.req = req
		self.execute = execute
		self.mask_probe = mask_probe or (lambda ontology, rows: rows)
		self.excluded_keys = set()
		# order/limit pushdown for single-leaf (simple metric) queries; consumed
		# by the first run_leaf call. Set by DirectMetricQueryRunner.run only when
		# the whole query provably consists of one leaf query.
		self.pushdown: Optional[Tuple[List[OntologyOrderBy], Optional[int]]] = None

	def run_leaf(
			self, model: SemanticModel, measure: Measure, filter_strings: List[str],
			time_shift: List[Tuple[int, str]], fill: Any) -> _Series:
		source = self.context.model_sources[model.name]
		order_by, limit = self.pushdown if self.pushdown is not None else (None, None)
		self.pushdown = None
		leaf_label = measure.name
		raw_rows: Optional[List[Dict[str, Any]]] = None
		topic_source = source.data_source_id is not None
		probe = _build_leaf_value_probe(
			self.specs, self.req, model, measure, source.table_ref, filter_strings, time_shift,
			topic_source=topic_source
		) if source.aggregate_topic else None
		if probe is not None:
			probe_ontology, probe_request, probe_label = probe
			probe_rows = self.execute(probe_ontology, probe_request, False)
			fallback_reason = _probe_fallback_reason(probe_rows, self.specs)
			if fallback_reason is None:
				leaf_label = probe_label
				raw_rows = self.mask_probe(probe_ontology, probe_rows)
				logger.debug(f'Aggregate-topic probe serves measure [{measure.name}] without aggregation.')
			else:
				logger.debug(
					f'Aggregate-topic probe of measure [{measure.name}] falls back to aggregation: '
					f'{fallback_reason}.')
		if raw_rows is None:
			ontology, request, leaf_label = _build_leaf_query(
				self.specs, self.req, model, measure, source.table_ref, filter_strings, time_shift,
				order_by=order_by, limit=limit, topic_source=topic_source)
			raw_rows = self.execute(ontology, request)
		rows = _filter_measure_rows(raw_rows, measure, filter_strings)
		series = _rows_to_series(rows, self.specs, leaf_label, fill)
		if rows is not raw_rows:
			raw_keys = set(_rows_to_series(raw_rows, self.specs, leaf_label).values)
			self.excluded_keys.update(raw_keys - set(series.values))
		if len(raw_rows) >= _LEAF_ROW_LIMIT:
			logger.warning(
				f'Leaf query of measure [{measure.name}] hit the row cap [{_LEAF_ROW_LIMIT}]; '
				f'the group-by cardinality exceeds the cap and the result is incomplete.')
		return series

	def run_series_parallel(self, tasks: List[Callable[[], _Series]]) -> List[_Series]:
		"""Evaluate independent metric subtrees concurrently.

		Leaf queries run on the shared engine pool; the SQL compiler and the
		masking layer are constructed per call (see execute/_mask_rows), so
		concurrent evaluation is thread-safe. Results keep the task order.
		"""
		if len(tasks) <= 1:
			return [task() for task in tasks]
		with ThreadPoolExecutor(max_workers=min(len(tasks), _LEAF_PARALLELISM)) as pool:
			return list(pool.map(lambda task: task(), tasks))


def _merge_filter_strings(filter_strings: List[str], extra: Optional[str]) -> List[str]:
	if extra is None or len(extra.strip()) == 0:
		return filter_strings
	return [*filter_strings, extra]


def _eval_measure_ref(
		state: _RunState, ref: MeasureReference, filter_strings: List[str],
		time_shift: List[Tuple[int, str]], visited: set) -> _Series:
	filters = _merge_filter_strings(filter_strings, ref.filter)
	if ref.name in state.context.measure_models:
		model = state.context.measure_models[ref.name]
		measure = model.get_measure_by_name(ref.name)
		return state.run_leaf(model, measure, filters, time_shift, ref.fill_Nones_with)
	if ref.name in state.context.metrics_by_name:
		return _eval_metric(state, ref.name, filters, time_shift, visited)
	raise_400(f'Measure or metric [{ref.name}] not found.')


def _eval_metric(
		state: _RunState, metric_name: str, filter_strings: List[str],
		time_shift: List[Tuple[int, str]], visited: set) -> _Series:
	metric = state.context.metrics_by_name.get(metric_name)
	if metric is None:
		raise_400(f'Metric [{metric_name}] not found.')
	if metric_name in visited:
		raise_400(f'Circular metric reference [{metric_name}].')
	visited = visited | {metric_name}
	filters = _merge_filter_strings(filter_strings, metric.filter)
	params = metric.type_params
	metric_type = _metric_type_value(metric)
	if metric_type == MetricType.SIMPLE.value:
		return _eval_measure_ref(state, params.measure, filters, time_shift, visited)
	if metric_type == MetricType.RATIO.value:
		# numerator and denominator are independent leaf queries; run them concurrently
		numerator, denominator = state.run_series_parallel([
			lambda: _eval_measure_ref(state, params.numerator, filters, time_shift, visited),
			lambda: _eval_measure_ref(state, params.denominator, filters, time_shift, visited)])
		return _ratio_series(numerator, denominator)
	if metric_type == MetricType.CUMULATIVE.value:
		cumulative_params = params.cumulative_type_params
		if params.measure is not None and params.measure.name:
			series = _eval_measure_ref(state, params.measure, filters, time_shift, visited)
		elif cumulative_params is not None and cumulative_params.measure is not None \
				and cumulative_params.measure.name:
			series = _eval_measure_ref(state, cumulative_params.measure, filters, time_shift, visited)
		elif cumulative_params is not None and cumulative_params.metric is not None \
				and cumulative_params.metric.name:
			series = _eval_metric(state, cumulative_params.metric.name, filters, time_shift, visited)
		else:
			raise_400(f'Cumulative metric [{metric_name}] requires a measure or a base metric.')
		return _cumulative_series(series, params)
	if metric_type == MetricType.DERIVED.value:
		return _derived_series(state, params, filters, time_shift, visited)
	if metric_type == MetricType.CONVERSION.value:
		raise_400('Conversion metric semantics not defined.')
	raise_400(f'Metric type [{metric_type}] is not supported by the direct metric query.')


def _merged_display(*series_list: _Series) -> Dict[tuple, tuple]:
	display: Dict[tuple, tuple] = {}
	for series in series_list:
		for key, raw in series.display.items():
			display.setdefault(key, raw)
	return display


def _ratio_series(numerator: _Series, denominator: _Series) -> _Series:
	keys = set(numerator.values.keys()) | set(denominator.values.keys())
	values: Dict[tuple, Any] = {}
	for key in keys:
		num = numerator.at(key)
		den = denominator.at(key)
		if num is None or den is None or den == 0:
			values[key] = None
		else:
			values[key] = num / den
	return _Series(
		values, _merged_display(numerator, denominator),
		numerator.time_index, numerator.time_granularity)


# ---- derived (safe expr evaluation) ------------------------------------------

_ALLOWED_BIN_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)
_ALLOWED_UNARY_OPS = (ast.UAdd, ast.USub)


def _eval_expr_node(node: ast.AST, env: Dict[str, Any], expr: str) -> Any:
	if isinstance(node, ast.Expression):
		return _eval_expr_node(node.body, env, expr)
	if isinstance(node, ast.Constant):
		if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
			raise_400(f'Only numeric constants are allowed in derived metric expr [{expr}].')
		return node.value
	if isinstance(node, ast.Name):
		if node.id not in env:
			raise_400(f'Unknown metric name [{node.id}] in derived metric expr [{expr}].')
		return env[node.id]
	if isinstance(node, ast.BinOp) and isinstance(node.op, _ALLOWED_BIN_OPS):
		left = _eval_expr_node(node.left, env, expr)
		right = _eval_expr_node(node.right, env, expr)
		if left is None or right is None:
			return None
		if isinstance(node.op, ast.Div) and right == 0:
			return None
		if isinstance(node.op, ast.Add):
			return left + right
		if isinstance(node.op, ast.Sub):
			return left - right
		if isinstance(node.op, ast.Mult):
			return left * right
		return left / right
	if isinstance(node, ast.UnaryOp) and isinstance(node.op, _ALLOWED_UNARY_OPS):
		value = _eval_expr_node(node.operand, env, expr)
		if value is None:
			return None
		return value if isinstance(node.op, ast.UAdd) else -value
	raise_400(f'Unsupported expression [{expr}]; only constants, metric names and + - * / are allowed.')


def _safe_eval_expr(expr: str, env: Dict[str, Any]) -> Any:
	try:
		tree = ast.parse(expr, mode='eval')
	except SyntaxError:
		raise_400(f'Derived metric expr [{expr}] is not valid Python expression syntax.')
	return _eval_expr_node(tree, env, expr)


def _ref_time_shift(ref: MetricRef) -> List[Tuple[int, str]]:
	shift: List[Tuple[int, str]] = []
	if ref.offset_window is not None and ref.offset_window.count:
		shift.append((ref.offset_window.count, _normalize_granularity(ref.offset_window.granularity)))
	if ref.offset_to_grain:
		# snap-to-grain reads earlier data; expand the time range by one grain
		shift.append((1, _normalize_granularity(ref.offset_to_grain)))
	return shift


def _apply_ref_offset(series: _Series, ref: MetricRef) -> _Series:
	if ref.offset_window is None and not ref.offset_to_grain:
		return series
	if series.time_index is None:
		raise_400(f'Offset on metric ref [{ref.name}] requires metric_time in group by.')
	time_index = series.time_index
	granularity = series.time_granularity
	values: Dict[tuple, Any] = {}
	display: Dict[tuple, tuple] = {}
	for key, value in series.values.items():
		time_key = key[time_index]
		if time_key is None:
			continue
		if ref.offset_window is not None and ref.offset_window.count:
			time_key = _shift_time_key(
				time_key, granularity, ref.offset_window.count,
				_normalize_granularity(ref.offset_window.granularity))
		if ref.offset_to_grain:
			time_key = _snap_time_key(time_key, granularity, _normalize_granularity(ref.offset_to_grain))
		new_key = key[:time_index] + (time_key,) + key[time_index + 1:]
		values[new_key] = value
		raw = series.display.get(key, key)
		display[new_key] = raw[:time_index] + (time_key,) + raw[time_index + 1:]
	return _Series(values, display, series.time_index, series.time_granularity, series.fill)


def _derived_series(
		state: _RunState, params: Any, filter_strings: List[str],
		time_shift: List[Tuple[int, str]], visited: set) -> _Series:
	expr = params.expr
	if not expr:
		raise_400('Derived metric requires type_params.expr.')
	series_by_name: Dict[str, _Series] = {}
	# series of refs without offset define the output key set; offset refs only
	# contribute values aligned onto those keys (shifted times stay out of output)
	base_series: List[_Series] = []
	refs = list(params.metrics or [])
	# metric references are independent subtrees; evaluate them concurrently
	ref_series_list = state.run_series_parallel([
		(lambda ref=ref: _eval_metric(
			state, ref.name, _merge_filter_strings(filter_strings, ref.filter),
			[*time_shift, *_ref_time_shift(ref)], visited))
		for ref in refs])
	for ref, ref_series in zip(refs, ref_series_list):
		if not _ref_time_shift(ref):
			base_series.append(ref_series)
		ref_key = ref.alias or ref.name
		if ref_key in series_by_name:
			raise_400(f'Duplicate metric reference [{ref_key}] in derived metric; use distinct aliases.')
		series_by_name[ref_key] = _apply_ref_offset(ref_series, ref)
	all_series = list(series_by_name.values())
	keys: set = set()
	for series in (base_series or all_series):
		keys |= set(series.values.keys())
	values: Dict[tuple, Any] = {}
	for key in keys:
		env = {name: series.at(key) for name, series in series_by_name.items()}
		values[key] = _safe_eval_expr(expr, env)
	first = all_series[0] if all_series else _Series()
	return _Series(values, _merged_display(*all_series), first.time_index, first.time_granularity)


# ---- cumulative ---------------------------------------------------------------

def _parse_time_key(key: str, granularity: str) -> date:
	if granularity == 'day':
		return datetime.strptime(key, '%Y-%m-%d').date()
	if granularity == 'week':
		year, week = key.split('-')
		# tolerate both '2024-05' and the '2024-W05' rendering
		week = week[1:] if week[:1] in ('W', 'w') else week
		return datetime.strptime(f'{year}-W{int(week)}-1', '%G-W%V-%u').date()
	if granularity == 'month':
		return datetime.strptime(key, '%Y-%m').date()
	if granularity == 'quarter':
		year, quarter = key.split('-Q')
		return date(int(year), (int(quarter) - 1) * 3 + 1, 1)
	# year
	return date(int(key), 1, 1)


def _format_time_key(value: date, granularity: str) -> str:
	if granularity == 'day':
		return value.strftime('%Y-%m-%d')
	if granularity == 'week':
		iso = value.isocalendar()
		return f'{iso[0]}-{iso[1]:02d}'
	if granularity == 'month':
		return value.strftime('%Y-%m')
	if granularity == 'quarter':
		return f'{value.year}-Q{(value.month - 1) // 3 + 1}'
	return f'{value.year}'


def _shift_time_key(key: str, granularity: str, count: int, shift_granularity: str) -> str:
	"""Shift a truncated time key by count x shift_granularity, keep the key's format."""
	value = _parse_time_key(key, granularity)
	value = _shift_datetime(value, count, shift_granularity)
	return _format_time_key(value, granularity)


def _snap_time_key(key: str, granularity: str, snap_granularity: str) -> str:
	"""Snap a truncated time key back to the start of the given grain."""
	value = _parse_time_key(key, granularity)
	if snap_granularity == 'week':
		value = value - timedelta(days=value.weekday())
	elif snap_granularity == 'month':
		value = value.replace(day=1)
	elif snap_granularity == 'quarter':
		value = value.replace(month=(value.month - 1) // 3 * 3 + 1, day=1)
	elif snap_granularity == 'year':
		value = value.replace(month=1, day=1)
	# day: nothing to snap
	return _format_time_key(value, granularity)


def _period_key(time_key: str, leaf_granularity: str, grain: str) -> str:
	"""The period bucket (for grain_to_date resets) a time key belongs to."""
	value = _parse_time_key(time_key, leaf_granularity)
	return _format_time_key(value, grain)


# cap on periods generated by time-spine filling, guarding against runaway ranges
_MAX_SPINE_PERIODS = 1000


def _fill_time_spine(keys: List[tuple], time_index: int, granularity: str) -> List[tuple]:
	"""Insert missing period keys between the first and last time key of a group.

	dbt-metricflow joins cumulative metrics against a time spine, so gaps in the
	underlying data still produce periods (accumulating a zero base value).
	Without this, window semantics silently degrade from 'last N periods' to
	'last N rows that happen to have data'.
	"""
	ordered = sorted(keys, key=lambda key: (key[time_index] is None, key[time_index]))
	timed = [key for key in ordered if key[time_index] is not None]
	untimed = ordered[len(timed):]
	if len(timed) < 2:
		return ordered
	try:
		start = _parse_time_key(timed[0][time_index], granularity)
		end = _parse_time_key(timed[-1][time_index], granularity)
	except (ValueError, TypeError, AttributeError):
		# unparseable time keys: keep the original rows rather than failing the query
		return ordered
	existing = {key[time_index] for key in timed}
	# all keys of a group share the non-time dimensions; any of them is a template
	template = timed[0]
	result = list(timed)
	current = start
	while current <= end:
		period_key = _format_time_key(current, granularity)
		if period_key not in existing:
			result.append(template[:time_index] + (period_key,) + template[time_index + 1:])
		current = _shift_datetime(current, 1, granularity)
		if len(result) - len(timed) > _MAX_SPINE_PERIODS:
			logger.warning(
				f'Cumulative time-spine fill skipped: range exceeds [{_MAX_SPINE_PERIODS}] periods.')
			return ordered
	result.sort(key=lambda key: key[time_index])
	return result + untimed


def _cumulative_series(series: _Series, params: Any) -> _Series:
	if series.time_index is None:
		raise_400('Cumulative metric requires metric_time in group by.')
	time_index = series.time_index
	granularity = series.time_granularity
	grain_to_date = _normalize_granularity(params.grain_to_date) if params.grain_to_date else None
	window_count: Optional[int] = None
	window = params.window
	if window is not None and window.count:
		window_granularity = window.granularity or granularity
		if _normalize_granularity(window_granularity) != granularity:
			raise_400(
				'Cumulative window granularity must match the query time granularity '
				f'[{granularity}].')
		window_count = window.count
	# group keys by the non-time dimensions
	groups: Dict[tuple, List[tuple]] = {}
	for key in series.values.keys():
		dims = key[:time_index] + key[time_index + 1:]
		groups.setdefault(dims, []).append(key)
	values: Dict[tuple, Any] = {}
	for keys in groups.values():
		ordered = _fill_time_spine(keys, time_index, granularity)
		accumulator = 0
		period: Optional[str] = None
		trailing: List[Any] = []
		for key in ordered:
			# spine-filled periods carry no base value; they contribute 0
			value = series.values.get(key) or 0
			if window_count is not None:
				trailing.append(value)
				trailing = trailing[-window_count:]
				values[key] = sum(trailing)
			else:
				if grain_to_date is not None:
					current = _period_key(key[time_index], granularity, grain_to_date)
					if current != period:
						period = current
						accumulator = 0
				accumulator = accumulator + value
				values[key] = accumulator
	return _Series(values, series.display, series.time_index, series.time_granularity)


def _tree_needs_time(metric_name: str, metrics_by_name: Dict[str, Metric], visited: set) -> bool:
	"""True when any metric in the reference chain is cumulative (needs metric_time)."""
	if metric_name in visited:
		return False
	metric = metrics_by_name.get(metric_name)
	if metric is None:
		return False
	visited.add(metric_name)
	params = metric.type_params
	metric_type = _metric_type_value(metric)
	if metric_type == MetricType.CUMULATIVE.value:
		return True
	names: List[str] = []
	if metric_type == MetricType.DERIVED.value:
		names = [ref.name for ref in (params.metrics or []) if ref.name]
	else:
		refs = []
		if metric_type in (MetricType.SIMPLE.value, MetricType.CUMULATIVE.value) and params.measure:
			refs = [params.measure]
		elif metric_type == MetricType.RATIO.value:
			refs = [ref for ref in (params.numerator, params.denominator) if ref]
		names = [ref.name for ref in refs if ref.name in metrics_by_name]
	return any(_tree_needs_time(name, metrics_by_name, visited) for name in names)


# =============================================================================
# Response assembly
# =============================================================================

def _order_column_index(field: str, column_names: List[str], metric_name: str) -> Optional[int]:
	if field == metric_name or field == 'metric':
		return len(column_names) - 1
	if field in column_names:
		return column_names.index(field)
	# allow attribute-style references (entity__dimension, start_date__month)
	attr_name = _filter_attr_name(field)
	for index, name in enumerate(column_names):
		if _filter_attr_name(name) == attr_name:
			return index
	return None


def _sortable_value(value: Any) -> Tuple[int, Any]:
	"""Type-safe sort key: numbers compare as float, dates and everything else as
	strings; the rank prefix keeps mixed-type columns from raising TypeError."""
	if isinstance(value, bool):
		return 0, float(value)
	if isinstance(value, (int, float)):
		return 0, float(value)
	if isinstance(value, (date, datetime)):
		return 1, value.isoformat()
	return 1, str(value)


def _apply_order(
		rows: List[tuple], column_names: List[str], order: Optional[List[str]],
		metric_name: str) -> List[tuple]:
	if not order:
		return rows
	ordered = list(rows)
	for entry in reversed(order):
		entry = (entry or '').strip()
		if not entry:
			continue
		desc = entry.startswith('-')
		field = entry[1:] if desc else entry.lstrip('+')
		index = _order_column_index(field, column_names, metric_name)
		if index is None:
			continue
		# nulls always sort last, regardless of direction (SQL NULLS LAST habit)
		nulls = [row for row in ordered if row[index] is None]
		non_nulls = [row for row in ordered if row[index] is not None]
		non_nulls.sort(key=lambda row, i=index: _sortable_value(row[i]), reverse=desc)
		ordered = non_nulls + nulls
	return ordered


def _to_response(metric_name: str, specs: List[_GroupSpec], series: _Series, req: MetricQueryRequest):
	column_names = [spec.out_name for spec in specs] + [metric_name]
	rows = [tuple(series.display.get(key, key)) + (value,) for key, value in series.values.items()]
	# default ordering matches the dbt path of the router: metric value descending
	order = req.order if req.order else [f'-{metric_name}']
	rows = _apply_order(rows, column_names, order, metric_name)
	if req.limit is not None and req.limit >= 0:
		rows = rows[:req.limit]
	return MetricFlowResponse(data=tuple(rows), column_names=column_names)


# =============================================================================
# Runner and public entry
# =============================================================================

def _create_db_direct_engine(node_relation: NodeRelation) -> Engine:
	"""Build a SQLAlchemy engine from a DB_DIRECT semantic model's node relation."""
	database_type = (node_relation.databaseType or '').lower()
	data_source = DataSource(
		dataSourceType=database_type,
		host=node_relation.host,
		port=str(node_relation.port) if node_relation.port is not None else None,
		username=node_relation.username,
		password=node_relation.password,
		name=node_relation.database,
		params=[DataSourceParam(name='schema', value=node_relation.schema_name)]
			if node_relation.schema_name else [])
	if database_type == DataSourceType.MYSQL.value:
		from watchmen_storage_mysql import MySQLDataSourceHelper
		return MySQLDataSourceHelper(data_source).engine
	if database_type == DataSourceType.POSTGRESQL.value:
		from watchmen_storage_postgresql import PostgreSQLDataSourceHelper
		return PostgreSQLDataSourceHelper(data_source).engine
	if database_type == DataSourceType.ORACLE.value:
		from watchmen_storage_oracle import OracleDataSourceHelper
		return OracleDataSourceHelper(data_source).engine
	raise_400(f'DB_DIRECT database type [{node_relation.databaseType}] '
	          f'is not supported by the direct bypass.')


# process-level engine cache: a SQLAlchemy Engine owns a connection pool, and
# creating one per request (the previous behavior) leaked database connections
# until GC. Keyed by the binding key (datasource id / node coordinates), which
# is globally unique, so no cross-tenant reuse is possible. Data source changes
# require dispose_direct_engines() or a restart to take effect.
_ENGINE_CACHE: Dict[str, Engine] = {}
_ENGINE_CACHE_LOCK = threading.Lock()


def _get_cached_engine(key: str, factory: Callable[[], Engine]) -> Engine:
	engine = _ENGINE_CACHE.get(key)
	if engine is None:
		with _ENGINE_CACHE_LOCK:
			engine = _ENGINE_CACHE.get(key)
			if engine is None:
				engine = factory()
				_ENGINE_CACHE[key] = engine
	return engine


def dispose_direct_engines() -> None:
	"""Dispose all cached engines (used by tests and shutdown hooks)."""
	with _ENGINE_CACHE_LOCK:
		engines = list(_ENGINE_CACHE.values())
		_ENGINE_CACHE.clear()
	for engine in engines:
		engine.dispose()


def _to_ontology_order_by(
		order: Optional[List[str]], specs: List[_GroupSpec], leaf_label: str,
		metric_name: str) -> Optional[List[OntologyOrderBy]]:
	"""Map metric query order entries onto leaf query columns.

	Returns None when any entry cannot be resolved to a leaf column; the caller
	then skips the pushdown entirely and Python-side ordering handles it.
	"""
	entries: List[OntologyOrderBy] = []
	for entry in (order or []):
		entry = (entry or '').strip()
		if not entry:
			continue
		desc = entry.startswith('-')
		field = entry[1:] if desc else entry.lstrip('+')
		if field == metric_name or field == 'metric':
			target = leaf_label
		else:
			attr_name = _filter_attr_name(field)
			target = next(
				(spec.attr_name for spec in specs
					if spec.attr_name == attr_name or spec.out_name == field),
				None)
			if target is None:
				return None
		entries.append(OntologyOrderBy(field=target, direction='desc' if desc else 'asc'))
	return entries


class DirectMetricQueryRunner:
	"""Executes one metric query through the ontology SQL compiler against the bound data source."""

	def __init__(
			self, context: DirectQueryContext, principal_service: Optional[PrincipalService] = None,
			engine: Optional[Engine] = None,
			execute_leaf: Optional[
				Callable[[VirtualOntology, OntologyQueryRequest], List[Dict[str, Any]]]] = None
	) -> None:
		self.context = context
		self.principal_service = principal_service
		self.engine = engine
		# injectable leaf executor for tests; production executes via SQLAlchemy
		self._execute_leaf = execute_leaf

	def run(self, req: MetricQueryRequest):
		metric = self.context.metric
		measure_names = set()
		_collect_tree_measures(metric.name, self.context.metrics_by_name, set(), measure_names)
		requested_measures = {name for name, _, _ in parse_measure_filters(req.where)}
		unknown_measures = requested_measures - measure_names
		if unknown_measures:
			raise_400(f'Measures [{", ".join(sorted(unknown_measures))}] are not referenced by '
			          f'metric [{metric.name}].')
		force_time = _tree_needs_time(metric.name, self.context.metrics_by_name, set())
		specs = _parse_group_specs(req, metric, force_time, list(self.context.measure_models.values()))
		state = _RunState(self.context, specs, req, self.execute, self._mask_probe_rows)
		state.pushdown = self._prepare_single_leaf_pushdown(metric, specs, req)
		# req.where must seed filter_strings here: downstream _build_filters reads
		# time range from state.req but takes DSL conditions only via filter_strings
		series = _eval_metric(state, metric.name, [req.where] if req.where else [], [], set())
		for key in state.excluded_keys:
			series.values.pop(key, None)
			series.display.pop(key, None)
		return _to_response(metric.name, specs, series, req)

	def _prepare_single_leaf_pushdown(
			self, metric: Metric, specs: List[_GroupSpec],
			req: MetricQueryRequest) -> Optional[Tuple[List[OntologyOrderBy], Optional[int]]]:
		"""Order/limit pushdown is only valid when the whole query is one leaf
		aggregation: a simple metric whose measure reference hits a real measure."""
		if parse_measure_filters(req.where):
			return None
		if _metric_type_value(metric) != MetricType.SIMPLE.value:
			return None
		params = metric.type_params
		if params is None or params.measure is None or not params.measure.name:
			return None
		model = self.context.measure_models.get(params.measure.name)
		if model is None:
			return None
		measure = model.get_measure_by_name(params.measure.name)
		if measure is None:
			return None
		order_by = _to_ontology_order_by(req.order, specs, measure.name, metric.name)
		if order_by is None:
			return None
		return order_by, req.limit

	def execute(
			self, ontology: VirtualOntology, request: OntologyQueryRequest,
			mask: bool = True) -> List[Dict[str, Any]]:
		if self._execute_leaf is not None:
			return self._execute_leaf(ontology, request)
		engine = self._resolve_engine()
		# a fresh compiler per call: compile() resets its internal MetaData, so a
		# shared instance would race under concurrent leaf evaluation
		compiled = OntologySqlCompiler().compile(ontology, request, dialect_name=engine.dialect.name)
		logger.debug(f'Direct bypass executes leaf [{(request.includeDerived or ["?"])[0]}] '
		             f'on dialect [{engine.dialect.name}]: {compiled.statement}')
		with engine.connect() as conn:
			rows = [dict(row._mapping) for row in conn.execute(compiled.statement).fetchall()]
		return self._mask_rows(ontology, compiled.virtual_object, rows) if mask else rows

	def _mask_probe_rows(
			self, ontology: VirtualOntology, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
		return self._mask_rows(ontology, ontology.virtualObjects[0], rows)

	def _mask_rows(
			self, ontology: VirtualOntology, virtual_object: VirtualObject,
			rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
		"""Field-level masking of group-by dimension values, same policy as the
		ontology query API. The aggregate value is a derived column and is never
		masked; admins always pass through (handled inside mask_rows)."""
		if self.principal_service is None or not rows:
			return rows
		topic_service = None
		if self.context.binding.data_source_id is not None:
			# TOPIC bindings resolve factor metadata through the topic; DB_DIRECT
			# tables have no topic, masking falls back to the name heuristic.
			# A fresh service per call: its storage/connection must not be shared
			# across concurrently evaluated leaves.
			topic_service = get_topic_service(self.principal_service)
		security = OntologySecurityLayer(
			self.principal_service,
			topic_resolver=FactorTypeResolver(topic_service, self.principal_service))
		if topic_service is not None:
			# factor resolution reads topic metadata, which requires a transaction
			return trans_readonly(
				topic_service,
				lambda: security.mask_rows(ontology, virtual_object, rows, self.principal_service))
		return security.mask_rows(ontology, virtual_object, rows, self.principal_service)

	def _resolve_engine(self) -> Engine:
		# engines are cached process-wide by binding key; the pool is shared by all requests
		if self.engine is None:
			binding = self.context.binding
			if binding.data_source_id is not None:
				provider = OntologyRdsEngineProvider(self.principal_service)
				# get_engine reads the DataSource metadata from meta storage,
				# which requires an open transaction/connection
				self.engine = _get_cached_engine(
					binding.key,
					lambda: trans_readonly(
						provider.data_source_service,
						lambda: provider.get_engine(binding.data_source_id)))
			else:
				self.engine = _get_cached_engine(
					binding.key, lambda: _create_db_direct_engine(binding.node_relation))
		return self.engine


async def try_direct_metric_query(
		req: MetricQueryRequest, principal_service: PrincipalService,
		decline_reasons: Optional[List[str]] = None):
	"""Run a metric query through the direct bypass when applicable.

	Returns a MetricFlowResponse when the metric's whole reference chain resolves
	to data sources listed in DIRECT_METRIC_BYPASS_TYPES, otherwise None (caller
	falls through to the dbt path). Decline reasons are logged and, when
	`decline_reasons` is given, appended there for the caller to surface.

	The body is synchronous (meta reads + leaf SQL) and runs in the threadpool
	so it never blocks the event loop.
	"""
	return await run_in_threadpool(_try_direct_metric_query_sync, req, principal_service, decline_reasons)


def _try_direct_metric_query_sync(
		req: MetricQueryRequest, principal_service: PrincipalService,
		decline_reasons: Optional[List[str]] = None):
	metrics, semantic_models = load_metric_meta_cached(principal_service)
	metric = next((item for item in metrics if item.name == req.metric), None)
	if metric is None:
		_decline(decline_reasons, f'metric [{req.metric}] not found.')
		return None
	if _metric_type_value(metric) == MetricType.CONVERSION.value:
		# ConversionTypeParams is an empty model: no defined semantics anywhere
		raise_400('Conversion metric semantics not defined.')
	context = resolve_direct_context(
		metric, metrics, semantic_models, _production_binding_resolver(principal_service),
		decline_reasons)
	if context is None:
		return None
	logger.info(f'Direct bypass accepted: metric [{req.metric}] served by '
	            f'[{context.binding.key}] (table [{context.binding.table_ref}]).')
	return DirectMetricQueryRunner(context, principal_service).run(req)


async def try_direct_metrics_list(
		principal_service: PrincipalService) -> Optional[MetricListResponse]:
	"""List tenant metrics from metadata when every semantic model is bypass-enabled.

	dbt-metricflow has no MySQL adapter, so a tenant whose data sources are all
	listed in DIRECT_METRIC_BYPASS_TYPES cannot run cfg.setup(); the list is
	built from the same meta metrics the dbt artifacts would be built from.
	Returns None when any semantic model is not bypass-enabled (caller falls
	through to the dbt path).
	"""
	return await run_in_threadpool(_try_direct_metrics_list_sync, principal_service)


def _try_direct_metrics_list_sync(principal_service: PrincipalService) -> Optional[MetricListResponse]:
	metrics, semantic_models = load_metric_meta_cached(principal_service)
	if not semantic_models:
		return None
	resolver = _production_binding_resolver(principal_service)
	if any(resolver(model) is None for model in semantic_models):
		return None
	metric_infos = [
		MetricInfo(
			name=metric.name,
			label=metric.label,
			description=metric.description,
			type=metric.type.name if isinstance(metric.type, MetricType) else str(metric.type).upper(),
			format=metric.format,
		)
		for metric in metrics
	]
	logger.info(f'Direct bypass accepted: metrics list ({len(metric_infos)} metrics) '
	            f'served from metadata, all semantic models are bypass-enabled.')
	return MetricListResponse(metrics=metric_infos, total_count=len(metric_infos))


async def try_direct_dimensions_by_metrics(
		metric_names: List[str], principal_service: PrincipalService,
		decline_reasons: Optional[List[str]] = None) -> Optional[DimensionListResponse]:
	"""Answer dimension discovery from metadata when every requested metric is bypass-enabled.

	Returns a DimensionListResponse built from the semantic models backing the metrics,
	otherwise None (caller falls through to the dbt path). Decline reasons are logged
	and, when `decline_reasons` is given, appended there for the caller to surface.
	"""
	return await run_in_threadpool(
		_try_direct_dimensions_by_metrics_sync, metric_names, principal_service, decline_reasons)


def _try_direct_dimensions_by_metrics_sync(
		metric_names: List[str], principal_service: PrincipalService,
		decline_reasons: Optional[List[str]] = None) -> Optional[DimensionListResponse]:
	metrics, semantic_models = load_metric_meta_cached(principal_service)
	metrics_by_name = {item.name: item for item in metrics}
	requested = [metrics_by_name.get(name) for name in metric_names]
	unknown = [name for name, item in zip(metric_names, requested) if item is None]
	if unknown:
		_decline(decline_reasons, f'metrics not found [{", ".join(unknown)}].')
		return None
	resolver = _production_binding_resolver(principal_service)
	binding_key: Optional[str] = None
	models: Dict[str, SemanticModel] = {}
	for metric in requested:
		context = resolve_direct_context(metric, metrics, semantic_models, resolver, decline_reasons)
		if context is None:
			return None
		if binding_key is None:
			binding_key = context.binding.key
		elif binding_key != context.binding.key:
			# metrics spread over different connections are not supported
			_decline(decline_reasons, f'metrics {metric_names} spread over multiple data sources.')
			return None
		# only the models owning the measures actually referenced by this metric
		measure_names: set = set()
		if not _collect_tree_measures(metric.name, context.metrics_by_name, set(), measure_names):
			_decline(decline_reasons, f'metric [{metric.name}] reference chain contains '
			                          f'an unknown metric reference.')
			return None
		for name in measure_names:
			model = context.measure_models.get(name)
			if model is not None:
				models.setdefault(model.name, model)

	dimension_infos: List[DimensionInfo] = []
	seen: set = set()
	for model in models.values():
		for dimension in (model.dimensions or []):
			if dimension.name in seen:
				continue
			seen.add(dimension.name)
			dimension_type = dimension.type
			type_name = dimension_type.name if isinstance(dimension_type, DimensionType) \
				else str(dimension_type).upper()
			dimension_infos.append(DimensionInfo(
				name=dimension.name, qualified_name=dimension.name,
				description=dimension.description, type=type_name))
	# metric_time is always available on the direct path (see _parse_group_specs)
	if 'metric_time' not in seen:
		dimension_infos.append(DimensionInfo(
			name='metric_time', qualified_name='metric_time',
			description='Event time for the metric', type=DimensionType.TIME.name))
	logger.info(f'Direct bypass accepted: dimensions for metrics [{", ".join(metric_names)}] '
	            f'served from metadata ({len(dimension_infos)} dimensions).')
	return DimensionListResponse(dimensions=dimension_infos, total_count=len(dimension_infos))
