import unittest

from watchmen_metricflow.ontology.query_planner import OntologyQueryPlanner
from watchmen_metricflow.ontology.schema import OntologyQueryRequest
from watchmen_model.admin import DerivedAttribute, VirtualLink, VirtualObject, VirtualOntology


def make_object(object_id, datasource_id, derived_attributes=None):
	return VirtualObject(
		id=object_id, name=object_id, datasourceId=datasource_id,
		physicalTables=[], attributes=[], derivedAttributes=derived_attributes or [])


def make_ontology(objects, links=None):
	return VirtualOntology(
		ontologyId='ontology-1', name='test', virtualObjects=objects, virtualLinks=links or [])


class TestOntologyQueryPlanner(unittest.TestCase):
	def test_single_source_plan_contains_only_required_objects_and_links(self):
		derived = DerivedAttribute(name='customer_count', path=['customer_link'], targetField='id')
		root = make_object('policy', 'ds-1', [derived])
		customer = make_object('customer', 'ds-1')
		unused = make_object('unused', 'ds-2')
		link = VirtualLink(
			id='customer_link', name='customer_link', sourceObjectId='policy', targetObjectId='customer')
		ontology = make_ontology([root, customer, unused], [link])
		request = OntologyQueryRequest(virtualObjectId='policy', includeDerived=['customer_count'])

		plan = OntologyQueryPlanner().plan(ontology, request)

		self.assertFalse(plan.is_federated)
		self.assertEqual(plan.single_source.datasource_id, 'ds-1')
		self.assertEqual(
			[obj.id for obj in plan.single_source.ontology.virtualObjects], ['policy', 'customer'])
		self.assertEqual([link.name for link in plan.single_source.ontology.virtualLinks], ['customer_link'])

	def test_unrequested_derived_link_does_not_include_other_datasource(self):
		derived = DerivedAttribute(name='customer_count', path=['customer_link'], targetField='id')
		root = make_object('policy', 'ds-1', [derived])
		customer = make_object('customer', 'ds-2')
		link = VirtualLink(
			id='customer_link', name='customer_link', sourceObjectId='policy', targetObjectId='customer')
		ontology = make_ontology([root, customer], [link])
		request = OntologyQueryRequest(virtualObjectId='policy', fields=['policy_id'])

		plan = OntologyQueryPlanner().plan(ontology, request)

		self.assertFalse(plan.is_federated)
		self.assertEqual([obj.id for obj in plan.single_source.ontology.virtualObjects], ['policy'])
		self.assertEqual(plan.cross_source_joins, [])

	def test_cross_source_derived_link_builds_federated_plan(self):
		derived = DerivedAttribute(name='customer_count', path=['customer_link'], targetField='id')
		root = make_object('policy', 'ds-1', [derived])
		customer = make_object('customer', 'ds-2')
		link = VirtualLink(
			id='customer_link', name='customer_link', sourceObjectId='policy', targetObjectId='customer')
		ontology = make_ontology([root, customer], [link])
		request = OntologyQueryRequest(virtualObjectId='policy', includeDerived=['customer_count'])

		plan = OntologyQueryPlanner().plan(ontology, request)

		self.assertTrue(plan.is_federated)
		self.assertEqual(plan.datasource_ids, ['ds-1', 'ds-2'])
		self.assertEqual(len(plan.cross_source_joins), 1)
		self.assertEqual(plan.cross_source_joins[0].link, link)
		self.assertIs(plan.sources[0].root_object, root)

	def test_missing_root_keeps_compiler_error_path(self):
		ontology = make_ontology([make_object('policy', 'ds-1')])
		request = OntologyQueryRequest(virtualObjectId='missing')
		plan = OntologyQueryPlanner().plan(ontology, request)
		self.assertIsNone(plan.root_object)
		self.assertFalse(plan.is_federated)
		self.assertIs(plan.single_source.ontology, ontology)


if __name__ == '__main__':
	unittest.main()
