import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _metric_test_base import console_principal
from fastapi import HTTPException
from sqlalchemy import select

from watchmen_metricflow.ontology.query_plan import QueryExecutionResult, QueryPlan, SourceQueryPlan
from watchmen_metricflow.ontology.schema import OntologyQueryRequest
from watchmen_metricflow.ontology.service import OntologyDataAccessService
from watchmen_metricflow.ontology.single_source_executor import SingleSourceExecutor
from watchmen_metricflow.ontology.sql_compiler import CompiledOntologyQuery
from watchmen_model.admin import VirtualObject, VirtualOntology


def make_object(object_id='policy', datasource_id='ds-1'):
	return VirtualObject(
		id=object_id, name=object_id, datasourceId=datasource_id,
		physicalTables=[], attributes=[], derivedAttributes=[])


def make_plan(root=None, datasource_id='ds-1'):
	root = root or make_object(datasource_id=datasource_id)
	ontology = VirtualOntology(
		ontologyId='ontology-1', name='test', tenantId='tenant-1',
		virtualObjects=[root], virtualLinks=[])
	request = OntologyQueryRequest(virtualObjectId=root.id)
	source = SourceQueryPlan(datasource_id, ontology, request, root)
	return QueryPlan(root, [source], [])


class TestOntologyDataAccessService(unittest.TestCase):
	def _service(self, plan):
		ontology = plan.single_source.ontology if not plan.is_federated else plan.sources[0].ontology
		ontology_service = mock.MagicMock()
		ontology_service.find_by_id.return_value = ontology
		planner = mock.MagicMock()
		planner.plan.return_value = plan
		executor = mock.MagicMock()
		service = OntologyDataAccessService(
			console_principal(), ontology_service, query_planner=planner, query_executor=executor)
		service._prepare_request = mock.MagicMock()
		service.security = mock.MagicMock()
		service.security.mask_rows.side_effect = lambda ont, vo, rows, principal: rows
		return service, planner, executor

	def test_query_uses_plan_and_masks_result(self):
		plan = make_plan()
		service, planner, executor = self._service(plan)
		executor.execute.return_value = QueryExecutionResult(plan.root_object, [{'value': 1}])

		response = service.query('ontology-1', plan.single_source.request)

		self.assertEqual(response.virtualObject, 'policy')
		self.assertEqual(response.rows, [{'value': 1}])
		planner.plan.assert_called_once_with(plan.single_source.ontology, plan.single_source.request)
		executor.execute.assert_called_once_with(plan)
		service.security.mask_rows.assert_called_once()

	def test_compile_preview_shares_plan_without_resolving_engine(self):
		plan = make_plan()
		service, planner, executor = self._service(plan)
		compiled = CompiledOntologyQuery(select(1), ['value'], plan.root_object)
		executor.compile.return_value = compiled

		result = service.compile_preview('ontology-1', plan.single_source.request)

		self.assertEqual(result['labels'], ['value'])
		self.assertIn('SELECT', result['sql'])
		executor.compile.assert_called_once_with(plan, resolve_dialect=False)

	def test_cross_source_query_is_rejected_before_execution(self):
		plan = make_plan()
		other = make_object('customer', 'ds-2')
		other_source = SourceQueryPlan(
			'ds-2', plan.single_source.ontology, plan.single_source.request, None)
		plan.sources.append(other_source)
		service, planner, executor = self._service(plan)

		with self.assertRaises(HTTPException) as ctx:
			service.query('ontology-1', plan.sources[0].request)

		self.assertEqual(ctx.exception.status_code, 400)
		self.assertIn('Cross-data-source', ctx.exception.detail)
		executor.execute.assert_not_called()


class TestSingleSourceExecutor(unittest.TestCase):
	def test_execute_compiles_with_engine_dialect_and_returns_rows(self):
		plan = make_plan()
		root = plan.root_object
		compiled = CompiledOntologyQuery(select(1), ['value'], root)
		compiler = mock.MagicMock()
		compiler.compile.return_value = compiled
		engine = mock.MagicMock()
		engine.dialect.name = 'postgresql'
		conn = engine.connect.return_value.__enter__.return_value
		conn.execute.return_value.fetchall.return_value = [SimpleNamespace(_mapping={'value': 1})]
		provider = mock.MagicMock()
		provider.get_engine.return_value = engine
		executor = SingleSourceExecutor(console_principal(), engine_provider=provider, compiler=compiler)

		result = executor.execute(plan)

		self.assertEqual(result.rows, [{'value': 1}])
		provider.get_engine.assert_called_once_with('ds-1')
		compiler.compile.assert_called_once_with(
			plan.single_source.ontology, plan.single_source.request, dialect_name='postgresql')

	def test_compile_preview_does_not_resolve_engine(self):
		plan = make_plan()
		compiler = mock.MagicMock()
		compiler.compile.return_value = CompiledOntologyQuery(select(1), ['value'], plan.root_object)
		provider = mock.MagicMock()
		executor = SingleSourceExecutor(console_principal(), engine_provider=provider, compiler=compiler)

		executor.compile(plan, resolve_dialect=False)

		provider.get_engine.assert_not_called()
		compiler.compile.assert_called_once_with(
			plan.single_source.ontology, plan.single_source.request, dialect_name=None)

	def test_unbound_source_compiles_and_returns_empty_rows(self):
		plan = make_plan(datasource_id=None)
		compiler = mock.MagicMock()
		compiler.compile.return_value = CompiledOntologyQuery(select(1), ['value'], plan.root_object)
		provider = mock.MagicMock()
		executor = SingleSourceExecutor(console_principal(), engine_provider=provider, compiler=compiler)

		result = executor.execute(plan)

		self.assertEqual(result.rows, [])
		provider.get_engine.assert_not_called()


if __name__ == '__main__':
	unittest.main()
