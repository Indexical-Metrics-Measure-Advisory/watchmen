
CREATE TABLE collector_batch_table_config
(
    config_id            NUMBER(20)       NOT NULL,
    name                 VARCHAR2(100) NOT NULL,
    source_table_name    VARCHAR2(100) NOT NULL,
    source_datasource_id VARCHAR2(50)  NOT NULL,
    target_table_name    VARCHAR2(100) NOT NULL,
    target_datasource_id VARCHAR2(50)  NOT NULL,
    fields_mapping       CLOB,
    primary_key          CLOB,
    action_type          VARCHAR2(50)  NOT NULL,
    pipeline_id          VARCHAR2(50)  NOT NULL,
    loop_entity_name     VARCHAR2(100),
    tenant_id            VARCHAR2(50)  NOT NULL,
    created_at           DATE    NOT NULL,
    created_by           VARCHAR2(50)  NOT NULL,
    last_modified_at     DATE    NOT NULL,
    last_modified_by     VARCHAR2(50)  NOT NULL,
    version              NUMBER(8),
    CONSTRAINT pk_collector_batch_table_config PRIMARY KEY (config_id)
);
CREATE INDEX i_collector_batch_table_config_1 ON collector_batch_table_config (source_table_name);
CREATE INDEX i_collector_batch_table_config_5 ON collector_batch_table_config (tenant_id);
CREATE INDEX i_collector_batch_table_config_6 ON collector_batch_table_config (created_at);
CREATE INDEX i_collector_batch_table_config_7 ON collector_batch_table_config (created_by);
CREATE INDEX i_collector_batch_table_config_8 ON collector_batch_table_config (last_modified_at);
CREATE INDEX i_collector_batch_table_config_9 ON collector_batch_table_config (last_modified_by);
