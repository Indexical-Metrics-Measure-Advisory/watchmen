from watchmen_utilities import ExtendedBaseSettings
from logging import getLogger

logger = getLogger(__name__)


class BatchCollectorSettings(ExtendedBaseSettings):
	BATCH_COLLECTOR_LOADING_SHARD_STEP_ROWS: int = 100000
	BATCH_COLLECTOR_PIPELINE_SHARD_STEP_ROWS: int = 100000
	

batch_collector_settings = BatchCollectorSettings()
logger.info(f'batch collector settings[{batch_collector_settings.dict()}].')


def ask_batch_collector_loading_shard_step_rows() -> int:
	return batch_collector_settings.BATCH_COLLECTOR_LOADING_SHARD_STEP_ROWS


def ask_batch_collector_pipeline_shard_step_rows() -> int:
	return batch_collector_settings.BATCH_COLLECTOR_PIPELINE_SHARD_STEP_ROWS