from typing import List, Dict, Any, Tuple
from watchmen_collector_batch.database.batch_storage_spi import BatchStorageSPI
from watchmen_collector_batch.model import FieldsMapping, BatchTableConfig


def apply_fields_mapping(record: Dict[str, Any], mappings: List[FieldsMapping]) -> Dict[str, Any]:
    """
    Apply field mapping rules: map sourceFieldName to targetFieldName.
    mappings is guaranteed non-empty by pre-check before calling this function.
    """
    mapped_row = {}
    for m in mappings:
        if m.sourceFieldName is None or m.targetFieldName is None:
            raise ValueError(f"Invalid field mapping entry: sourceFieldName or targetFieldName is null")
        mapped_row[m.targetFieldName] = record.get(m.sourceFieldName)
    return mapped_row


def batch_load_by_keys(
        batch_storage: BatchStorageSPI,
        table_config: BatchTableConfig,
        key_list: List[Tuple],
        source_schema: str,
        target_schema: str = "ods") -> None:
    """
    Workflow:
    1. Validate required fieldsMapping is configured
    2. Fetch detail records from source using key_list via fetch_detail_by_keys
    3. Transform fields following fieldsMapping configuration
    4. Upsert mapped records into target table by insert_or_merge_all
    """
    if not key_list:
        return

    mappings = table_config.fieldsMapping or []
    if not mappings:
        raise ValueError(f"BatchTableConfig missing required fieldsMapping. "
                         f"configId: {table_config.configId}, targetTable: {table_config.targetTableName}")

    # also check each mapping entry
    for m in mappings:
        if m.sourceFieldName is None or m.targetFieldName is None:
            raise ValueError(f"Invalid field mapping in config {table_config.configId}: "
                             f"sourceFieldName or targetFieldName cannot be empty")

    pk_cols = table_config.primaryKey or []
    source_table = table_config.sourceTableName
    target_table = table_config.targetTableName

    # collect required source columns from mapping definition
    select_columns = [m.sourceFieldName for m in mappings if m.sourceFieldName]

    detail_rows = batch_storage.fetch_detail_by_keys(
        key_list=key_list,
        table_name=source_table,
        pk_columns=pk_cols,
        select_columns=select_columns,
        schema=source_schema
    )

    mapped_rows = [apply_fields_mapping(row, mappings) for row in detail_rows]

    batch_storage.insert_or_merge_all(
        schema=target_schema,
        table_name=target_table,
        pk_columns=pk_cols,
        records=mapped_rows
    )
