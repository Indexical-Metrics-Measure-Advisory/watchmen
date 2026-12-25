import logging
import threading
from datetime import datetime
from typing import Optional, List, Literal, Dict, Any

from watchmen_auth import fake_tenant_admin
from watchmen_collector_batch.model import FieldsMapping
from watchmen_collector_batch.storage import get_collector_batch_table_config_service, \
    get_batch_data_shard_service
from watchmen_data_kernel.meta import TopicService, DataSourceService
from watchmen_meta.common import ask_meta_storage, ask_snowflake_generator, ask_super_admin
from watchmen_storage import SnowflakeGenerator
from watchmen_utilities import deserialize_from_json, run
from .batch_chunk_producer import COLLECTOR_BATCH_KAFKA_CONFIG_NAME
from .batch_kafka_config import get_collector_batch_kafka_config_service
from .batch_kafka_worker import BatchKafkaWorker
from .batch_storage_service import get_batch_storage_by_data_source_id, get_schema_by_data_source_id
from .handler import run_pipeline

logger = logging.getLogger("batch-chunk-consumer")


FieldSide = Literal["source", "target"]


class BatchChunkConsumer:
    def __init__(self):
        self.meta_storage = ask_meta_storage()
        self.snowflake_generator = ask_snowflake_generator()
        self.principal_service = ask_super_admin()

        self.collector_batch_table_config_service = get_collector_batch_table_config_service(self.meta_storage,
                                                                                             self.snowflake_generator,
                                                                                             self.principal_service)
        self.data_shard_service = get_batch_data_shard_service(self.meta_storage,
                                                               self.snowflake_generator,
                                                               self.principal_service)
        self.kafka_config_service = get_collector_batch_kafka_config_service(self.principal_service)
        self.kafka_config = self.kafka_config_service.find_config_by_name(COLLECTOR_BATCH_KAFKA_CONFIG_NAME)
        self.worker: Optional[BatchKafkaWorker] = None
        self._thread: Optional[threading.Thread] = None

    def process_chunk_message(self, raw_payload: dict):
        """
        The corresponding worker business callback: retrieve a batch of primary keys and perform detail loading for the table.
        raw_payload: {shard_id, table_name, chunk_index, keys}
        """
        shard_id = raw_payload["shard_id"]
        config_id = raw_payload["config_id"]
        table_name = raw_payload["table_name"]
        chunk_index = raw_payload["chunk_index"]
        keys = raw_payload["keys"]
        tenant_id = raw_payload["tenant_id"]
        shard_type = raw_payload["shard_type"]

        logger.debug(
            "consumer receive chunk, shard=%s table=%s chunk_index=%s keys_count=%s, type=%s",
            shard_id, table_name, chunk_index, len(keys), shard_type
        )
        
        if shard_type == 1:
            self.batch_loading(tenant_id, config_id, keys)
        
        if shard_type == 2:
            pipeline_id = raw_payload["pipeline_id"]
            run(self.pipeline_executing(tenant_id, config_id, pipeline_id, keys))
    
    def batch_loading(self, tenant_id: str, config_id: int, keys: List):
        principal_service = fake_tenant_admin(tenant_id)
        collector_batch_table_config_service = get_collector_batch_table_config_service(ask_meta_storage(),
                                                                                        ask_snowflake_generator(),
                                                                                        principal_service)
        batch_table_config = collector_batch_table_config_service.find_config_by_id(config_id)
        source_batch_storage = get_batch_storage_by_data_source_id(batch_table_config.sourceDataSourceId, principal_service)
        source_schema = get_schema_by_data_source_id(batch_table_config.sourceDataSourceId, principal_service)
        target_batch_storage = get_batch_storage_by_data_source_id(batch_table_config.targetDataSourceId, principal_service)
        target_schema = get_schema_by_data_source_id(batch_table_config.targetDataSourceId, principal_service)
        
        select_columns = build_select_columns(batch_table_config.fieldsMapping)
        records = source_batch_storage.fetch_detail_by_keys(keys,
                                                            batch_table_config.sourceTableName,
                                                            batch_table_config.primaryKey,
                                                            select_columns,
                                                            source_schema)
        mapped_records = apply_field_mapping(records, batch_table_config.fieldsMapping)
        add_topic_system_columns(mapped_records, self.snowflake_generator, tenant_id)
        target_batch_storage.insert_or_merge_all("topic_"+batch_table_config.targetTableName,
                                                 batch_table_config.primaryKey,
                                                 build_select_columns(batch_table_config.fieldsMapping, "target"),
                                                 mapped_records,
                                                 500,
                                                 target_schema)
    
    async def pipeline_executing(self, tenant_id: str, topic_id: str, pipeline_id: str, keys: List):
        principal_service = fake_tenant_admin(tenant_id)
        topic = TopicService(principal_service).find_by_id(topic_id)
        datasource = DataSourceService(principal_service).find_by_id(topic.dataSourceId)
        batch_storage = get_batch_storage_by_data_source_id(datasource.dataSourceId, principal_service)
        schema = get_schema_by_data_source_id(datasource.dataSourceId, principal_service)
        records = batch_storage.fetch_detail_by_keys(keys,
                                                     "topic_"+topic.name,
                                                     ["id_"],
                                                     [],
                                                     schema)
        for record in records:
            await run_pipeline(topic.name, record, tenant_id, pipeline_id, str(self.snowflake_generator.next_id()))
            
        
    
    
    def start(self):
        self.worker = BatchKafkaWorker(cfg=self.kafka_config)
        # place worker's process as our chunk process
        self.worker.process = self._worker_process_adapter
        self._thread = threading.Thread(target=self.worker.start, daemon=True)
        self._thread.start()
        logger.info("BatchKafkaWorker thread started")

    def _worker_process_adapter(self, msg):
        raw = deserialize_from_json(msg.value())
        self.process_chunk_message(raw)

    def stop(self):
        if self.worker:
            self.worker.shutdown_flag = True
        if self._thread:
            self._thread.join(timeout=15)
            logger.info("BatchKafkaWorker thread joined")


def build_select_columns(fields_mappings: Optional[List[FieldsMapping]],
                         side: FieldSide = "source"
                         ) -> List[str]:
    """
    Combine sourceField from fieldsMapping into select_columns.
    Return unique source field names, ignore None sourceField.
    """
    if not fields_mappings:
        return []
    
    select_columns = []
    for mapping in fields_mappings:
        if side == "source":
            val = mapping.sourceField
        else:
            val = mapping.targetField
        
        if val is not None:
            select_columns.append(val)
    
    # deduplicate while preserving order
    seen = set()
    unique_cols = []
    for col in select_columns:
        if col not in seen:
            seen.add(col)
            unique_cols.append(col)
    return unique_cols


def apply_field_mapping(records: List[Optional[Dict[str, Any]]],
                        fields_mappings: Optional[List[FieldsMapping]]) -> List[Dict[str, Any]]:
    """
    Map source field names to target field names according to FieldsMapping.
    remove None record.
    Only mappings with both sourceField and targetField are effective.
    """
    if not fields_mappings:
        # if no mapping config, return as-is (pass-through)
        return records
        
    # build source -> target map
    source_to_target: Dict[str, str] = {}
    for m in fields_mappings:
        src = m.sourceField
        tgt = m.targetField
        if src and tgt:
            source_to_target[src] = tgt
    
    mapped_list: List[Optional[Dict[str, Any]]] = []
    for row in records:
        if row is None:
            continue
        
        mapped_row = {}
        for src_name, val in row.items():
            if src_name in source_to_target:
                mapped_row[source_to_target[src_name]] = val
                
        mapped_list.append(mapped_row)
    
    return mapped_list


def add_topic_system_columns(rows: List[Dict[str, Any]],
                             snowflake_generator: SnowflakeGenerator,
                             tenant_id: str) -> List[Dict[str, Any]]:
    for row in rows:
        row["id_"] = snowflake_generator.next_id()
        row["tenant_id_"] = tenant_id
        row["insert_time_"] = datetime.now().replace(tzinfo=None, microsecond=0)
        row["update_time_"] = datetime.now().replace(tzinfo=None, microsecond=0)
    return rows
