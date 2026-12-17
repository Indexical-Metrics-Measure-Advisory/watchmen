from typing import Dict, List, Optional

from watchmen_model.admin import VirtualLink, VirtualObject, VirtualOntology
from watchmen_model.common import DataSourceId

from .query_plan import CrossSourceJoinPlan, QueryPlan, SourceQueryPlan
from .schema import OntologyQueryRequest


class OntologyQueryPlanner:
	def plan(self, ontology: VirtualOntology, request: OntologyQueryRequest) -> QueryPlan:
		root_object = next(
			(obj for obj in ontology.virtualObjects or [] if obj.id == request.virtualObjectId), None)
		if root_object is None:
			return QueryPlan(
				root_object=None,
				sources=[SourceQueryPlan(None, ontology, request, None)],
				cross_source_joins=[])

		links = self._required_links(ontology, root_object, request)
		object_ids = {root_object.id}
		for link in links:
			object_ids.add(link.sourceObjectId)
			object_ids.add(link.targetObjectId)
		objects = [root_object, *[
			obj for obj in ontology.virtualObjects or []
			if obj is not root_object and obj.id in object_ids]]
		datasource_by_object = {obj.id: obj.datasourceId for obj in objects}
		objects_by_datasource: Dict[Optional[DataSourceId], List[VirtualObject]] = {}
		for obj in objects:
			objects_by_datasource.setdefault(obj.datasourceId, []).append(obj)

		sources = [
			self._build_source(ontology, request, root_object, datasource_id, objects, links)
			for datasource_id, objects in objects_by_datasource.items()]
		cross_source_joins = [
			CrossSourceJoinPlan(
				link=link,
				source_datasource_id=datasource_by_object.get(link.sourceObjectId),
				target_datasource_id=datasource_by_object.get(link.targetObjectId))
			for link in links
			if datasource_by_object.get(link.sourceObjectId) != datasource_by_object.get(link.targetObjectId)]
		return QueryPlan(root_object, sources, cross_source_joins)

	@staticmethod
	def _required_links(
			ontology: VirtualOntology, root_object: VirtualObject,
			request: OntologyQueryRequest) -> List[VirtualLink]:
		required_names: List[str] = []
		for derived in root_object.derivedAttributes or []:
			if derived.name not in (request.includeDerived or []):
				continue
			for name in derived.path or []:
				if name and name not in required_names:
					required_names.append(name)
		links_by_name = {link.name: link for link in ontology.virtualLinks or []}
		return [links_by_name[name] for name in required_names if name in links_by_name]

	@staticmethod
	def _build_source(
			ontology: VirtualOntology, request: OntologyQueryRequest,
			root_object: VirtualObject, datasource_id: Optional[DataSourceId],
			objects: List[VirtualObject], links: List[VirtualLink]) -> SourceQueryPlan:
		object_ids = {obj.id for obj in objects}
		internal_links = [
			link for link in links
			if link.sourceObjectId in object_ids and link.targetObjectId in object_ids]
		source_ontology = ontology.model_copy(update={
			'virtualObjects': objects,
			'virtualLinks': internal_links,
		})
		local_root = root_object if root_object.id in object_ids else None
		return SourceQueryPlan(datasource_id, source_ontology, request, local_root)
