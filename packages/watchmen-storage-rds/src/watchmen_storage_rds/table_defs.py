from datetime import datetime  # noqa
from typing import Dict, Optional, Tuple

from sqlalchemy import Integer, String, Table, UniqueConstraint
from watchmen_model.system import AIModel, DataSource
from watchmen_model.admin import is_aggregation_topic, is_raw_topic, Topic
from watchmen_model.common import TopicId
from watchmen_storage import SNOWFLAKE_WORKER_ID_TABLE, UnexpectedStorageException
from .table_defs_helper import create_bool, create_date, create_datetime, create_description, create_int, create_json, \
    create_last_visit_time, create_medium_text, create_optimistic_lock, create_pk, create_str, create_tenant_id, \
    create_tuple_audit_columns, create_tuple_id_column, create_user_id, meta_data, create_number
from .topic_table_generate import build_by_aggregation, build_by_raw, build_by_regular

# snowflake workers
# noinspection DuplicatedCode
table_snowflake_competitive_workers = Table(
    SNOWFLAKE_WORKER_ID_TABLE, meta_data,
    create_str('ip', 100), create_str('process_id', 60),
    create_pk('data_center_id', Integer), create_pk('worker_id', Integer),
    create_datetime('registered_at', False), create_datetime('last_beat_at', False)
)
# system
table_pats = Table(
    'pats', meta_data,
    create_pk('pat_id'),
    create_str('token', 255, False),
    create_user_id(), create_str('username', 50),
    create_tenant_id(), create_str('note', 255),
    create_date('expired'), create_json('permissions'), create_datetime('created_at', False)
)
table_tenants = Table(
    'tenants', meta_data,
    create_pk('tenant_id'),
    create_bool('enable_ai', False),
    create_str('name', 50, False),
    *create_tuple_audit_columns(), create_optimistic_lock()
)
table_data_sources = Table(
    'data_sources', meta_data,
    create_pk('data_source_id'),
    create_str('data_source_code', 50, False), create_str('data_source_type', 20, False),
    create_str('host', 100), create_str('port', 5), create_str('username', 50), create_str('password', 50),
    create_str('name', 50), create_str('url', 255), create_json('params'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_external_writers = Table(
    'external_writers', meta_data,
    create_pk('writer_id'),
    create_str('writer_code', 50, False), create_str('name', 255), create_str('type', 50, False),
    create_str('pat', 255), create_str('url', 255),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_kafka_collector_configs = Table(
    'kafka_collector_configs', meta_data,
    create_pk('config_id'),
    create_str('config_code', 100, False), create_str('name', 255),
    create_int('batch_size', False), create_str('bootstrap_servers', 500),
    create_str('group_id', 100, False), create_bool('enable_auto_commit', False),
    create_str('auto_offset_reset', 20, False), create_str('topic_pattern', 500),
    create_int('session_timeout_ms', False), create_int('max_poll_interval_ms', False),
    create_str('security_protocol', 100), create_str('sasl_mechanism', 100),
    create_str('sasl_username', 100), create_str('sasl_password', 100),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_ai_models = Table(
    'ai_models', meta_data,
    create_pk('model_id'),
    create_str('name', 100), create_bool('enabled'),
    create_str('provider', 50), create_str('api_base', 500), create_str('api_key', 500),
    create_str('api_version', 50), create_str('model_name', 100), create_str('custom_llm_provider', 50),
    create_number('timeout'), create_number('temperature'), create_number('top_p'), create_int('max_tokens'),
    create_bool('safe_mode'), create_bool('drop_params'), create_bool('telemetry'),
    create_str('generation_url', 500), create_str('model_token', 500), create_bool('enable_monitor'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_plugins = Table(
    'plugins', meta_data,
    create_pk('plugin_id'),
    create_str('plugin_code', 50, False), create_str('name', 255),
    create_str('type', 50, False), create_str('apply_to', 50, False),
    create_json('params'), create_json('results'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_key_stores = Table(
    'key_stores', meta_data,
    create_pk('tenant_id'), create_pk('key_type', String(20)),
    create_json("params", False),
    create_datetime('created_at', False), create_tuple_id_column('created_by', nullable=False)
)
# admin
table_users = Table(
    'users', meta_data,
    create_pk('user_id'),
    create_str('name', 50, False), create_str('nickname', 50), create_str('password', 100),
    create_str('email', 100),
    create_bool('is_active'), create_json('group_ids'), create_str('role', 50),
    create_datetime('credential_changed_at'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_revoked_tokens = Table(
    'revoked_tokens', meta_data,
    create_pk('jti'),
    create_tuple_id_column('user_id', False), create_tuple_id_column('tenant_id'),
    create_datetime('expires_at'), create_datetime('revoked_at', False)
)
table_user_groups = Table(
    'user_groups', meta_data,
    create_pk('user_group_id'),
    create_str('name', 50, False), create_description(),
    create_json('user_ids'), create_json('space_ids'), create_json("objective_ids"),
    create_json("convergence_ids"),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_user_group_metrics = Table(
    'user_group_metrics', meta_data,
    create_pk('user_group_metric_id'),
    create_str('user_group_id', 50, True), create_str('metric_id', 50, True),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_spaces = Table(
    'spaces', meta_data,
    create_pk('space_id'),
    create_str('name', 50, False), create_description(),
    create_json('topic_ids'), create_json('group_ids'), create_json('filters'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_enums = Table(
    'enums', meta_data,
    create_pk('enum_id'),
    create_str('name', 50, False), create_description(),
    create_tuple_id_column('parent_enum_id'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_enum_items = Table(
    'enum_items', meta_data,
    create_pk('item_id'),
    create_str('code', 50, False), create_str('label', 255),
    create_str('parent_code', 50), create_str('replace_code', 50),
    create_tuple_id_column('enum_id'),
    create_tenant_id()
)
table_tags = Table(
    'tags', meta_data,
    create_pk('tag_id'),
    create_str('name', 50, False), create_str('type', 20, False),
    create_description(),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_topic_tags = Table(
    'topic_tags', meta_data,
    create_pk('topic_tag_id'),
    create_tuple_id_column('topic_id'),
    create_str('tag_name', 50, False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_topics = Table(
    'topics', meta_data,
    create_pk('topic_id'),
    create_str('name', 25, False), create_description(),
    create_str('type', 20, False), create_str('kind', 20, False),
    create_tuple_id_column('data_source_id'),
    create_json('factors'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_pipelines = Table(
    'pipelines', meta_data,
    create_pk('pipeline_id'),
    create_tuple_id_column('topic_id', False),
    create_str('name', 50, False), create_str('type', 20, False),
    create_bool('prerequisite_enabled'), create_json('prerequisite_on'),
    create_json('stages'), create_bool('enabled', False), create_bool('validated', False),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
# noinspection DuplicatedCode
table_pipeline_graphics = Table(
    'pipeline_graphics', meta_data,
    create_pk('pipeline_graphic_id'),
    create_str('name', 50), create_json('topics'),
    create_tenant_id(), create_user_id(),
    create_datetime('created_at', False), create_datetime('last_modified_at', False)
)
# console
table_connected_spaces = Table(
    'connected_spaces', meta_data,
    create_pk('connect_id'),
    create_tuple_id_column('space_id', False), create_str('name', 50, False), create_bool('is_template', False),
    create_tenant_id(), create_user_id(), create_last_visit_time(), *create_tuple_audit_columns()
)
table_connected_space_graphics = Table(
    'connected_space_graphics', meta_data,
    create_pk('connect_id'),
    create_json('topics'), create_json('subjects'),
    create_tenant_id(), create_user_id()
)
table_subjects = Table(
    'subjects', meta_data,
    create_pk('subject_id'),
    create_str('name', 50, False),
    create_tuple_id_column('connect_id', False),
    create_int('auto_refresh_interval'), create_json('dataset'),
    create_tenant_id(), create_user_id(), create_last_visit_time(), *create_tuple_audit_columns()
)
table_reports = Table(
    'reports', meta_data,
    create_pk('report_id'),
    create_str('name', 50, False),
    create_tuple_id_column('subject_id', False), create_tuple_id_column('connect_id', False),
    create_json('filters'), create_json('funnels'),
    create_json('indicators'), create_json('dimensions'),
    create_description(),
    create_json('rect'), create_json('chart'),
    create_bool('simulating', False), create_json('simulate_data'),
    create_medium_text('simulate_thumbnail'),
    create_tenant_id(), create_user_id(), create_last_visit_time(), *create_tuple_audit_columns()
)
table_dashboards = Table(
    'dashboards', meta_data,
    create_pk('dashboard_id'),
    create_str('name', 50, False),
    create_json('reports'), create_json('paragraphs'),
    create_int('auto_refresh_interval'),
    create_tenant_id(), create_user_id(), create_last_visit_time(), *create_tuple_audit_columns()
)
table_snapshot_schedulers = Table(
    'snapshot_schedulers', meta_data,
    create_pk('scheduler_id'),
    create_tuple_id_column('topic_id', False),
    create_str('target_topic_name', 25, False), create_tuple_id_column('target_topic_id', False),
    create_tuple_id_column('pipeline_id', False), create_str('frequency', 10, False),
    create_json('filter'),
    create_str('weekday', 10), create_str('day', 10),
    create_int('hour'), create_int('minute'),
    create_bool('enabled', False),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_snapshot_job_locks = Table(
    'snapshot_job_locks', meta_data,
    create_pk('lock_id'), create_tuple_id_column('tenant_id', False), create_tuple_id_column('scheduler_id', False),
    create_str('frequency', 10, False), create_date('process_date', False), create_int('row_count', False),
    create_str('status', 10, False),
    create_tuple_id_column('user_id', False), create_datetime('created_at', False)
)
# topic archive
table_topic_archive_policies = Table(
    'topic_archive_policies', meta_data,
    create_pk('policy_id'),
    create_tuple_id_column('topic_id', False),
    create_bool('enabled', False),
    create_int('hot_days', False), create_int('cold_days'),
    create_tuple_id_column('archive_data_source_id', False),
    create_int('batch_size', False),
    create_json('filter'),
    create_bool('destroy_requires_approval', False),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_archive_batches = Table(
    'archive_batches', meta_data,
    create_pk('batch_id'),
    create_tuple_id_column('policy_id', False),
    create_tuple_id_column('topic_id', False),
    create_datetime('time_from'), create_datetime('time_to'),
    create_int('row_count', False),
    create_str('checksum', 64), create_str('storage_uri', 256),
    create_str('status', 20, False), create_str('error_message', 1024),
    create_datetime('archived_at'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
# gui
# noinspection DuplicatedCode
table_favorites = Table(
    'favorites', meta_data,
    create_json('connected_space_ids'), create_json('dashboard_ids'), create_json('derived_objective_ids'),
    create_tenant_id(), create_user_id(primary_key=True), create_last_visit_time()
)
table_last_snapshot = Table(
    'last_snapshots', meta_data,
    create_str('language', 20),
    create_tuple_id_column('last_dashboard_id'), create_tuple_id_column('admin_dashboard_id'),
    create_bool('favorite_pin'),
    create_tenant_id(), create_user_id(primary_key=True), create_last_visit_time()
)
# analysis, index
table_factor_index = Table(
    'factor_index', meta_data,
    create_pk('factor_index_id'),
    create_tuple_id_column('factor_id'), create_str('factor_type', 50), create_str('factor_name', 255),
    create_str('factor_label', 255), create_str('factor_description', 1024),
    create_tuple_id_column('topic_id'), create_str('topic_name', 25),
    create_tenant_id(),
    create_datetime('created_at', False),
    create_datetime('last_modified_at', False)
)
table_pipeline_index = Table(
    'pipeline_index', meta_data,
    create_pk('pipeline_index_id'),
    create_tuple_id_column('pipeline_id'), create_str('pipeline_name', 50, False),
    create_tuple_id_column('stage_id'), create_str('stage_name', 100, False),
    create_tuple_id_column('unit_id'), create_str('unit_name', 100, False),
    create_tuple_id_column('action_id'),
    create_tuple_id_column('mapping_to_topic_id'), create_tuple_id_column('mapping_to_factor_id'),
    create_tuple_id_column('source_from_topic_id'), create_tuple_id_column('source_from_factor_id'),
    create_str('ref_type', 20),
    create_tenant_id(),
    create_datetime('created_at', False),
    create_datetime('last_modified_at', False)
)
# dqc
table_catalogs = Table(
    'catalogs', meta_data,
    create_pk('catalog_id'), create_str('name', 50, False),
    create_json('topic_ids'), create_tuple_id_column('tech_owner_id'), create_tuple_id_column('biz_owner_id'),
    create_json('tags'), create_description(),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_monitor_rules = Table(
    'monitor_rules', meta_data,
    create_pk('rule_id'), create_str('code', 50, False),
    create_str('grade', 20, False), create_str('severity', 20, False),
    create_tuple_id_column('topic_id'), create_tuple_id_column('factor_id'),
    create_json('params'), create_bool('enabled'),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_monitor_job_locks = Table(
    'monitor_job_locks', meta_data,
    create_pk('lock_id'), create_tuple_id_column('tenant_id', False), create_tuple_id_column('topic_id', False),
    create_str('frequency', 10, False), create_date('process_date', False),
    create_str('status', 10, False),
    create_tuple_id_column('user_id', False), create_datetime('created_at', False),
    # one lock row per (tenant, topic, frequency, process date),
    # mutual exclusion of monitor jobs relies on this constraint
    UniqueConstraint('tenant_id', 'topic_id', 'frequency', 'process_date',
                     name='uq_monitor_job_locks_on_scope')
)
table_pii_classification_terms = Table(
    'pii_classification_terms', meta_data,
    create_pk('term_id'), create_str('name', 255, False),
    create_str('description', 1024),
    create_str('category', 64), create_str('sensitivity_level', 16),
    create_str('data_level', 64), create_str('owner_department', 128),
    create_str('match_strategy', 16), create_json('topic_ids'),
    create_medium_text('factor_type_patterns'), create_medium_text('keyword_patterns'),
    create_medium_text('linked_factors'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

# indicator
# noinspection DuplicatedCode
table_buckets = Table(
    'buckets', meta_data,
    create_pk('bucket_id'), create_str('name', 50),
    create_str('type', 20, False), create_str('include', 20),
    create_str('measure', 20), create_tuple_id_column('enum_id'),
    create_json('segments'), create_description(),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_indicators = Table(
    'indicators', meta_data,
    create_pk('indicator_id'), create_str('name', 50),
    create_tuple_id_column('topic_or_subject_id'), create_tuple_id_column('factor_id'),
    create_str('aggregate_arithmetic', 10, False),
    create_str('base_on', 10),
    create_str('category_1', 100), create_str('category_2', 100), create_str('category_3', 100),
    create_json('value_buckets'), create_json('relevants'),
    create_json('filter'),
    create_description(),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_objectives = Table(
    'objectives', meta_data,
    create_pk('objective_id'), create_str('name', 100),
    create_description(),
    create_json('time_frame'), create_json('targets'), create_json('variables'), create_json('factors'),
    create_json('group_ids'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_derived_objectives = Table(
    'derived_objectives', meta_data,
    create_pk('derived_objective_id'),
    create_str('name', 100, False), create_description(),
    create_tuple_id_column('objective_id', False), create_json('definition'), create_json('breakdown_targets'),
    create_tenant_id(), create_user_id(), create_last_visit_time(), *create_tuple_audit_columns()
)
table_convergences = Table(
    'convergences', meta_data,
    create_pk('convergence_id'), create_str('name', 100),
    create_description(),
    create_json('targets'), create_json('variables'),
    create_json('group_ids'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

# noinspection DuplicatedCode
table_achievement_plugin_tasks = Table(
    'achievement_plugin_tasks', meta_data,
    create_pk('achievement_task_id'), create_tuple_id_column('achievement_id'), create_tuple_id_column('plugin_id'),
    create_str('status', 10, False), create_str('url', 512),
    create_tenant_id(), create_user_id(),
    *create_tuple_audit_columns()
)
# system
table_competitive_lock = Table(
    'competitive_lock', meta_data,
    create_pk('lock_id', Integer), create_str('resource_id', 500),
    create_datetime('registered_at', False), create_tenant_id()
)
table_scheduled_task = Table(
    'scheduled_task', meta_data,
    create_pk('task_id', Integer), create_str('resource_id', 500),
    create_str('topic_code', 50), create_json('content'),
    create_json('change_json_ids'),
    create_str('model_name', 20), create_str('object_id', 100),
    create_json('depend_on'), create_json('parent_task_id'),
    create_bool('is_finished', False),
    create_int('status', False), create_json('result'),
    create_str('event_id', 200, False), create_int('event_trigger_id', False),
    create_str('pipeline_id', 50), create_int('type', False),
    create_tenant_id(),
    *create_tuple_audit_columns()
)
table_scheduled_task_history = Table(
    'scheduled_task_history', meta_data,
    create_pk('task_id', Integer), create_str('resource_id', 500),
    create_str('topic_code', 50), create_json('content'),
    create_json('change_json_ids'),
    create_str('model_name', 20), create_str('object_id', 100),
    create_json('depend_on'), create_json('parent_task_id'),
    create_bool('is_finished', False),
    create_int('status', False), create_json('result'),
    create_str('event_id', 200, False), create_int('event_trigger_id', False),
    create_str('pipeline_id', 50), create_int('type', False),
    create_tenant_id(),
    *create_tuple_audit_columns()
)
table_collector_module_config = Table(
    'collector_module_config', meta_data,
    create_pk('module_id'), create_str('module_name', 50),
    create_int('priority', False),
    create_tenant_id(), *create_tuple_audit_columns(),
    create_optimistic_lock()
)
table_collector_model_config = Table(
    'collector_model_config', meta_data,
    create_pk('model_id'), create_str('model_name', 50),
    create_str('module_id', 50),
    create_json('depend_on'), create_str('raw_topic_code', 50),
    create_bool('is_paralleled'), create_int('priority', False),
    create_tenant_id(), *create_tuple_audit_columns(),
    create_optimistic_lock()
)
table_collector_table_config = Table(
    'collector_table_config', meta_data,
    create_pk('config_id'), create_str('name', 50),
    create_str('table_name', 50), create_json('primary_key'), create_str('object_key', 50),
    create_str('sequence_key', 50),
    create_str('model_name', 50), create_str('parent_name', 50), create_json('join_keys'),
    create_json('conditions'), create_str('label', 50),
    create_json('depend_on'), create_bool('triggered'),
    create_str('audit_column', 50), create_str('data_source_id', 50),
    create_json('ignored_columns'),
    create_json('json_columns'), create_bool('is_list'),
    create_tenant_id(), *create_tuple_audit_columns(),
    create_optimistic_lock()
)
table_trigger_event = Table(
    'trigger_event', meta_data,
    create_pk('event_trigger_id', Integer),
    create_datetime('start_time'), create_datetime('end_time'),
    create_bool('is_finished', False), create_int('status', False),
    create_int('type', False),
    create_str('table_name', 50), create_json('records'), create_str('pipeline_id', 50),
    create_json('params'), create_json('result'),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_batch_trigger_event = Table(
    'batch_trigger_event', meta_data,
    create_pk('event_trigger_id', Integer),
    create_datetime('start_time'), create_datetime('end_time'),
    create_bool('is_finished', False), create_int('status', False),
    create_int('type', False),
    create_str('table_name', 50), create_json('records'), create_str('pipeline_id', 50),
    create_json('params'), create_json('result'),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_trigger_online = Table(
    'trigger_online', meta_data,
    create_pk('online_trigger_id', Integer),
    create_int('status', False),
    create_str('code', 50), create_json('record'), create_str('trace_id', 50),
    create_json('result'),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_trigger_module = Table(
    'trigger_module', meta_data,
    create_pk('module_trigger_id', Integer),
    create_str('module_name', 50), create_int('priority', False),
    create_bool('is_finished', False),
    create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_trigger_model = Table(
    'trigger_model', meta_data,
    create_pk('model_trigger_id', Integer),
    create_str('model_name', 50), create_int('priority', False),
    create_bool('is_finished', False),
    create_int('module_trigger_id', False),
    create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_trigger_table = Table(
    'trigger_table', meta_data,
    create_pk('table_trigger_id', Integer), create_str('table_name', 50),
    create_str('model_name', 50), create_int('data_count'),
    create_bool('is_extracted', False),
    create_json('result'),
    create_int('model_trigger_id', False),
    create_int('module_trigger_id', False),
    create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_batch_trigger_table = Table(
    'batch_trigger_table', meta_data,
    create_pk('table_trigger_id', Integer), create_str('table_name', 50),
    create_str('model_name', 50), create_int('data_count'),
    create_bool('is_extracted', False),
    create_json('result'),
    create_int('model_trigger_id', True),
    create_int('module_trigger_id', True),
    create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_change_data_record = Table(
    'change_data_record', meta_data,
    create_pk('change_record_id', Integer), create_str('model_name', 50), create_str('table_name', 50),
    create_json('data_id'), create_str('root_table_name', 50), create_json('root_data_id'),
    create_bool('is_merged', False), create_int('status', False), create_json('result'),
    create_int('table_trigger_id', False), create_int('model_trigger_id', False),
    create_int('module_trigger_id', False), create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_change_data_record_history = Table(
    'change_data_record_history', meta_data,
    create_pk('change_record_id', Integer), create_str('model_name', 50), create_str('table_name', 50),
    create_json('data_id'), create_str('root_table_name', 50), create_json('root_data_id'),
    create_bool('is_merged', False), create_int('status', False), create_json('result'),
    create_int('table_trigger_id', False), create_int('model_trigger_id', False),
    create_int('module_trigger_id', False), create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_change_data_json = Table(
    'change_data_json', meta_data,
    create_pk('change_json_id', Integer), create_str('resource_id', 100),
    create_str('model_name', 50), create_str('object_id', 50), create_int('sequence', True),
    create_str('table_name', 50), create_json('data_id'),
    create_json('content'), create_json('depend_on'), create_bool('is_posted', False), create_int('task_id', True),
    create_int('status', False), create_json('result'),
    create_int('table_trigger_id', False), create_int('model_trigger_id', False),
    create_int('module_trigger_id', False), create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_change_data_json_history = Table(
    'change_data_json_history', meta_data,
    create_pk('change_json_id', Integer), create_str('resource_id', 100),
    create_str('model_name', 50), create_str('object_id', 50), create_int('sequence', True),
    create_str('table_name', 50), create_json('data_id'),
    create_json('content'), create_json('depend_on'), create_bool('is_posted', False), create_int('task_id', True),
    create_int('status', False), create_json('result'),
    create_int('table_trigger_id', False), create_int('model_trigger_id', False),
    create_int('module_trigger_id', False), create_int('event_trigger_id', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_collector_batch_semantic_pipelines = Table(
    'collector_batch_semantic_pipelines', meta_data,
    create_pk('pipeline_id'),
    create_tuple_id_column('topic_id', False),
    create_str('name', 50, False),
    create_json('actions'),
    create_json('sources'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_collector_batch_table_config = Table(
    'collector_batch_table_config', meta_data,
    create_pk('config_id'),
    create_str('source_table_name', 100),create_str('source_datasource_id', 100),
    create_str('target_table_name', 100),create_str('target_datasource_id', 100),
    create_json('fields_mapping'),
    create_json('primary_key'),
    create_str('action_type', 100),
    create_tuple_id_column('pipeline_id', False), create_str('loop_entity_name', 100),
    create_str('name', 100, False),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_collector_batch_config_log = Table(
    'collector_batch_config_log', meta_data,
    create_pk('log_id'),
    create_tuple_id_column('tran_id', False),
    create_int('status'),
    create_json('action'),
    create_json('error'),
    create_tuple_id_column('pipeline_id', False), create_tuple_id_column('action_id', True),
    create_str('name', 100, False),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_collector_batch_data_shard = Table(
    'collector_batch_data_shard', meta_data,
    create_pk('shard_id'),
    create_int('config_id'),
    create_str('name', 100, False),
    create_str('table_name', 100, False),
    create_int('status'),
    create_json('result'), create_json('filter_defines'),
    create_int('type'),
    create_tuple_id_column('start_id', False), create_tuple_id_column('end_id', False),
    create_int('total_rows'),
    create_json('chunk_progress'),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_collector_batch_worker_log = Table(
    'collector_batch_worker_log', meta_data,
    create_pk('log_id'),
    create_int('table_trigger_id', False),
    create_str('name', 100, False),
    create_str('table_name', 100, False),
    create_int('status'),
    create_json('result'),
    create_int('type'),
    create_tuple_id_column('start_id', False), create_tuple_id_column('end_id', False),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_operations = Table(
    'operations', meta_data,
    create_pk('record_id'), create_str('operation_type', 20),
    create_str('tuple_type', 20), create_str('tuple_key', 20),
    create_str('tuple_id', 50), create_json('content'), create_str('version_num', 50),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_package_versions = Table(
    'package_versions', meta_data,
    create_pk('version_id'), create_str('previous_version', 20),
    create_str('current_version', 20),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_audit_log = Table(
    'audit_log', meta_data,
    create_pk('audit_id'),
    create_tuple_id_column('tenant_id'), create_tuple_id_column('user_id'),
    create_str('user_name', 100),
    create_str('operation_type', 20, False),
    create_str('resource', 50),
    create_str('detail', 512),
    create_str('method', 16), create_str('path', 512),
    create_str('query_string', 1024),
    create_bool('success'), create_int('duration_ms'),
    create_str('client_ip', 64), create_str('user_agent', 512),
    create_datetime('occurred_at', False)
)

table_publish_notification_setting = Table(
    'publish_notification_setting', meta_data,
    create_pk('setting_id'),
    create_bool('enabled', False),
    create_json('resources'),
    create_str('type', 50),
    create_str('url', 1024),
    create_str('secret', 512),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_subscription_event = Table(
    'subscription_events', meta_data,
    create_pk('subscription_event_id'),
    create_tuple_id_column('notification_id'),
    create_tuple_id_column('event_id'),
    create_tuple_id_column("source_id"),
    create_str('weekday', 10), create_str('day', 10),
    create_int('hour'), create_int('minute'),
    create_bool('enabled', False),
    create_int('status'),
    create_str('frequency', 10, False),
    create_user_id(),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_notification_definition = Table(
    'notification_definitions', meta_data,
    create_pk('notification_id'),
    create_str('type', 50),
    create_json('params'),
    create_user_id(),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)
table_subscription_event_locks = Table(
    'subscription_event_locks', meta_data,
    create_pk('subscription_event_lock_id'), create_tuple_id_column('tenant_id', False),
    create_tuple_id_column('subscription_event_id', False),
    create_datetime('process_date', False),
    create_str('status', 10, False),
    create_tuple_id_column('user_id', False),
    create_datetime('created_at', False)
)

table_business_challenges = Table(
    'business_challenges', meta_data,
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(), create_user_id(),
    create_str('title', 10, False), create_pk('id'),
    create_str('description', 10, False),
)

table_hypotheses = Table(
    'hypotheses', meta_data,
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(), create_user_id(),
    create_str('title', 10, False), create_pk('id'),
    create_str('description', 250, False),
    create_str("analysis_method", length=100, nullable=False),
    create_str('status', 10, False),
    create_number('confidence', False),
    create_str('business_challenge_id', 10),
    create_json('metrics'),
    create_json('related_hypotheses_ids'),
    create_json("metrics_details"),
    create_json('context')
)

table_metrics = Table(
    'metrics', meta_data,
    create_pk('id'),
    create_str('name', 128, False),
    create_str('description', 1024),
    create_str('category_id', 200),
    create_str('type', 50, False),
    create_json('type_params'),
    create_str('filter', 1024),
    create_json('metadata'),
    create_str('label', 255),
    create_str('format', 50),
    create_str('unit', 50),
    create_json('config'),
    create_str('time_granularity', 50),
    create_str('validation_status', 50),
    create_json('validation_result'),
    create_str('publish_status', 50),
    create_int('published_version_no'),
    create_datetime('last_published_at'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(),
)

table_metric_versions = Table(
    'metric_versions', meta_data,
    create_pk('id'),
    create_tuple_id_column('metric_id', False),
    create_str('metric_name', 128, False),
    create_int('version_no', False),
    create_str('operation_type', 20, False),
    create_json('content'),
    create_str('comments', 1024),
    create_int('rollback_from_version_no'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(),
)

table_semantic_models = Table(
    'semantic_models', meta_data,
    create_pk('id'),
    create_str('name', 128),
    create_str('description', 1024),
    create_json('node_relation'),
    create_json('entities'),
    create_json('measures'),
    create_json('dimensions'),
    create_json('defaults'),
    create_str('topic_id', 128),
    create_str('source_type', 128),
    create_str('primary_entity', 128),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_agent_cards = Table(
    'agent_cards', meta_data,
    create_pk('id'),
    create_str('name', 128),
    create_str('description', 1024),
    create_str('role', 50),
    create_bool("is_connecting"),
    create_json('capabilities'),
    create_json('supported_content_types'),
    create_json('metadata'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(), create_user_id()
)

table_action_types = Table(
    'action_types', meta_data,
    create_pk('action_type_id'),
    create_str('name', 128),
    create_str('code', 50),
    create_description(),
    create_bool('requires_approval'),
    create_bool('enabled'),
    create_str('category', 50),
    create_json('parameters'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_suggested_actions = Table(
    'suggested_actions', meta_data,
    create_pk('suggested_action_id'),
    create_str('name', 128),
    create_tuple_id_column('type_id'),
    create_str('risk_level', 20),
    create_description(),
    create_str('expected_outcome', 1024),
    create_json('conditions'),
    create_str('execution_mode', 20),
    create_str('priority', 20),
    create_bool('enabled'),
    create_int('execution_count'),
    create_number('success_rate'),
    create_datetime('last_executed'),
    create_json('parameters'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_analysis = Table(
    'analysis', meta_data,
    create_pk('analysis_id'),
    create_str('hypothesis_id', 128),
    create_json('hypotheses'),
    create_json('test_results'),
    create_json('analysis_metrics'),
    create_json('metrics_card_data'),
    create_json('purchase_behaviors'),
    create_json('customer_characteristics'),
    create_json('data_explain_dict'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(), create_user_id()
)

table_analysis_reports = Table(
    'analysis_reports', meta_data,
    create_pk('analysis_report_id'),
    create_json('header'),
    create_str('content', 1024),
    create_str('challenge_id', 128),
    create_str('status', 50),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(), create_user_id()
)

table_chat_sessions = Table(
    'chat_sessions', meta_data,
    create_pk('id'),
    create_str('title', 10, False),
    create_json('messages'),
    create_str('analysis_type', 10, False),
    create_user_id(),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_data_profiles = Table(
    'data_profiles', meta_data,
    create_pk('id'),
    create_str('name', 128),
    create_str('target', 128),
    create_json('outputs'),
    create_str('description', 1024),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_metric_categories = Table(
    'metric_categories', meta_data,
    create_pk('id'),
    create_str('name', 128),
    create_str('description', 1024),
    create_str('color', 128),
    create_str('icon', 128),
    # create_bool('is_active'),
    # create_number('sort_order'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_virtual_ontologies = Table(
    'virtual_ontologies', meta_data,
    create_pk('ontology_id'),
    create_str('space_id', 60),
    create_str('name', 128, False),
    create_str('description', 1024),
    create_str('owner', 128),
    create_str('technical_owner', 128),
    create_json('tags'),
    create_str('sensitivity', 32),
    # datasourceId 已下放到 VirtualObject.datasourceId，写入 virtual_objects JSON。
    create_json('virtual_objects'),
    create_json('virtual_links'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_business_glossary = Table(
    'business_glossary', meta_data,
    create_pk('standard_id'),
    create_str('name', 255, False),
    create_str('display_name', 255),
    create_str('description', 2048),
    create_str('language', 16),
    create_str('status', 32),
    create_str('owner', 128),
    create_json('tags'),
    create_json('categories'),
    create_json('terms'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_data_asset_catalogs = Table(
    'data_asset_catalogs', meta_data,
    create_pk('catalog_id'),
    create_str('name', 255, False),
    create_str('description', 1024),
    create_str('parent_id', 60),
    create_int('order_index'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_data_products = Table(
    'data_products', meta_data,
    create_pk('product_id'),
    create_str('name', 255, False),
    create_str('display_name', 255),
    create_str('status', 32),
    create_str('product_type', 32),
    create_str('visibility', 32),
    create_str('domain', 128),
    create_str('owner', 128),
    create_str('description', 2048),
    create_str('product_version', 32),
    create_str('catalog_id', 60),
    create_int('value_score'),
    create_json('tags'),
    create_json('categories'),
    create_json('topic_ids'),
    create_json('product'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_data_asset_snapshots = Table(
    'data_asset_snapshots', meta_data,
    create_pk('snapshot_id'),
    create_str('snapshot_date', 20, False),
    create_int('total_topics'),
    create_int('total_rows'),
    create_int('total_factors'),
    create_int('product_count'),
    create_json('topic_sizes'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock()
)

table_bi_analysis = Table(
    'bi_analysis', meta_data,
    create_pk('id'),
    create_str('name', 128),
    create_str('description', 1024),
    create_json('cards'),
    create_bool("isTemplate"),
    create_tenant_id(), *create_tuple_audit_columns(), create_user_id()
)

table_metric_subscriptions = Table(
    'metric_subscriptions', meta_data,
    create_pk('id'),
    create_str('analysis_id', 50, False),
    create_str('frequency', 20, False),
    create_int('interval'),
    create_str('time', 10),
    create_str('date', 20),
    create_str('weekday', 10),
    create_int('day_of_month'),
    create_str('month', 10),
    create_json('recipients'),
    create_bool('enabled', False),
    create_bool('only_on_alert_triggered', False),
    create_tenant_id(), *create_tuple_audit_columns(), create_user_id()
)

table_global_alert_rules = Table(
    'global_alert_rules', meta_data,
    create_pk('id'),
    create_str('name', 128),
    create_bool('enabled'),
    create_str('priority', 20),
    create_str('description', 1024),
    create_str('condition_logic', 10),
    create_json('conditions'),
    create_json('actions'),
    create_json('next_action'),
    create_str('decision', 1024),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(), create_user_id()
)

table_alert_instances = Table(
    'alert_instances', meta_data,
    create_pk('instance_id'),
    create_str('rule_id', 50),
    create_str('rule_name', 128),
    create_datetime('trigger_time'),
    create_str('severity', 20),
    create_str('message', 1024),
    create_bool('action_executed'),
    create_json('condition_results'),
    create_json('actions'),
    create_bool('acknowledged'),
    create_str('acknowledged_by', 50),
    create_datetime('acknowledged_at'),
    create_str('acknowledge_reason', 1024),
    create_datetime('next_trigger_time'),
    create_int('interval_minutes'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(), create_user_id()
)

# metric materialization, schedule flattened into columns so the scheduler can scan it
table_metric_materializations = Table(
    'metric_materializations', meta_data,
    create_pk('id'),
    create_str('name', 200),
    create_str('metric_id', 50, False), create_str('metric_name', 255, False),
    create_str('metric_label', 255),
    create_tuple_id_column('target_topic_id'), create_str('target_topic_name', 200),
    create_bool('auto_create_topic', False),
    create_str('time_grain', 10, False),
    create_json('group_by'),
    create_medium_text('where_clause'),
    create_tuple_id_column('value_bucket_id'), create_int('value_bucket_version'),
    create_str('write_mode', 20, False), create_str('engine', 20, False),
    create_str('frequency', 20), create_str('time', 10),
    create_str('date', 20), create_str('weekday', 10), create_int('day_of_month'),
    create_bool('schedule_enabled', False), create_bool('enabled', False),
    create_json('factor_mapping'),
    create_bool('rebuild_pending', False),
    create_str('description', 1024),
    create_tenant_id(), *create_tuple_audit_columns(), create_user_id()
)

table_materialization_flows = Table(
    'materialization_flows', meta_data,
    create_pk('id'),
    create_str('name', 200),
    create_json('materialization_ids'),
    create_json('manual_edges'),
    create_str('frequency', 20), create_str('time', 10),
    create_str('date', 20), create_str('weekday', 10), create_int('day_of_month'),
    create_bool('schedule_enabled', False), create_bool('enabled', False),
    create_str('description', 1024),
    create_tenant_id(), *create_tuple_audit_columns(), create_user_id()
)

table_materialization_runs = Table(
    'materialization_runs', meta_data,
    create_pk('run_id'),
    create_str('materialization_id', 50, False),
    create_str('materialization_name', 200),
    create_str('metric_name', 255),
    create_tuple_id_column('flow_id'), create_str('flow_name', 200),
    create_str('status', 10, False), create_str('trigger_type', 10, False),
    create_str('engine', 20, False),
    create_date('window_start'), create_date('window_end'),
    create_int('row_count'), create_int('duration_ms'),
    create_medium_text('error_message'), create_medium_text('sql_preview'),
    create_datetime('started_at'), create_datetime('finished_at'),
    create_tenant_id(), *create_tuple_audit_columns()
)

table_materialization_job_locks = Table(
    'materialization_job_locks', meta_data,
    create_pk('lock_id'), create_tuple_id_column('tenant_id', False),
    create_tuple_id_column('materialization_id', False),
    create_str('frequency', 10, False), create_date('process_date', False),
    create_str('status', 10, False),
    create_tuple_id_column('user_id', False), create_datetime('created_at', False),
    # one lock row per (tenant, materialization, frequency, process date),
    # mutual exclusion of materialization jobs relies on this constraint
    UniqueConstraint('tenant_id', 'materialization_id', 'frequency', 'process_date',
                     name='uq_materialization_job_locks_on_scope')
)

# task hub
table_task_definitions = Table(
    'task_definitions', meta_data,
    create_pk('task_id'), create_str('name', 200, False), create_description(),
    create_str('task_type', 64, False), create_str('execution_mode', 32, False),
    create_str('engine_kind', 128, False), create_str('engine_id', 255, False),
    create_json('engine_ref'), create_json('schedule'), create_bool('enabled', False),
    create_tuple_id_column('owner_id'), create_json('tags'), create_json('params'),
    create_json('external_trigger'), create_json('callback'),
    create_int('dependency_wait_timeout_minutes', False), create_int('freshness_sla_minutes'),
    create_datetime('synced_at'), create_json('last_run_summary'),
    create_tenant_id(), *create_tuple_audit_columns(), create_optimistic_lock(),
    UniqueConstraint('tenant_id', 'engine_kind', 'engine_id', name='uk_task_engine')
)
table_task_refs = Table(
    'task_refs', meta_data,
    create_pk('ref_id'), create_tuple_id_column('task_id', False), create_str('ref_type', 64, False),
    create_str('target_id', 512, False), create_str('target_name', 512), create_str('ref_role', 16, False),
    create_bool('inferred', False), create_bool('unresolved', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_task_dependencies = Table(
    'task_dependencies', meta_data,
    create_pk('dependency_id'), create_tuple_id_column('upstream_task_id', False),
    create_tuple_id_column('downstream_task_id', False), create_str('kind', 32, False),
    create_str('adoption_status', 32, False), create_str('condition_type', 32, False),
    create_str('instance_policy', 32, False), create_bool('enabled', False),
    create_int('offset_days', False), create_tuple_id_column('declared_by'),
    create_tenant_id(), *create_tuple_audit_columns(),
    UniqueConstraint('tenant_id', 'downstream_task_id', 'upstream_task_id', name='uk_dependency_pair')
)
table_task_runs = Table(
    'task_runs', meta_data,
    create_pk('run_id'), create_tuple_id_column('task_id', False), create_str('task_type', 64, False),
    create_str('instance_key', 512, False), create_int('attempt', False), create_tuple_id_column('retry_of_run_id'),
    create_date('process_date'), create_datetime('window_start'), create_datetime('window_end'),
    create_str('status', 32, False), create_str('trigger_type', 32, False),
    create_bool('bypass_dependencies', False), create_str('idempotency_key', 255, False),
    create_str('request_hash', 64), create_str('engine_run_key', 512, False),
    create_str('execution_target', 255), create_str('callback_token_hash', 64),
    create_datetime('started_at'), create_datetime('finished_at'), create_int('duration_ms'), create_int('row_count'),
    create_str('error_code', 128), create_medium_text('error_message'), create_json('result_refs'),
    create_tuple_id_column('triggered_by'), create_tenant_id(), *create_tuple_audit_columns(),
    UniqueConstraint('tenant_id', 'task_id', 'instance_key', 'attempt', name='uk_run_attempt'),
    UniqueConstraint('tenant_id', 'task_id', 'idempotency_key', name='uk_run_idempotency'),
    UniqueConstraint('tenant_id', 'task_id', 'engine_run_key', name='uk_run_engine')
)
table_task_run_dependencies = Table(
    'task_run_dependencies', meta_data,
    create_pk('run_dependency_id'), create_tuple_id_column('run_id', False),
    create_tuple_id_column('dependency_id', False), create_tuple_id_column('upstream_run_id'),
    create_str('state', 32, False), create_medium_text('reason'), create_datetime('evaluated_at'),
    create_tenant_id(), *create_tuple_audit_columns(),
    UniqueConstraint('tenant_id', 'run_id', 'dependency_id', name='uk_run_dependency')
)
table_task_alert_rules = Table(
    'task_alert_rules', meta_data,
    create_pk('rule_id'), create_str('name', 200, False), create_tuple_id_column('scope_task_id'),
    create_str('scope_task_type', 64), create_str('event_type', 64, False), create_json('threshold'),
    create_json('channel'), create_int('throttle_minutes', False), create_bool('enabled', False),
    create_tenant_id(), *create_tuple_audit_columns()
)
table_task_alert_events = Table(
    'task_alert_events', meta_data,
    create_pk('alert_event_id'), create_tuple_id_column('rule_id', False), create_tuple_id_column('task_id'),
    create_tuple_id_column('run_id'), create_str('event_key', 512, False), create_str('status', 32, False),
    create_json('payload'), create_medium_text('error_message'), create_datetime('sent_at'),
    create_tenant_id(), *create_tuple_audit_columns(),
    UniqueConstraint('tenant_id', 'event_key', name='uk_alert_event_key')
)
table_task_sync_states = Table(
    'task_sync_states', meta_data,
    create_pk('sync_id'), create_str('adapter_name', 255, False), create_json('cursor'),
    create_str('status', 32, False), create_datetime('last_sync_at'), create_datetime('last_success_at'),
    create_medium_text('error_message'), create_tenant_id(), *create_tuple_audit_columns(),
    UniqueConstraint('tenant_id', 'adapter_name', name='uk_sync_adapter')
)
table_task_job_locks = Table(
    'task_job_locks', meta_data,
    create_pk('lock_id'), create_tuple_id_column('task_id', False), create_str('instance_key', 512, False),
    create_int('attempt', False), create_tuple_id_column('run_id', False), create_str('owner_id', 255),
    create_datetime('locked_at'), create_datetime('expires_at'),
    create_tenant_id(), *create_tuple_audit_columns(),
    UniqueConstraint('tenant_id', 'task_id', 'instance_key', 'attempt', name='uk_task_job_lock')
)

# noinspection DuplicatedCode
tables: Dict[str, Table] = {
    # snowflake workers
    SNOWFLAKE_WORKER_ID_TABLE: table_snowflake_competitive_workers,
    # system
    'pats': table_pats,
    'revoked_tokens': table_revoked_tokens,
    'tenants': table_tenants,
    'ai_models': table_ai_models,
    'external_writers': table_external_writers,
    'plugins': table_plugins,
    'data_sources': table_data_sources,
    'key_stores': table_key_stores,
    'kafka_collector_configs': table_kafka_collector_configs,
    # admin
    'users': table_users,
    'user_groups': table_user_groups,
    'user_group_metrics': table_user_group_metrics,
    'spaces': table_spaces,
    'enums': table_enums,
    'enum_items': table_enum_items,
    'tags': table_tags,
    'topic_tags': table_topic_tags,
    'topics': table_topics,
    'pipelines': table_pipelines,
    'pipeline_graphics': table_pipeline_graphics,
    'snapshot_schedulers': table_snapshot_schedulers,
    'snapshot_job_locks': table_snapshot_job_locks,
    'topic_archive_policies': table_topic_archive_policies,
    'archive_batches': table_archive_batches,
    # console
    'connected_spaces': table_connected_spaces,
    'connected_space_graphics': table_connected_space_graphics,
    'subjects': table_subjects,
    'reports': table_reports,
    'dashboards': table_dashboards,
    # gui
    'favorites': table_favorites,
    'last_snapshots': table_last_snapshot,
    # analysis index
    'factor_index': table_factor_index,
    'pipeline_index': table_pipeline_index,
    # dqc
    'catalogs': table_catalogs,
    'monitor_rules': table_monitor_rules,
    'monitor_job_locks': table_monitor_job_locks,
    'pii_classification_terms': table_pii_classification_terms,
    # indicator
    'buckets': table_buckets,
    'indicators': table_indicators,
    'objectives': table_objectives,
    'derived_objectives': table_derived_objectives,
    'convergences': table_convergences,
    'achievement_plugin_tasks': table_achievement_plugin_tasks,
    # system
    'competitive_lock': table_competitive_lock,
    'scheduled_task': table_scheduled_task,
    'scheduled_task_history': table_scheduled_task_history,
    'operations': table_operations,
    'package_versions': table_package_versions,
    'audit_log': table_audit_log,
    'publish_notification_setting': table_publish_notification_setting,
    # webhook
    'subscription_event_locks': table_subscription_event_locks,
    'subscription_events': table_subscription_event,
    'notification_definitions': table_notification_definition,
    # collector
    'collector_module_config': table_collector_module_config,
    'collector_model_config': table_collector_model_config,
    'collector_table_config': table_collector_table_config,
    'trigger_event': table_trigger_event,
    'trigger_online': table_trigger_online,
    'trigger_module': table_trigger_module,
    'trigger_model': table_trigger_model,
    'trigger_table': table_trigger_table,
    'change_data_record': table_change_data_record,
    'change_data_record_history': table_change_data_record_history,
    'change_data_json': table_change_data_json,
    'change_data_json_history': table_change_data_json_history,
    'collector_batch_semantic_pipelines': table_collector_batch_semantic_pipelines,
    'collector_batch_table_config': table_collector_batch_table_config,
    'collector_batch_config_log': table_collector_batch_config_log,
    'collector_batch_data_shard': table_collector_batch_data_shard,
    
    "business_challenges": table_business_challenges,
    "hypotheses": table_hypotheses,
    "metrics": table_metrics,
    "metric_versions": table_metric_versions,
    "semantic_models": table_semantic_models,
    "agent_cards": table_agent_cards,
    'analysis': table_analysis,
    "analysis_reports": table_analysis_reports,
    'chat_sessions': table_chat_sessions,
    'data_profiles': table_data_profiles,
    'metric_categories': table_metric_categories,
    'bi_analysis': table_bi_analysis,
    'metric_subscriptions': table_metric_subscriptions,
    'metric_materializations': table_metric_materializations,
    'materialization_flows': table_materialization_flows,
    'materialization_runs': table_materialization_runs,
    'materialization_job_locks': table_materialization_job_locks,
    'task_definitions': table_task_definitions,
    'task_refs': table_task_refs,
    'task_dependencies': table_task_dependencies,
    'task_runs': table_task_runs,
    'task_run_dependencies': table_task_run_dependencies,
    'task_alert_rules': table_task_alert_rules,
    'task_alert_events': table_task_alert_events,
    'task_sync_states': table_task_sync_states,
    'task_job_locks': table_task_job_locks,
    'global_alert_rules': table_global_alert_rules,
    'alert_instances': table_alert_instances,
    'action_types': table_action_types,
    'suggested_actions': table_suggested_actions,
    'virtual_ontologies': table_virtual_ontologies,
    'business_glossary': table_business_glossary,
    'data_asset_catalogs': table_data_asset_catalogs,
    'data_products': table_data_products,
    'data_asset_snapshots': table_data_asset_snapshots,
}


# noinspection DuplicatedCode
def register_meta_table(table_name: str, table_def: Table) -> None:
    tables[table_name] = table_def


# noinspection DuplicatedCode
topic_tables: Dict[TopicId, Tuple[Table, datetime]] = {}


def find_table(table_name: str) -> Table:
    table = tables.get(table_name)
    if table is None:
        table = find_from_topic_tables(table_name)
    if table is None:
        raise UnexpectedStorageException(f'Table[{table_name}] definition not found.')
    return table


def find_from_topic_tables(table_name: str) -> Optional[Table]:
    found = topic_tables.get(table_name)
    if found is None:
        return None
    else:
        return found[0]


def register_table(topic: Topic, datasource: DataSource) -> None:
    existing = topic_tables.get(topic.topicId)
    if existing is not None:
        last_modified_at = existing[1]
        if last_modified_at >= topic.lastModifiedAt:
            # do nothing
            return
    
    if is_raw_topic(topic):
        topic_tables[topic.topicId] = (build_by_raw(topic, datasource), topic.lastModifiedAt)
    elif is_aggregation_topic(topic):
        topic_tables[topic.topicId] = (build_by_aggregation(topic, datasource), topic.lastModifiedAt)
    else:
        topic_tables[topic.topicId] = (build_by_regular(topic, datasource), topic.lastModifiedAt)
