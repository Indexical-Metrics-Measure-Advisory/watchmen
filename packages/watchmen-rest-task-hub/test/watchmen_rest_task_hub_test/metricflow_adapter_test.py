import json
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from watchmen_auth import fake_tenant_admin
from watchmen_task_hub.model import EngineRef, ExecutionMode, TaskDefinition, TaskRun, TaskRunStatus, TaskType, TriggerType

from watchmen_rest_task_hub.metricflow_adapter import MetricFlowMaterializationAdapter
from watchmen_rest_task_hub.settings import TaskHubSettings


class MetricFlowAdapterTest(unittest.TestCase):
	def setUp(self):
		self.requests = []
		adapter_test = self

		class Handler(BaseHTTPRequestHandler):
			def do_POST(self):
				body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
				adapter_test.requests.append({'path': self.path, 'body': body, 'headers': self.headers})
				if self.path == '/metricflow/materialization/run':
					payload = [{
						'runId': 'engine-run-1', 'materializationId': 'materialization-1',
						'status': 'RUNNING'
					}]
				elif self.path == '/metricflow/materialization/runs/page':
					payload = {'data': [{
						'runId': 'engine-run-1', 'materializationId': 'materialization-1',
						'status': 'SUCCESS', 'rowCount': 9, 'engine': 'DUCKDB'
					}]}
				elif self.path == '/metricflow/materialization':
					payload = {'materializationId': body['materializationId'], 'enabled': body['enabled']}
				else:
					self.send_response(404)
					self.end_headers()
					return
				encoded = json.dumps(payload).encode('utf-8')
				self.send_response(200)
				self.send_header('Content-Type', 'application/json')
				self.send_header('Content-Length', str(len(encoded)))
				self.end_headers()
				self.wfile.write(encoded)

			def log_message(self, format, *args):
				pass

		self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
		self.thread = Thread(target=self.server.serve_forever, daemon=True)
		self.thread.start()
		self.settings = TaskHubSettings(
			TASKHUB_METRICFLOW_BASE_URL=f'http://127.0.0.1:{self.server.server_port}',
			TASKHUB_METRICFLOW_PAT='test-token', TASKHUB_ENGINE_TIMEOUT_SECONDS=2)
		self.adapter = MetricFlowMaterializationAdapter(self.settings)

	def tearDown(self):
		self.server.shutdown()
		self.server.server_close()
		self.thread.join(timeout=2)

	def test_runs_and_polls_real_metricflow_http_contract(self):
		task = TaskDefinition(
			taskId='task-1', name='Revenue', taskType=TaskType.MATERIALIZATION,
			executionMode=ExecutionMode.SCHEDULED,
			engineRef=EngineRef(kind='materialization', id='materialization-1'), tenantId='tenant-1')
		run = TaskRun(
			runId='taskhub-run-1', taskId='task-1', taskType=TaskType.MATERIALIZATION,
			instanceKey='day:2026-11-11', processDate=date(2026, 11, 11),
			status=TaskRunStatus.RUNNING, triggerType=TriggerType.SCHEDULE,
			idempotencyKey='taskhub-run-1', engineRunKey='taskhub:taskhub-run-1', tenantId='tenant-1')
		handle = self.adapter.run(task, fake_tenant_admin('tenant-1'), run, {})
		self.assertEqual('metricflow:engine-run-1', handle.engineRunKey)
		snapshot = self.adapter.poll_run(handle)
		self.assertEqual(TaskRunStatus.SUCCESS.value, snapshot.status)
		self.assertEqual(9, snapshot.rowCount)
		self.assertEqual('DUCKDB', snapshot.resultRefs['engine'])
		trigger = self.requests[0]
		self.assertEqual('Bearer test-token', trigger['headers']['Authorization'])
		self.assertEqual('taskhub-run-1', trigger['headers']['Idempotency-Key'])
		self.assertEqual(['materialization-1'], trigger['body']['materializationIds'])
		self.assertEqual('engine-run-1', self.requests[1]['body']['keyword'])

	def test_updates_materialization_enabled_state(self):
		self.assertTrue(self.adapter.capabilities().setEnabled)
		task = TaskDefinition(
			taskId='task-1', name='Revenue', taskType=TaskType.MATERIALIZATION,
			engineRef=EngineRef(kind='materialization', id='materialization-1'))
		self.adapter.set_enabled(task, False)
		self.assertEqual('/metricflow/materialization', self.requests[0]['path'])
		self.assertEqual({'materializationId': 'materialization-1', 'enabled': False}, self.requests[0]['body'])


if __name__ == '__main__':
	unittest.main()
