CREATE TABLE collector_batch_data_shard (
    shard_id             BIGINT         NOT NULL,
    config_id            BIGINT         NULL,
    name                 VARCHAR(128)   NULL,
    table_name           VARCHAR(128)   NOT NULL,
    start_id             JSON           NULL,
    end_id               JSON           NULL,
    total_rows           INT            NULL,
    chunk_progress       JSON           NULL,
    type                 SMALLINT       NOT NULL,
    status               SMALLINT       NOT NULL,
    result               JSON           NULL,
    filter_defines       JSON           NULL,
    tenant_id            VARCHAR(50)    NOT NULL,
    created_at           DATETIME       NOT NULL,
    created_by           VARCHAR(50)    NOT NULL,
    last_modified_at     DATETIME       NOT NULL,
    last_modified_by     VARCHAR(50)    NOT NULL,
    CONSTRAINT pk_collector_batch_data_shard PRIMARY KEY (shard_id)
);

CREATE INDEX i_collector_batch_data_shard_5 ON collector_batch_data_shard (tenant_id);
CREATE INDEX i_collector_batch_data_shard_6 ON collector_batch_data_shard (created_at);
CREATE INDEX i_collector_batch_data_shard_7 ON collector_batch_data_shard (created_by);
CREATE INDEX i_collector_batch_data_shard_8 ON collector_batch_data_shard (last_modified_at);
CREATE INDEX i_collector_batch_data_shard_9 ON collector_batch_data_shard (last_modified_by);
