from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from watchmen_model.admin import VirtualLink, VirtualObject, VirtualOntology
from watchmen_model.common import DataSourceId

from .schema import OntologyQueryRequest


@dataclass
class SourceQueryPlan:
	datasource_id: Optional[DataSourceId]
	ontology: VirtualOntology
	request: OntologyQueryRequest
	root_object: Optional[VirtualObject]


@dataclass
class CrossSourceJoinPlan:
	link: VirtualLink
	source_datasource_id: Optional[DataSourceId]
	target_datasource_id: Optional[DataSourceId]


@dataclass
class QueryPlan:
	root_object: Optional[VirtualObject]
	sources: List[SourceQueryPlan]
	cross_source_joins: List[CrossSourceJoinPlan]

	@property
	def is_federated(self) -> bool:
		return len(self.sources) > 1

	@property
	def single_source(self) -> SourceQueryPlan:
		if self.is_federated:
			raise ValueError('Query plan contains multiple data sources.')
		return self.sources[0]

	@property
	def datasource_ids(self) -> List[str]:
		return sorted({str(source.datasource_id or '(unbound)') for source in self.sources})


@dataclass
class QueryExecutionResult:
	virtual_object: VirtualObject
	rows: List[Dict[str, Any]]
