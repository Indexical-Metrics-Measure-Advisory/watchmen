from typing import Optional

from sqlalchemy import Engine

from watchmen_auth import PrincipalService

from .engine_provider import OntologyRdsEngineProvider
from .query_plan import QueryExecutionResult, QueryPlan, SourceQueryPlan
from .sql_compiler import CompiledOntologyQuery, OntologySqlCompiler


class SingleSourceExecutor:
	def __init__(
			self, principal_service: PrincipalService,
			engine_provider: Optional[OntologyRdsEngineProvider] = None,
			engine: Optional[Engine] = None,
			compiler: Optional[OntologySqlCompiler] = None) -> None:
		self.principal_service = principal_service
		self.engine_provider = engine_provider
		self.engine = engine
		self.compiler = compiler or OntologySqlCompiler()

	def compile(self, plan: QueryPlan, resolve_dialect: bool = True) -> CompiledOntologyQuery:
		source = plan.single_source
		engine = self._resolve_engine(source.datasource_id) if resolve_dialect else None
		return self._compile_source(source, engine)

	def execute(self, plan: QueryPlan) -> QueryExecutionResult:
		source = plan.single_source
		engine = self._resolve_engine(source.datasource_id)
		compiled = self._compile_source(source, engine)
		if engine is None:
			rows = []
		else:
			with engine.connect() as conn:
				result = conn.execute(compiled.statement)
				rows = [dict(row._mapping) for row in result.fetchall()]
		return QueryExecutionResult(compiled.virtual_object, rows)

	def _compile_source(
			self, source: SourceQueryPlan, engine: Optional[Engine]) -> CompiledOntologyQuery:
		dialect_name = engine.dialect.name if engine is not None else None
		return self.compiler.compile(source.ontology, source.request, dialect_name=dialect_name)

	def _resolve_engine(self, data_source_id: Optional[str]) -> Optional[Engine]:
		if self.engine is not None:
			return self.engine
		if data_source_id is None:
			return None
		if self.engine_provider is None:
			self.engine_provider = OntologyRdsEngineProvider(self.principal_service)
		return self.engine_provider.get_engine(data_source_id)
