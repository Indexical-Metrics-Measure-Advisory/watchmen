import logging
from typing import Optional, List, Tuple

from watchmen_model.system import KafkaCollectorConfig
from watchmen_utilities import serialize_to_json

from confluent_kafka import Consumer, TopicPartition, KafkaError, Producer, Message, KafkaException

logger = logging.getLogger(__name__)


class BatchKafkaSender:
    
    def __init__(self, config: KafkaCollectorConfig, target_topic: str):
        """
        :param config: KafkaCollectorConfig（need bootstrapServers）
        :param target_topic: send key chunk to target topic
        """
        self.config = config
        self.target_topic = target_topic
        self.producer: Optional[Producer] = None
        self._closed: bool = False

        if not self.config.bootstrapServers:
            raise ValueError("KafkaCollectorConfig.bootstrapServers must not be empty")
    
    def _delivery_report(self, err: Optional[KafkaError], msg: Message):
        if err:
            logger.error(
                "kafka delivery failed",
                extra={
                    "topic": msg.topic() if msg is not None else None,
                    "partition": msg.partition() if msg is not None else None,
                    "offset": msg.offset() if msg is not None else None,
                    "error": err.str()
                }
            )
        else:
            logger.debug(
                "kafka delivery confirmed",
                extra={
                    "topic": msg.topic(),
                    "partition": msg.partition(),
                    "offset": msg.offset()
                }
            )

    def start(self, metadata_timeout: int = 5):
        producer_conf = {
            "bootstrap.servers": self.config.bootstrapServers,
            "acks": "all",
            "enable.idempotence": True,
            "retries": 3,
            "delivery.timeout.ms": 30000,
            "linger.ms": 0,
            "socket.timeout.ms": 10000
        }
        
        # Append SASL config only when present
        if self.config.securityProtocol and self.config.saslMechanism:
            producer_conf["security.protocol"] = self.config.securityProtocol
            producer_conf["sasl.mechanism"] = self.config.saslMechanism
            if self.config.saslUsername is not None and self.config.saslPassword is not None:
                producer_conf["sasl.username"] = self.config.saslUsername
                producer_conf["sasl.password"] = self.config.saslPassword
                
        self.producer = Producer(producer_conf)
        self._closed = False
        
        try:
            meta = self.producer.list_topics(self.target_topic, timeout=metadata_timeout)
            topic_meta = meta.topics.get(self.target_topic)
            if topic_meta is None or topic_meta.error is not None:
                raise KafkaException(topic_meta.error)
        except KafkaException as e:
            logger.exception("kafka topic metadata check failed, topic=%s", self.target_topic)
            raise

    def send_chunk_sync(self, shard_id: int, config_id: int, table_name: str,
                        chunk_index: int, keys: List[Tuple], shard_type: int,
                        tenant_id: str, flush_timeout: int = 30, pipeline_id: str=None) -> bool:
        """
        Block until ack or timeout/failure.
        return True: confirmed write; False: failed or timeout.
        """
        if self._closed:
            logger.error("sender already closed, skip send")
            return False
        if self.producer is None:
            logger.error("Kafka producer not started")
            return False

        payload = {
            "shard_id": shard_id,
            "config_id": config_id,
            "table_name": table_name,
            "chunk_index": chunk_index,
            "keys": keys,
            "shard_type": shard_type,
            "tenant_id": tenant_id,
            "pipeline_id": pipeline_id
        }
        try:
            value_bytes = serialize_to_json(payload).encode("utf-8")
            self.producer.produce(
                topic=self.target_topic,
                value=value_bytes,
                on_delivery=self._delivery_report
            )
            # stop to wait result
            pending = self.producer.flush(timeout=flush_timeout)
            if pending > 0:
                logger.error(
                    "kafka flush timeout, message not confirmed, shard=%d index=%d",
                    shard_id, chunk_index
                )
                return False
            return True
        except KafkaException as e:
            logger.exception("send chunk kafka exception, shard=%d index=%d", shard_id, chunk_index, exc_info=e)
            return False
        except Exception as e:
            logger.exception("send chunk unexpected error, shard=%d index=%d", shard_id, chunk_index, exc_info=e)
            return False

    def close(self):
        if self._closed:
            return
        if self.producer:
            self.producer.flush()
            self.producer.close()
            self.producer = None
        self._closed = True
        logger.info("BatchKafkaSender closed")

    