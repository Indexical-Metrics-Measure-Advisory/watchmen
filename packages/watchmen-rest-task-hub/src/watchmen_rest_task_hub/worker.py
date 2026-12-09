from datetime import datetime, timedelta, timezone
from logging import getLogger
from typing import Callable, List, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from watchmen_auth import PrincipalService, fake_super_admin, fake_tenant_admin
from watchmen_storage import InsertConflictException, OptimisticLockException
from watchmen_task_hub.meta.common import value_of
from watchmen_task_hub.model import RunRequest, TaskDefinition, TaskRunStatus, TriggerType
from watchmen_task_hub.service import TaskCapabilityException, TaskConflictException, TaskScheduleService

from .adapter_registry import TaskAdapterRegistry, task_adapter_registry
from .dependencies import TaskHubServices, transaction
from .settings import TaskHubSettings, taskhub_settings

logger = getLogger(__name__)


def default_service_factory(principal: Optional[PrincipalService]) -> TaskHubServices:
	return TaskHubServices(principal or fake_super_admin())


class TaskHubWorker:
	def __init__(
			self, service_factory: Callable[[Optional[PrincipalService]], TaskHubServices] = default_service_factory,
			adapter_registry: TaskAdapterRegistry = task_adapter_registry,
			settings: TaskHubSettings = taskhub_settings,
			schedule_service: Optional[TaskScheduleService] = None
	):
		self.service_factory = service_factory
		self.adapter_registry = adapter_registry
		self.settings = settings
		self.schedule_service = schedule_service or TaskScheduleService()
		self.last_schedule_scan: Optional[datetime] = None

	def load_tasks(self) -> List[TaskDefinition]:
		services = self.service_factory(None)
		with transaction(services):
			return services.tasks.find_all()

	def trigger_scheduled(self, now: Optional[datetime] = None) -> None:
		moment = now or datetime.now(timezone.utc)
		since = self.last_schedule_scan or moment - timedelta(seconds=self.settings.TASKHUB_SCHEDULE_INTERVAL)
		try:
			tasks = self.load_tasks()
			for task in tasks:
				occurrences = self.schedule_service.due_occurrences(task, moment, since)
				for fire_time in occurrences:
					self.trigger_occurrence(task, fire_time)
		finally:
			self.last_schedule_scan = moment

	def trigger_occurrence(self, task: TaskDefinition, fire_time: datetime) -> None:
		services = self.service_factory(fake_tenant_admin(task.tenantId, user_name='taskhub-scheduler'))
		try:
			with transaction(services):
				run = services.run_orchestration.trigger(
					task.taskId,
					RunRequest(processDate=fire_time.date(), params=task.params or {}),
					TriggerType.SCHEDULE,
					scheduled_fire_time=fire_time)
				if value_of(run.status) == TaskRunStatus.PENDING.value:
					services.run_orchestration.dispatch(
						run.runId, self.adapter_registry.get(task.taskType), task.params or {})
		except (InsertConflictException, OptimisticLockException):
			logger.debug('Scheduled instance of task [%s] was already claimed.', task.taskId)
		except (TaskConflictException, TaskCapabilityException) as e:
			logger.warning('Scheduled instance of task [%s] was not dispatched: %s', task.taskId, str(e))

	def dispatch_pending(self) -> None:
		for tenant_id in {task.tenantId for task in self.load_tasks()}:
			services = self.service_factory(fake_tenant_admin(tenant_id, user_name='taskhub-orchestrator'))
			with transaction(services):
				services.run_orchestration.reevaluate_waiting()
				services.run_orchestration.skip_timed_out_waiting()
				pending_ids = [run.runId for run in services.runs.find_pending(tenant_id)]
			for run_id in pending_ids:
				self.dispatch_one(tenant_id, run_id)

	def dispatch_one(self, tenant_id: str, run_id: str) -> None:
		services = self.service_factory(fake_tenant_admin(tenant_id, user_name='taskhub-orchestrator'))
		try:
			with transaction(services):
				run = services.run_orchestration.get_run(run_id)
				task = services.run_orchestration.get_task(run.taskId)
				services.run_orchestration.dispatch(
					run_id, self.adapter_registry.get(run.taskType), task.params or {})
		except (InsertConflictException, OptimisticLockException):
			logger.debug('Pending run [%s] was already claimed.', run_id)
		except (TaskConflictException, TaskCapabilityException) as e:
			logger.warning('Pending run [%s] was not dispatched: %s', run_id, str(e))

	def poll_running(self, now: Optional[datetime] = None) -> None:
		moment = now or datetime.now(timezone.utc)
		for tenant_id in {task.tenantId for task in self.load_tasks()}:
			services = self.service_factory(fake_tenant_admin(tenant_id, user_name='taskhub-poller'))
			with transaction(services):
				running_ids = [run.runId for run in services.runs.find_running(tenant_id)]
			for run_id in running_ids:
				self.poll_one(tenant_id, run_id, moment)

	def poll_one(self, tenant_id: str, run_id: str, now: datetime) -> None:
		services = self.service_factory(fake_tenant_admin(tenant_id, user_name='taskhub-poller'))
		try:
			with transaction(services):
				run = services.run_orchestration.get_run(run_id)
				started_at = run.startedAt
				if started_at is not None:
					compare_time = now.astimezone().replace(tzinfo=None) if started_at.tzinfo is None else now
					if compare_time - started_at > timedelta(minutes=self.settings.TASKHUB_CALLBACK_TIMEOUT_MINUTES):
						run = services.run_orchestration.transition(
							run, TaskRunStatus.STALE, error_code='RUN_TIMEOUT',
							error_message='Engine did not report a terminal status before the callback deadline.')
						services.run_orchestration.recover_skipped_downstream(run)
						return
				services.run_orchestration.poll(run_id, self.adapter_registry.get(run.taskType))
		except (InsertConflictException, OptimisticLockException):
			logger.debug('Running instance [%s] was updated by another node.', run_id)
		except Exception as e:
			logger.warning('Failed to poll run [%s]: %s', run_id, str(e))


worker: Optional[TaskHubWorker] = None
scheduler: Optional[BackgroundScheduler] = None


def run_job(action: Callable[[], None]) -> None:
	try:
		action()
	except Exception as e:
		logger.error('Task Hub worker job failed: %s', str(e), exc_info=True)


def start_taskhub_worker() -> None:
	global worker, scheduler
	if scheduler is not None:
		return
	if not taskhub_settings.TASKHUB_SCHEDULER_ON:
		logger.info('Task Hub scheduler is off.')
		return
	worker = TaskHubWorker()
	scheduler = BackgroundScheduler()
	scheduler.add_job(
		lambda: run_job(worker.trigger_scheduled),
		IntervalTrigger(seconds=taskhub_settings.TASKHUB_SCHEDULE_INTERVAL),
		id='taskhub-schedule', max_instances=1, coalesce=True)
	scheduler.add_job(
		lambda: run_job(worker.dispatch_pending),
		IntervalTrigger(seconds=taskhub_settings.TASKHUB_DEPENDENCY_EVAL_INTERVAL),
		id='taskhub-orchestration', max_instances=1, coalesce=True)
	scheduler.add_job(
		lambda: run_job(worker.poll_running),
		IntervalTrigger(seconds=taskhub_settings.TASKHUB_SYNC_INTERVAL),
		id='taskhub-poll', max_instances=1, coalesce=True)
	scheduler.start()
	logger.info('Task Hub scheduler and workers started.')


def stop_taskhub_worker() -> None:
	global worker, scheduler
	if scheduler is not None:
		scheduler.shutdown(wait=False)
	scheduler = None
	worker = None
