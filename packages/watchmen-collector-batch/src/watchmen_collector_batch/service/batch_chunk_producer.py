import logging
from typing import Tuple, Dict, Any, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from watchmen_auth import fake_tenant_admin
from watchmen_collector_batch.model import BatchDataShard
from watchmen_collector_batch.service.batch_kafka_sender import BatchKafkaSender
from watchmen_collector_batch.service.batch_storage_service import get_batch_storage_by_data_source_id, \
    get_schema_by_data_source_id
from watchmen_collector_batch.storage import get_batch_data_shard_service, get_collector_batch_table_config_service
from watchmen_collector_kernel.service import try_lock_nowait, unlock
from watchmen_collector_kernel.service.lock_helper import get_resource_lock
from watchmen_collector_kernel.storage import get_competitive_lock_service
from watchmen_collector_surface.settings import ask_table_extract_wait
from watchmen_data_kernel.meta import TopicService
from watchmen_meta.common import ask_super_admin, ask_snowflake_generator, ask_meta_storage
from .batch_kafka_config import get_collector_batch_kafka_config_service
from .filter import parse_filter_defs


logger = logging.getLogger('apscheduler')
logger.setLevel(logging.ERROR)


COLLECTOR_BATCH_KAFKA_CONFIG_NAME = "batch_collector_kafka"
COLLECTOR_BATCH_KAFKA_CONFIG_TOPIC_NAME = "batch_collector_topic"


class BatchChunkProducer:
    
    def __init__(self):
        self.meta_storage = ask_meta_storage()
        self.snowflake_generator = ask_snowflake_generator()
        self.principal_service = ask_super_admin()
        self.collector_batch_table_config_service = get_collector_batch_table_config_service(self.meta_storage,
                                                                                             self.snowflake_generator,
                                                                                             self.principal_service)
        self.competitive_lock_service = get_competitive_lock_service(self.meta_storage)
        self.data_shard_service = get_batch_data_shard_service(self.meta_storage,
                                                               self.snowflake_generator,
                                                               self.principal_service)
        self.kafka_config_service = get_collector_batch_kafka_config_service(self.principal_service)
        kafka_config = self.kafka_config_service.find_config_by_name(COLLECTOR_BATCH_KAFKA_CONFIG_NAME)
        
        self.kafka_sender = BatchKafkaSender(kafka_config, COLLECTOR_BATCH_KAFKA_CONFIG_TOPIC_NAME)
        self.kafka_sender.start()
        
        
    def create_thread(self, scheduler: BackgroundScheduler=None) -> None:
        wait_sec = ask_table_extract_wait()
        trigger = IntervalTrigger(seconds=wait_sec)
        scheduler.add_job(
            BatchChunkProducer.event_loop_run,
            trigger=trigger,
            args=(self,),
            max_instances=1,
            coalesce=True,
            misfire_grace_time=1)
    
    def event_loop_run(self):
        try:
            self.produce_chunk()
        except Exception as e:
            logger.error(e, exc_info=True, stack_info=True)
    
    @staticmethod
    def batch_shard_lock_shard_id(shard: BatchDataShard) -> str:
        return f'batch_shard_{shard.shardId}'
    
    @staticmethod
    def is_finished(shard: BatchDataShard) -> bool:
        return shard.status == 2
    
    
    def process_pipeline_shard(self, shard: BatchDataShard) -> Optional[Tuple]:
        shard_id = shard.shardId
        table_name = shard.tableName
        shard_end = shard.endId
        
        progress: Dict[str, Any] = shard.chunkProgress or {
            "completed": [],
            "next_cursor": shard.startId
        }
        
        next_cursor: Tuple = tuple(progress["next_cursor"]) if progress["next_cursor"] is not None else None
        chunk_index = len(progress["completed"])
        
        topic = TopicService(fake_tenant_admin(shard.tenantId)).find_by_id(str(shard.configId))
        batch_storage = get_batch_storage_by_data_source_id(topic.dataSourceId, fake_tenant_admin(shard.tenantId))
        schema = get_schema_by_data_source_id(topic.dataSourceId, fake_tenant_admin(shard.tenantId))
        
        filter_expr, filter_params = parse_filter_defs(shard.filterDefines or [])
        
        try:
            while True:
                key_batch, _next_cursor = batch_storage.fetch_keys_in_shard(
                    start_cursor=next_cursor,
                    end_cursor=shard_end,
                    table_name=shard.tableName,
                    pk_columns=["id_"],
                    chunk_size=5,
                    schema=schema,
                    filter_expr=filter_expr,
                    filter_params=filter_params
                )
                if not key_batch:
                    logger.info("shard %d: all keys consumed, done", shard_id)
                    shard.status = 2
                    self.data_shard_service.update_shard(shard)
                    return next_cursor
                
                ack_ok = self.kafka_sender.send_chunk_sync(
                    shard_id=shard_id,
                    config_id=shard.configId,
                    table_name=table_name,
                    chunk_index=chunk_index,
                    keys=key_batch,
                    shard_type=shard.type,
                    tenant_id=shard.tenantId,
                    pipeline_id=shard.result["pipeline_id"]
                )
                if not ack_ok:
                    logger.error("shard %d chunk %d: kafka ack not received, stop", shard_id, chunk_index)
                    return None
                
                last_cursor = key_batch[-1]
                progress["completed"].append({
                    "idx": chunk_index,
                    "last_cursor": list(last_cursor)
                })
                progress["next_cursor"] = list(last_cursor)
                shard.chunkProgress = progress
                self.data_shard_service.update_shard(shard)
                logger.info(
                    "shard %d chunk %d ack confirmed, progress saved, last_cursor=%s",
                    shard_id, chunk_index, last_cursor
                )
                
                next_cursor = last_cursor
                chunk_index += 1
        except Exception as e:
            logger.exception("shard %d processing failed", shard_id)
            return None
    
    
    def process_loading_shard(self, shard: BatchDataShard) -> Optional[Tuple]:
        shard_id = shard.shardId
        table_name = shard.tableName
        shard_end = shard.endId
        
        progress: Dict[str, Any] = shard.chunkProgress or {
            "completed": [],
            "next_cursor": shard.startId
        }
        
        next_cursor: Tuple = tuple(progress["next_cursor"]) if progress["next_cursor"] is not None else None
        chunk_index = len(progress["completed"])
        
        batch_table_config = self.collector_batch_table_config_service.find_config_by_id(shard.configId)
        batch_storage = get_batch_storage_by_data_source_id(batch_table_config.sourceDataSourceId, fake_tenant_admin(shard.tenantId))
        schema = get_schema_by_data_source_id(batch_table_config.sourceDataSourceId, fake_tenant_admin(shard.tenantId))
        
        filter_expr, filter_params = parse_filter_defs(shard.filterDefines or [])
        
        try:
            while True:
                key_batch, _next_cursor = batch_storage.fetch_keys_in_shard(
                    start_cursor=next_cursor,
                    end_cursor=shard_end,
                    table_name=shard.tableName,
                    pk_columns=batch_table_config.primaryKey,
                    chunk_size=5,
                    schema=schema,
                    filter_expr=filter_expr,
                    filter_params=filter_params
                )
                if not key_batch:
                    logger.info("shard %d: all keys consumed, done", shard_id)
                    shard.status = 2
                    self.data_shard_service.update_shard(shard)
                    return next_cursor
                
                ack_ok = self.kafka_sender.send_chunk_sync(
                    shard_id=shard_id,
                    config_id=shard.configId,
                    table_name=table_name,
                    chunk_index=chunk_index,
                    keys=key_batch,
                    shard_type=shard.type,
                    tenant_id=shard.tenantId
                )
                if not ack_ok:
                    logger.error("shard %d chunk %d: kafka ack not received, stop", shard_id, chunk_index)
                    return None
                
                last_cursor = key_batch[-1]
                progress["completed"].append({
                    "idx": chunk_index,
                    "last_cursor": list(last_cursor)
                })
                progress["next_cursor"] = list(last_cursor)
                shard.chunkProgress = progress
                self.data_shard_service.update_shard(shard)
                logger.info(
                    "shard %d chunk %d ack confirmed, progress saved, last_cursor=%s",
                    shard_id, chunk_index, last_cursor
                )
                
                next_cursor = last_cursor
                chunk_index += 1
        except Exception as e:
            logger.exception("shard %d processing failed", shard_id)
            return None
    
    def process_shard(self, shard: BatchDataShard) -> Optional[Tuple]:
        if shard.type == 1:
            self.process_loading_shard(shard)
        if shard.type == 2:
            self.process_pipeline_shard(shard)
            
    def produce_chunk(self):
        unfinished_shards = self.data_shard_service.find_unfinished()
        for unfinished_shard in unfinished_shards:
            lock = get_resource_lock(self.snowflake_generator.next_id(),
                                     self.batch_shard_lock_shard_id(unfinished_shard),
                                     unfinished_shard.tenantId)
            try:
                if try_lock_nowait(self.competitive_lock_service, lock):
                    shard = self.data_shard_service.find_shard_by_id(unfinished_shard.shardId)
                    if self.is_finished(shard):
                        continue
                    else:
                        self.process_shard(shard)
            finally:
                unlock(self.competitive_lock_service, lock)
