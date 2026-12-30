
CREATE TABLE collector_batch_data_shard
(
    shard_id             BIGINT       NOT NULL,
    config_id            BIGINT,
    name                 VARCHAR(128),
    table_name           VARCHAR(128) NOT NULL,
    start_id             JSON,
    end_id               JSON,
    total_rows           INT,
    chunk_progress       JSON,
    type                 SMALLINT     NOT NULL,
    status               SMALLINT     NOT NULL,
    result               JSON,
    filter_defines       JSON,
    tenant_id            VARCHAR(50)  NOT NULL,
    created_at           TIMESTAMP    NOT NULL,
    created_by           VARCHAR(50)  NOT NULL,
    last_modified_at     TIMESTAMP    NOT NULL,
    last_modified_by     VARCHAR(50)  NOT NULL,
    CONSTRAINT pk_collector_batch_data_shard PRIMARY KEY (shard_id)
);

CREATE INDEX i_collector_batch_data_shard_5 ON collector_batch_data_shard (tenant_id);
CREATE INDEX i_collector_batch_data_shard_6 ON collector_batch_data_shard (created_at);
CREATE INDEX i_collector_batch_data_shard_7 ON collector_batch_data_shard (created_by);
CREATE INDEX i_collector_batch_data_shard_8 ON collector_batch_data_shard (last_modified_at);
CREATE INDEX i_collector_batch_data_shard_9 ON collector_batch_data_shard (last_modified_by);

