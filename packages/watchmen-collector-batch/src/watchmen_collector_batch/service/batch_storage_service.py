from typing import Optional

from watchmen_auth import PrincipalService
from watchmen_collector_batch.database import BatchStorageSPI, ask_batch_storage
from watchmen_data_kernel.meta import DataSourceService
from watchmen_storage import DataSourceHelper


def get_batch_storage_by_data_source_id(data_source_id: str, principal_service: PrincipalService) -> BatchStorageSPI:
    source_datasource = DataSourceService(principal_service).find_by_id(data_source_id)
    batch_storage = ask_batch_storage(source_datasource)
    return batch_storage


def get_schema_by_data_source_id(data_source_id: str, principal_service: PrincipalService) -> Optional[str]:
    source_datasource = DataSourceService(principal_service).find_by_id(data_source_id)
    schema = DataSourceHelper.find_param(source_datasource.params, "schema")
    return schema