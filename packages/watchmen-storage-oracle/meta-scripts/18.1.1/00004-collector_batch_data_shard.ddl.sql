
CREATE TABLE collector_batch_data_shard
(
    shard_id             NUMBER(20)        NOT NULL,
    config_id            NUMBER(20),
    name                 VARCHAR2(128),
    table_name           VARCHAR2(128) NOT NULL,
    start_id             CLOB,
    end_id               CLOB,
    total_rows           NUMBER(10),
    chunk_progress       CLOB,
    type                 NUMBER(1)      NOT NULL,
    status               NUMBER(1)      NOT NULL,
    result               CLOB,
    filter_defines       CLOB,
    tenant_id            VARCHAR2(50)  NOT NULL,
    created_at           DATE    NOT NULL,
    created_by           VARCHAR2(50)  NOT NULL,
    last_modified_at     DATE    NOT NULL,
    last_modified_by     VARCHAR2(50)  NOT NULL,
    CONSTRAINT pk_collector_batch_data_shard PRIMARY KEY (shard_id)
);

CREATE INDEX i_collector_batch_data_shard_5 ON collector_batch_data_shard (tenant_id);
CREATE INDEX i_collector_batch_data_shard_6 ON collector_batch_data_shard (created_at);
CREATE INDEX i_collector_batch_data_shard_7 ON collector_batch_data_shard (created_by);
CREATE INDEX i_collector_batch_data_shard_8 ON collector_batch_data_shard (last_modified_at);
CREATE INDEX i_collector_batch_data_shard_9 ON collector_batch_data_shard (last_modified_by);
