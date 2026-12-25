from watchmen_model.system import DataSource, DataSourceType
from .batch_engine import engine_cache
from .batch_storage_spi import BatchStorageSPI
from .storage_oracle_batch import StorageOracleBatch
from .storage_postgresql_batch import StoragePostgreSQLBatch


def ask_batch_storage(datasource: DataSource) -> BatchStorageSPI:
    storage_type = datasource.dataSourceType
    if storage_type == DataSourceType.ORACLE:
        return build_oracle_storage(datasource)
    if storage_type == DataSourceType.POSTGRESQL:
        return build_postgresql_storage(datasource)

    raise ValueError(f'batch storage type[{storage_type}] is not supported yet.')


def build_oracle_storage(ds: DataSource) -> BatchStorageSPI:
    engine = engine_cache.get_or_create(ds)
    return StorageOracleBatch(engine)


def build_postgresql_storage(ds: DataSource) -> BatchStorageSPI:
    engine = engine_cache.get_or_create(ds)
    return StoragePostgreSQLBatch(engine)

