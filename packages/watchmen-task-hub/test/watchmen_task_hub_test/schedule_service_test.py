import unittest
from datetime import date, datetime, timezone

from watchmen_task_hub.model import EngineRef, ExecutionMode, MisfirePolicy, RunRequest, ScheduleFrequency, ScheduleMode, \
	TaskDefinition, TaskSchedule, TaskType
from watchmen_task_hub.service import TaskScheduleService, TaskValidationException


class TaskScheduleServiceTest(unittest.TestCase):
	def setUp(self):
		self.service = TaskScheduleService()
		self.task = TaskDefinition(
			name='Daily metric', taskType=TaskType.MATERIALIZATION, executionMode=ExecutionMode.SCHEDULED,
			engineRef=EngineRef(kind='metricflow', id='metric-1'),
			schedule=TaskSchedule(mode=ScheduleMode.MANAGED, timeOfDay='02:00'))

	def test_supports_structured_frequencies(self):
		for schedule in (
			TaskSchedule(frequency=ScheduleFrequency.DAILY, timeOfDay='02:00'),
			TaskSchedule(frequency=ScheduleFrequency.WEEKLY, timeOfDay='02:00', weekday=1),
			TaskSchedule(frequency=ScheduleFrequency.MONTHLY, timeOfDay='02:00', dayOfMonth=1),
			TaskSchedule(frequency=ScheduleFrequency.INTERVAL, intervalMinutes=30),
			TaskSchedule(frequency=ScheduleFrequency.CRON, cronExpression='0 2 * * *'),
			TaskSchedule(frequency=ScheduleFrequency.EVENT),
			TaskSchedule(frequency=ScheduleFrequency.STREAMING)
		):
			self.service.validate(schedule)

	def test_rejects_incomplete_or_invalid_schedule(self):
		with self.assertRaises(TaskValidationException):
			self.service.validate(TaskSchedule(frequency=ScheduleFrequency.WEEKLY, timeOfDay='02:00'))
		with self.assertRaises(TaskValidationException):
			self.service.validate(TaskSchedule(frequency=ScheduleFrequency.CRON, cronExpression='every day'))
		with self.assertRaises(TaskValidationException):
			self.service.validate(TaskSchedule(frequency=ScheduleFrequency.CRON, cronExpression='0 2 * * 99'))
		with self.assertRaises(TaskValidationException):
			self.service.validate(TaskSchedule(timeOfDay='25:00'))
		with self.assertRaises(TaskValidationException):
			self.service.validate(TaskSchedule(timezone='Not/AZone'))

	def test_builds_day_window_occurrence_and_schedule_keys(self):
		request = RunRequest(processDate=date(2026, 11, 2))
		self.assertEqual('day:2026-11-02', self.service.build_instance_key(request, self.task)[0])
		request.windowStart = datetime(2026, 11, 2, tzinfo=timezone.utc)
		request.windowEnd = datetime(2026, 11, 3, tzinfo=timezone.utc)
		self.assertTrue(self.service.build_instance_key(request, self.task)[0].startswith('window:'))
		request = RunRequest(processDate=date(2026, 11, 2), occurrence=datetime(2026, 11, 2, 2, tzinfo=timezone.utc))
		self.assertTrue(self.service.build_instance_key(request, self.task)[0].startswith('occurrence:'))
		key, process_date = self.service.build_instance_key(
			RunRequest(), self.task, datetime(2026, 11, 2, 18, tzinfo=timezone.utc))
		self.assertTrue(key.startswith('schedule:'))
		self.assertEqual(date(2026, 11, 3), process_date)

	def test_requires_explicit_process_date_and_timezone(self):
		with self.assertRaises(TaskValidationException):
			self.service.build_instance_key(RunRequest(), self.task)
		with self.assertRaises(TaskValidationException):
			self.service.build_instance_key(RunRequest(processDate=date(2026, 11, 2), occurrence=datetime(2026, 11, 2)), self.task)

	def test_managed_cron_catches_up_all_missed_occurrences(self):
		self.task.schedule = TaskSchedule(
			mode=ScheduleMode.MANAGED, frequency=ScheduleFrequency.CRON,
			cronExpression='*/10 * * * *', timezone='UTC', graceMinutes=30)
		occurrences = self.service.due_occurrences(
			self.task, datetime(2026, 11, 2, 10, 25, tzinfo=timezone.utc),
			datetime(2026, 11, 2, 10, 20, tzinfo=timezone.utc))
		self.assertEqual([10, 10, 10], [item.hour for item in occurrences])
		self.assertEqual([0, 10, 20], [item.minute for item in occurrences])

	def test_misfire_skip_and_fire_once_policies(self):
		now = datetime(2026, 11, 2, 10, 25, tzinfo=timezone.utc)
		since = datetime(2026, 11, 2, 10, 15, tzinfo=timezone.utc)
		self.task.schedule = TaskSchedule(
			mode=ScheduleMode.MANAGED, frequency=ScheduleFrequency.CRON,
			cronExpression='*/10 * * * *', timezone='UTC', misfirePolicy=MisfirePolicy.SKIP)
		skipped = self.service.due_occurrences(self.task, now, since)
		self.assertEqual([20], [item.minute for item in skipped])
		self.task.schedule.misfirePolicy = MisfirePolicy.FIRE_ONCE
		fire_once = self.service.due_occurrences(self.task, now, since)
		self.assertEqual([20], [item.minute for item in fire_once])

	def test_daily_schedule_uses_task_timezone(self):
		occurrences = self.service.due_occurrences(
			self.task, datetime(2026, 11, 2, 18, 5, tzinfo=timezone.utc),
			datetime(2026, 11, 2, 17, 55, tzinfo=timezone.utc))
		self.assertEqual(1, len(occurrences))
		self.assertEqual('2026-11-03T02:00:00+08:00', occurrences[0].isoformat())

	def test_interval_schedule_fires_aligned_occurrences(self):
		self.task.schedule = TaskSchedule(
			mode=ScheduleMode.MANAGED, frequency=ScheduleFrequency.INTERVAL,
			intervalMinutes=15, timezone='UTC')
		occurrences = self.service.due_occurrences(
			self.task, datetime(2026, 11, 2, 10, 20, tzinfo=timezone.utc),
			datetime(2026, 11, 2, 10, 1, tzinfo=timezone.utc))
		self.assertEqual([0, 15], [item.minute for item in occurrences])
		self.assertTrue(all(item.second == 0 and item.microsecond == 0 for item in occurrences))

	def test_mirrored_schedule_is_not_fired_by_task_hub(self):
		self.task.schedule.mode = ScheduleMode.MIRRORED
		self.assertEqual([], self.service.due_occurrences(
			self.task, datetime(2026, 11, 2, 18, 5, tzinfo=timezone.utc),
			datetime(2026, 11, 2, 17, 55, tzinfo=timezone.utc)))

	def test_idempotency_hash_excludes_key_and_is_canonical(self):
		first = RunRequest(processDate=date(2026, 11, 2), params={'b': 2, 'a': 1}, idempotencyKey='one')
		second = RunRequest(processDate=date(2026, 11, 2), params={'a': 1, 'b': 2}, idempotencyKey='two')
		self.assertEqual(self.service.request_hash(first), self.service.request_hash(second))


if __name__ == '__main__':
	unittest.main()
