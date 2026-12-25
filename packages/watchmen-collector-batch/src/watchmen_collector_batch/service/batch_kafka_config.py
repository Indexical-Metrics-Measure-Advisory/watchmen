from typing import Optional

from watchmen_auth import PrincipalService
from watchmen_meta.common import ask_meta_storage, ask_snowflake_generator
from watchmen_meta.system import KafkaCollectorConfigService
from watchmen_model.system import KafkaCollectorConfig


class CollectorBatchKafkaConfigService:
    
    def __init__(self, principal_service: PrincipalService):
        self.principalService = principal_service
        self.kafka_config_service = KafkaCollectorConfigService(ask_meta_storage(), ask_snowflake_generator(), self.principalService)
    
    def find_config_by_id(self, config_id: str) -> Optional[KafkaCollectorConfig]:
        self.kafka_config_service.begin_transaction()
        try:
            # noinspection PyTypeChecker
            kafka_config: KafkaCollectorConfig = self.kafka_config_service.find_by_id(config_id)
            if kafka_config is None:
                return None
            return kafka_config
        finally:
            self.kafka_config_service.close_transaction()
    
    def find_config_by_name(self, name: str) -> Optional[KafkaCollectorConfig]:
        self.kafka_config_service.begin_transaction()
        try:
            # noinspection PyTypeChecker
            kafka_config: KafkaCollectorConfig = self.kafka_config_service.find_by_name(name)
            return kafka_config
        finally:
            self.kafka_config_service.close_transaction()
            

def get_collector_batch_kafka_config_service(principal_service: PrincipalService) -> CollectorBatchKafkaConfigService:
    return CollectorBatchKafkaConfigService(principal_service)