from typing import Optional, List, Tuple, Dict

from watchmen_auth import PrincipalService
from watchmen_collector_batch.database.batch_storage_spi import BatchStorageSPI
from watchmen_collector_batch.model import BatchDataShard, FilterDef
from watchmen_collector_batch.storage import get_batch_data_shard_service
from watchmen_storage import TransactionalStorageSPI, SnowflakeGenerator
from .filter import parse_filter_defs



class BatchShardGenerator:
    """
    Generator to produce BatchDataShard for a single table and persist shard metadata.
    It keeps track of the current start cursor and iteratively calls get_shard_bound_cursor
    to split the whole table into shards.
    Shard range semantic: (start_cursor, end_cursor]
    """
    def __init__(
        self,
        storage: TransactionalStorageSPI,
        snowflake_generator: SnowflakeGenerator,
        principal_service: PrincipalService,
        table_config_id: int,
        table_name: str,
        schema: Optional[str],
        pk_columns: List[str],
        shard_step_rows: int,
        batch_storage: BatchStorageSPI,
        type: int,
        force_restart: bool = False,
        filter_defs: Optional[List[FilterDef]] = None
    ):
        
        self.meta_storage = storage
        self.snowflake_generator = snowflake_generator
        self.principal_service = principal_service
        
        self.table_config_id=table_config_id
        self.table_name = table_name
        self.schema = schema
        self.pk_columns = pk_columns
        self.shard_step_rows = shard_step_rows
        self.batch_storage = batch_storage
        self.type = type
        
        self.data_shard_service = get_batch_data_shard_service(self.meta_storage,
                                                               self.snowflake_generator,
                                                               self.principal_service)

        # Starting point: None means start from the very first record
        self._current_start: Optional[Tuple] = None
        self.force_restart = force_restart
        
        self.filter_defs = filter_defs
        
    
    def _load_last_shard_cursor(self) -> Optional[Tuple]:
        """
        Optional: for resume / breakpoint.
        Implement inside data_shard_service to query the latest saved shard for this table.
        """
        if self.force_restart:
            return None
        last_shard = self.data_shard_service.find_latest_shard(self.table_name)
        if last_shard:
            return last_shard[0].endId
        return None
    
    def generate_shard(self, result: Dict = None):
        self._current_start = self._load_last_shard_cursor()
        filter_expr, filter_params = parse_filter_defs(self.filter_defs or [])
        while True:
            # fetch the next shard boundary
            end_cursor = self.batch_storage.get_shard_bound_cursor(
                cursor=self._current_start,
                table_name=self.table_name,
                pk_columns=self.pk_columns,
                shard_step_rows=self.shard_step_rows,
                schema=self.schema,
                filter_expr=filter_expr,
                filter_params=filter_params
            )

            if end_cursor is None:
                # reach end of table
                break

            shard = BatchDataShard(
                shardId=self.snowflake_generator.next_id(),
                configId=self.table_config_id,
                name=None,
                tableName=self.table_name,
                startId=self._current_start,
                endId=end_cursor,
                rowsCount=self.shard_step_rows,
                chunkProgress=None,
                type=self.type,
                status=0,
                result=result,
                tenantId=self.principal_service.tenantId,
                filterDefines=self.filter_defs
            )
            
            self.data_shard_service.create_shard(shard)

            # move cursor forward for next round
            self._current_start = end_cursor
