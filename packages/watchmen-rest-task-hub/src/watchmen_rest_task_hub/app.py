from typing import Callable, Optional

from fastapi import FastAPI
from watchmen_meta.auth import build_find_user_by_name, build_find_user_by_pat, is_token_revoked
from watchmen_model.admin import User
from watchmen_rest import RestApp

from .settings import TaskHubSettings, taskhub_settings


class TaskHubApp(RestApp):
	def get_settings(self) -> TaskHubSettings:
		return self.settings

	def build_find_user_by_name(self) -> Callable[[str], Optional[User]]:
		return build_find_user_by_name()

	def build_find_user_by_pat(self) -> Callable[[str], Optional[User]]:
		return build_find_user_by_pat()

	def build_find_revoked_token(self) -> Callable[[str], bool]:
		return is_token_revoked

	def post_construct(self, app: FastAPI) -> None:
		from watchmen_task_hub.model import TaskType
		from .adapter_registry import register_task_adapter, task_adapter_registry
		from .metricflow_adapter import MetricFlowMaterializationAdapter
		if not any(adapter.task_type == TaskType.MATERIALIZATION for adapter in task_adapter_registry.list()):
			register_task_adapter(MetricFlowMaterializationAdapter())

	def on_startup(self, app: FastAPI) -> None:
		from .worker import start_taskhub_worker
		start_taskhub_worker()

	def on_shutdown(self, app: FastAPI) -> None:
		from .worker import stop_taskhub_worker
		stop_taskhub_worker()


taskhub_app = TaskHubApp(taskhub_settings)
