import logging
import threading
from collections import OrderedDict
from typing import Optional

from sqlalchemy import Engine

from watchmen_model.system import DataSource, DataSourceType

logger = logging.getLogger(__name__)


class EngineCache:
    
    def __init__(self, max_cache_size: int = 32):
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, Engine] = OrderedDict()
        self._max_size = max_cache_size

    @staticmethod
    def _make_key(ds: DataSource) -> str:
        # use datasource id to key
        return ds.dataSourceId

    def get_or_create(self, ds: DataSource, **engine_kwargs) -> Engine:
        """
        create or get engine,
        engine_kwargs：pool_size, max_overflow, echo...
        """
        key = self._make_key(ds)
        with self._lock:
            if key in self._cache:
                # LRU：Move to the end to mark it as recently used
                self._cache.move_to_end(key)
                return self._cache[key]

            eng = self._create_db_engine(ds)

            if len(self._cache) >= self._max_size:
                # Evict the least recently used entry: dispose first, then remove it
                evict_key, evict_eng = self._cache.popitem(last=False)
                evict_eng.dispose()

            self._cache[key] = eng
            return eng

    def dispose_one(self, ds: DataSource) -> bool:
        key = self._make_key(ds)
        with self._lock:
            if key in self._cache:
                eng = self._cache.pop(key)
                eng.dispose()
                return True
        return False

    def dispose_all(self):
        with self._lock:
            for eng in self._cache.values():
                eng.dispose()
            self._cache.clear()

    @staticmethod
    def _create_db_engine(ds: DataSource) -> Optional[Engine]:
        if ds.dataSourceType == DataSourceType.ORACLE:
            from watchmen_storage_oracle import OracleDataSourceHelper, OracleDataSourceParams
            return OracleDataSourceHelper.acquire_engine_by_params(
                username=ds.username,
                password=ds.password,
                host=ds.host,
                port=ds.port,
                name=ds.name,
                data_source_params=ds.data_source_params,
                params=OracleDataSourceParams(echo=False, poolRecycle=3600)
            )
        if ds.dataSourceType == DataSourceType.POSTGRESQL:
            from watchmen_storage_postgresql import PostgreSQLDataSourceHelper, PostgreSQLDataSourceParams
            return PostgreSQLDataSourceHelper.acquire_engine_by_params(
                username=ds.username,
                password=ds.password,
                host=ds.host,
                port=ds.port,
                name=ds.name,
                data_source_params=ds.data_source_params,
                params=PostgreSQLDataSourceParams(echo=False, poolRecycle=3600)
            )
        if ds.dataSourceType == DataSourceType.MYSQL:
            from watchmen_storage_mysql import MySQLDataSourceHelper, MySQLDataSourceParams
            return MySQLDataSourceHelper.acquire_engine_by_params(
                username=ds.username,
                password=ds.password,
                host=ds.host,
                port=ds.port,
                name=ds.name,
                data_source_params=ds.data_source_params,
                params=MySQLDataSourceParams(echo=False, poolRecycle=3600)
            )
        if ds.dataSourceType == DataSourceType.MSSQL:
            from watchmen_storage_mssql import MSSQLDataSourceHelper, MSSQLDataSourceParams
            return MSSQLDataSourceHelper.acquire_engine_by_params(
                username=ds.username,
                password=ds.password,
                host=ds.host,
                port=ds.port,
                name=ds.name,
                data_source_params=ds.data_source_params,
                params=MSSQLDataSourceParams(echo=False, poolRecycle=3600)
            )
        raise ValueError(f'engine type[{ds.dataSourceType}] is not supported yet.')
    

# Global singleton cache instance, shared across the entire process.
engine_cache = EngineCache(max_cache_size=32)

