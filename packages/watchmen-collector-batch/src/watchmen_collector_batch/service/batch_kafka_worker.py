import logging
import signal
import time
import traceback
from datetime import datetime
from typing import Optional, List

from confluent_kafka import Consumer, TopicPartition, KafkaError, Producer

from watchmen_model.system import KafkaCollectorConfig
from watchmen_utilities import serialize_to_json

logger = logging.getLogger("kafka-worker")


class BatchKafkaWorker:
    
    def __init__(self, cfg: KafkaCollectorConfig, dlq_topic: str = "datamo.fullload.dlq"):
        self.cfg = cfg
        self.dlq_topic = dlq_topic
        self.consumer: Optional[Consumer] = None
        self.dlq_producer: Optional[Producer] = None
        self.shutdown_flag = False
        
        if not self.cfg.bootstrapServers:
            raise ValueError("bootstrapServers must not be empty")
    
    def on_assign(self, consumer: Consumer, partitions: List[TopicPartition]) -> None:
        topics = {p.topic for p in partitions}
        logger.info("partitions assigned", extra={"count": len(partitions), "topics": sorted(topics)})
    
    def on_revoke(self, consumer: Consumer, partitions: List[TopicPartition]) -> None:
        logger.warning("partitions revoked, try commit", extra={"count": len(partitions)})
        try:
            consumer.commit(asynchronous=False)
        except Exception:
            logger.exception("commit failed during revoke")
    
    def build_consumer_config(self) -> dict:
        conf = {
            "bootstrap.servers": self.cfg.bootstrapServers,
            "group.id": self.cfg.groupId,
            "enable.auto.commit": self.cfg.enableAutoCommit,
            "auto.offset.reset": self.cfg.autoOffsetReset,
            "session.timeout.ms": self.cfg.sessionTimeoutMs,
            "max.poll.interval.ms": self.cfg.maxPollIntervalMs,
        }
        
        if self.cfg.securityProtocol and self.cfg.saslMechanism:
            conf["security.protocol"] = self.cfg.securityProtocol
            conf["sasl.mechanism"] = self.cfg.saslMechanism
            if self.cfg.saslUsername is not None and self.cfg.saslPassword is not None:
                conf["sasl.username"] = self.cfg.saslUsername
                conf["sasl.password"] = self.cfg.saslPassword
        
        return conf
    
    def build_dlq_producer_config(self) -> dict:
        conf = {
            "bootstrap.servers": self.cfg.bootstrapServers,
            "acks": "all",
            "enable.idempotence": True,
            "retries": 10,
            "delivery.timeout.ms": 120000,
            "linger.ms": 10,
        }
        if self.cfg.securityProtocol and self.cfg.saslMechanism:
            conf["security.protocol"] = self.cfg.securityProtocol
            conf["sasl.mechanism"] = self.cfg.saslMechanism
            if self.cfg.saslUsername is not None and self.cfg.saslPassword is not None:
                conf["sasl.username"] = self.cfg.saslUsername
                conf["sasl.password"] = self.cfg.saslPassword
        return conf
    
    def dlq_delivery_report(self, err, msg):
        meta = {
            "topic": msg.topic(),
            "partition": msg.partition(),
            "offset": msg.offset(),
        }
        if err:
            logger.error("dlq delivery failed", extra={**meta, "error": err.str()})
        else:
            logger.info("dlq delivery succeeded", extra={**meta})
    
    def write_to_dlq(self, msg, err: Exception, retry_count: int = 0):
        if self.dlq_producer is None:
            logger.error("dlq producer not ready")
            return
        
        payload = {
            "origin_topic": msg.topic(),
            "origin_partition": msg.partition(),
            "origin_offset": msg.offset(),
            "origin_key": msg.key().decode("utf-8", errors="replace") if msg.key() else None,
            "origin_value": msg.value().decode("utf-8", errors="replace") if msg.value() else None,
            "consumer_group": self.cfg.groupId,
            "retry_count": retry_count,
            "error_class": type(err).__name__,
            "error_message": str(err),
            "stack_trace": traceback.format_exc(limit=20),
            "occurred_at": datetime.utcnow().isoformat() + "Z",
        }
        value_bytes = serialize_to_json(payload).encode("utf-8")
        key_bytes = f"{msg.topic()}-{msg.offset()}".encode("utf-8")
        
        for attempt in range(1, 4):
            try:
                self.dlq_producer.produce(
                    topic=self.dlq_topic,
                    key=key_bytes,
                    value=value_bytes,
                    on_delivery=self.dlq_delivery_report,
                )
                self.dlq_producer.poll(0)
                logger.info("dlq sent", extra={"origin_topic": msg.topic(), "offset": msg.offset()})
                return
            except Exception as e:
                logger.warning(f"dlq produce attempt {attempt} failed: {e}")
                time.sleep(0.5 * attempt)
        logger.error("all dlq retries exhausted")
        
    def process(self, msg):
        pass

    def setup_signal(self):
        def handler(signum, frame):
            logger.info("shutdown signal received")
            self.shutdown_flag = True
        
        signal.signal(signal.SIGINT, handler)
        signal.signal(signal.SIGTERM, handler)


    def start(self):
        # self.setup_signal()
        self.consumer = Consumer(self.build_consumer_config())
        self.dlq_producer = Producer(self.build_dlq_producer_config())
        
        pattern = self.cfg.topicPattern
        if pattern:
            self.consumer.subscribe(
                ["batch_collector_topic"],
                on_assign=self.on_assign,
                on_revoke=self.on_revoke
            )
        else:
            raise ValueError("topicPattern is required")
        
        try:
            while not self.shutdown_flag:
                msg = self.consumer.poll(1.0)
                if msg is None:
                    continue
                if msg.error():
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        continue
                    logger.error("kafka error", extra={"err": msg.error().str()})
                    continue
                
                try:
                    self.process(msg)
                    self.consumer.commit(msg)
                except Exception as e:
                    logger.exception("process chunk failed")
                    self.write_to_dlq(msg, e)
                    self.consumer.commit(msg)
        finally:
            self.consumer.close()
            self.dlq_producer.flush(30)
            self.dlq_producer.close()
