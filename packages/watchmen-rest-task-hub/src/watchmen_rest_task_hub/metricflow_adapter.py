from typing import Any, Dict, Optional

import requests
from watchmen_auth import PrincipalService
from watchmen_task_hub.model import AdapterCapabilities, EngineRunSnapshot, RunHandle, TaskDefinition, TaskRun, \
	TaskRunStatus, TaskType
from watchmen_task_hub.service import TaskCapabilityException

from .settings import TaskHubSettings, taskhub_settings


class MetricFlowMaterializationAdapter:
	name = 'metricflow-materialization'
	task_type = TaskType.MATERIALIZATION

	def __init__(self, settings: TaskHubSettings = taskhub_settings):
		self.settings = settings

	def capabilities(self) -> AdapterCapabilities:
		return AdapterCapabilities(run=True, rerun=True, setEnabled=True, managedSchedule=True)

	def endpoint(self, path: str) -> str:
		base_url = self.settings.TASKHUB_METRICFLOW_BASE_URL.rstrip('/')
		if not base_url:
			raise TaskCapabilityException('TASKHUB_METRICFLOW_BASE_URL is not configured.')
		return f'{base_url}{path}'

	def post(self, path: str, payload: Dict[str, Any], run_id: Optional[str] = None) -> Any:
		headers = {'Authorization': f'Bearer {self.settings.TASKHUB_METRICFLOW_PAT}'}
		if run_id is not None:
			headers['Idempotency-Key'] = run_id
		response = requests.post(
			self.endpoint(path), json=payload, headers=headers,
			timeout=self.settings.TASKHUB_ENGINE_TIMEOUT_SECONDS, allow_redirects=False)
		response.raise_for_status()
		return response.json()

	def run(
			self, task: TaskDefinition, principal: PrincipalService, run: TaskRun, params: dict
	) -> RunHandle:
		if task.engineRef.kind not in ('metricflow', 'materialization'):
			raise TaskCapabilityException('Materialization tasks must reference a materialization entity.')
		result = self.post('/metricflow/materialization/run', {
			'materializationIds': [task.engineRef.id]
		}, run.runId)
		if not isinstance(result, list) or not result:
			raise TaskCapabilityException('MetricFlow returned no materialization run.')
		engine_run = next((item for item in result if item.get('materializationId') == task.engineRef.id), result[0])
		engine_run_id = engine_run.get('runId')
		if not engine_run_id:
			raise TaskCapabilityException('MetricFlow returned a run without runId.')
		return RunHandle(
			engineRunKey=f'metricflow:{engine_run_id}',
			executionTarget=self.settings.TASKHUB_METRICFLOW_EXECUTION_TARGET or None,
			resultRefs={
				'engineRunId': engine_run_id,
				'materializationId': task.engineRef.id
			})

	def set_enabled(self, task: TaskDefinition, enabled: bool) -> None:
		self.post('/metricflow/materialization', {
			'materializationId': task.engineRef.id,
			'enabled': enabled
		})

	def poll_run(self, handle: RunHandle) -> Optional[EngineRunSnapshot]:
		engine_run_id = (handle.resultRefs or {}).get('engineRunId') \
			or handle.engineRunKey.removeprefix('metricflow:')
		result = self.post('/metricflow/materialization/runs/page', {
			'keyword': engine_run_id,
			'pageNumber': 1,
			'pageSize': 100
		})
		rows = result.get('data', []) if isinstance(result, dict) else []
		engine_run = next((item for item in rows if item.get('runId') == engine_run_id), None)
		if engine_run is None:
			return None
		status = engine_run.get('status')
		if status not in {
			TaskRunStatus.PENDING.value, TaskRunStatus.RUNNING.value,
			TaskRunStatus.SUCCESS.value, TaskRunStatus.FAILED.value
		}:
			raise TaskCapabilityException(f'Unsupported MetricFlow run status: {status}.')
		return EngineRunSnapshot(
			status=status,
			rowCount=engine_run.get('rowCount'),
			errorMessage=engine_run.get('errorMessage'),
			resultRefs={
				**handle.resultRefs,
				'engine': engine_run.get('engine'),
				'startedAt': engine_run.get('startedAt'),
				'finishedAt': engine_run.get('finishedAt'),
				'durationMs': engine_run.get('durationMs')
			})
