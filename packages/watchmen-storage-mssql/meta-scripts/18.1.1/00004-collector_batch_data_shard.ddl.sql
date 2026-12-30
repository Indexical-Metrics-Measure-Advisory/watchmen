CREATE TABLE collector_batch_data_shard (
    shard_id             BIGINT         NOT NULL,
    config_id            BIGINT         NULL,
    name                 NVARCHAR(128)  NULL,
    table_name           NVARCHAR(128)  NOT NULL,
    start_id             NVARCHAR(MAX)  NULL,
    end_id               NVARCHAR(MAX)  NULL,
    total_rows           INT            NULL,
    chunk_progress       NVARCHAR(MAX)  NULL,
    type                 SMALLINT       NOT NULL,
    status               SMALLINT       NOT NULL,
    result               NVARCHAR(MAX)  NULL,
    filter_defines       NVARCHAR(MAX)  NULL,
    tenant_id            NVARCHAR(50)   NOT NULL,
    created_at           DATETIME       NOT NULL,
    created_by           NVARCHAR(50)   NOT NULL,
    last_modified_at     DATETIME       NOT NULL,
    last_modified_by     NVARCHAR(50)   NOT NULL,
    CONSTRAINT pk_collector_batch_data_shard PRIMARY KEY (shard_id)
);

CREATE INDEX i_collector_batch_data_shard_5 ON collector_batch_data_shard (tenant_id);
CREATE INDEX i_collector_batch_data_shard_6 ON collector_batch_data_shard (created_at);
CREATE INDEX i_collector_batch_data_shard_7 ON collector_batch_data_shard (created_by);
CREATE INDEX i_collector_batch_data_shard_8 ON collector_batch_data_shard (last_modified_at);
CREATE INDEX i_collector_batch_data_shard_9 ON collector_batch_data_shard (last_modified_by);
