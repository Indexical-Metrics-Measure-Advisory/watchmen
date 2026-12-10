import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

from watchmen_task_hub.model import EngineRef, ExecutionMode, ScheduleMode, TaskDefinition, TaskRun, TaskRunStatus, \
	TaskSchedule, TaskType, TriggerType

from watchmen_rest_task_hub.worker import TaskHubWorker


class FakeStorage:
	def begin(self):
		pass

	def commit_and_close(self):
		pass

	def rollback_and_close(self):
		pass

	def close(self):
		pass


class TaskHubWorkerTest(unittest.TestCase):
	def setUp(self):
		self.task = TaskDefinition(
			taskId='task-1', name='Daily revenue', taskType=TaskType.MATERIALIZATION,
			executionMode=ExecutionMode.SCHEDULED,
			engineRef=EngineRef(kind='metricflow', id='materialization-1'),
			schedule=TaskSchedule(mode=ScheduleMode.MANAGED, timeOfDay='02:00', timezone='Asia/Shanghai'),
			tenantId='tenant-1')
		self.run = TaskRun(
			runId='run-1', taskId='task-1', taskType=TaskType.MATERIALIZATION,
			instanceKey='schedule:2026-11-03T02:00:00+08:00', processDate=date(2026, 11, 3),
			status=TaskRunStatus.PENDING, triggerType=TriggerType.SCHEDULE,
			idempotencyKey='request-1', engineRunKey='taskhub:run-1', tenantId='tenant-1')
		self.orchestration = SimpleNamespace(
			trigger=Mock(return_value=self.run), dispatch=Mock(return_value=self.run),
			reevaluate_waiting=Mock(return_value=[]), skip_timed_out_waiting=Mock(return_value=[]),
			get_run=Mock(return_value=self.run), get_task=Mock(return_value=self.task),
			poll=Mock(return_value=self.run), recover_skipped_downstream=Mock(return_value=[]))
		self.services = SimpleNamespace(
			storage=FakeStorage(),
			tasks=SimpleNamespace(find_all=Mock(return_value=[self.task])),
			runs=SimpleNamespace(
				find_pending=Mock(return_value=[self.run]), find_running=Mock(return_value=[self.run])),
			run_orchestration=self.orchestration)
		self.adapter = SimpleNamespace(name='metricflow')
		self.registry = SimpleNamespace(get=Mock(return_value=self.adapter))
		self.worker = TaskHubWorker(
			service_factory=lambda principal: self.services,
			adapter_registry=self.registry)

	def test_managed_schedule_triggers_and_dispatches_once(self):
		now = datetime(2026, 11, 2, 18, 5, tzinfo=timezone.utc)
		self.worker.trigger_scheduled(now)
		self.worker.trigger_scheduled(now.replace(hour=19))
		self.orchestration.trigger.assert_called_once()
		args = self.orchestration.trigger.call_args.args
		self.assertEqual('task-1', args[0])
		self.assertEqual(TriggerType.SCHEDULE, args[2])
		fire_time = self.orchestration.trigger.call_args.kwargs['scheduled_fire_time']
		self.assertEqual('2026-11-03T02:00:00+08:00', fire_time.isoformat())
		self.orchestration.dispatch.assert_called_once_with('run-1', self.adapter, {})

	def test_waiting_runs_are_reevaluated_and_pending_runs_dispatched(self):
		self.worker.dispatch_pending()
		self.orchestration.reevaluate_waiting.assert_called_once()
		self.orchestration.skip_timed_out_waiting.assert_called_once()
		self.orchestration.dispatch.assert_called_once()

	def test_running_runs_are_polled(self):
		self.run.status = TaskRunStatus.RUNNING
		now = datetime(2026, 11, 2, 18, 5, tzinfo=timezone.utc)
		self.run.startedAt = now.astimezone().replace(tzinfo=None)
		self.worker.poll_running(now)
		self.orchestration.poll.assert_called_once_with('run-1', self.adapter)

	def test_running_run_becomes_stale_after_callback_deadline(self):
		self.run.status = TaskRunStatus.RUNNING
		self.run.startedAt = datetime(2026, 11, 2, 15, tzinfo=timezone.utc)
		self.orchestration.transition = Mock(return_value=self.run)
		self.worker.poll_running(datetime(2026, 11, 2, 18, 5, tzinfo=timezone.utc))
		self.orchestration.poll.assert_not_called()
		self.assertEqual(TaskRunStatus.STALE, self.orchestration.transition.call_args.args[1])


if __name__ == '__main__':
	unittest.main()
