
CREATE TABLE collector_batch_semantic_pipelines
(
    pipeline_id          VARCHAR2(50)  NOT NULL,
    topic_id             VARCHAR2(50)  NOT NULL,
    name                 VARCHAR2(128) NOT NULL,
    actions              CLOB,
    sources              CLOB,
    tenant_id            VARCHAR2(50)  NOT NULL,
    created_at           DATE    NOT NULL,
    created_by           VARCHAR2(50)  NOT NULL,
    last_modified_at     DATE    NOT NULL,
    last_modified_by     VARCHAR2(50)  NOT NULL,
    version              NUMBER(8),
    CONSTRAINT pk_collector_batch_semantic_pipelines PRIMARY KEY (pipeline_id)
);
CREATE INDEX i_collector_batch_semantic_pipelines_1 ON collector_batch_semantic_pipelines (name);
CREATE INDEX i_collector_batch_semantic_pipelines_5 ON collector_batch_semantic_pipelines (tenant_id);
CREATE INDEX i_collector_batch_semantic_pipelines_6 ON collector_batch_semantic_pipelines (created_at);
CREATE INDEX i_collector_batch_semantic_pipelines_7 ON collector_batch_semantic_pipelines (created_by);
CREATE INDEX i_collector_batch_semantic_pipelines_8 ON collector_batch_semantic_pipelines (last_modified_at);
CREATE INDEX i_collector_batch_semantic_pipelines_9 ON collector_batch_semantic_pipelines (last_modified_by);
