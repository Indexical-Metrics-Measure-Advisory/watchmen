from typing import Optional, List

from watchmen_auth import PrincipalService
from watchmen_collector_batch.model import BatchDataShard
from watchmen_meta.common import TupleService, TupleShaper
from watchmen_meta.common.storage_service import StorableId
from watchmen_model.common import Storable
from watchmen_storage import EntityName, EntityRow, EntityShaper, TransactionalStorageSPI, SnowflakeGenerator, \
    EntityLimitedFinder, EntityCriteriaExpression, ColumnNameLiteral, EntitySortColumn, EntitySortMethod
from watchmen_utilities import serialize_to_json, deserialize_from_json, ArrayHelper


class BatchDataShardShaper(EntityShaper):
    def serialize(self, entity: BatchDataShard) -> EntityRow:
        return TupleShaper.serialize_tenant_based(entity,
                                                  {
                                                      'shard_id': entity.shardId,
                                                      'config_id': entity.configId,
                                                      'name': entity.Name,
                                                      'table_name': entity.tableName,
                                                      'start_id': serialize_to_json(entity.startId),
                                                      'end_id': serialize_to_json(entity.endId),
                                                      'total_rows': entity.rowCount,
                                                      'chunk_progress': entity.chunkProgress,
                                                      'type': entity.type,
                                                      'status': entity.status,
                                                      'result': entity.result,
                                                      'filter_defines': ArrayHelper(entity.filterDefines).map(lambda x: x.to_dict()).to_list(),
                                                  })
    
    def deserialize(self, row: EntityRow) -> BatchDataShard:
        # noinspection PyTypeChecker
        return TupleShaper.deserialize_tenant_based(row,
                                                    BatchDataShard(
                                                        shardId=row.get('shard_id'),
                                                        configId=row.get('config_id'),
                                                        name=row.get('name'),
                                                        tableName=row.get('table_name'),
                                                        startId=safe_tuple(deserialize_from_json(row.get('start_id'))),
                                                        endId=safe_tuple(deserialize_from_json(row.get('end_id'))),
                                                        rowsCount=row.get('total_rows'),
                                                        chunkProgress=row.get('chunk_progress'),
                                                        type=row.get('type'),
                                                        status=row.get('status'),
                                                        result=row.get('result'),
                                                        filterDefines=row.get('filter_defines')
                                                    ))

def safe_tuple(v):
    return tuple(v) if v is not None else None

COLLECTOR_BATCH_DATA_SHARD_TABLE = 'collector_batch_data_shard'
COLLECTOR_BATCH_DATA_SHARD_ENTITY_SHAPER = BatchDataShardShaper()


class BatchDataShardService(TupleService):
    
    def should_record_operation(self) -> bool:
        return False
    
    def get_entity_name(self) -> EntityName:
        return COLLECTOR_BATCH_DATA_SHARD_TABLE
    
    def get_entity_shaper(self) -> EntityShaper:
        return COLLECTOR_BATCH_DATA_SHARD_ENTITY_SHAPER
    
    # noinspection SpellCheckingInspection
    def get_storable_id_column_name(self) -> EntityName:
        return 'shard_id'
    
    # noinspection SpellCheckingInspection
    def get_storable_id(self, storable: BatchDataShard) -> StorableId:
        # noinspection PyTypeChecker
        return storable.shardId
    
    # noinspection SpellCheckingInspection
    def set_storable_id(self, storable: BatchDataShard, storable_id: int) -> Storable:
        storable.shardId = storable_id
        return storable
    
    def create_shard(self, shard: BatchDataShard) -> None:
        self.begin_transaction()
        try:
            self.create(shard)
            self.commit_transaction()
        except Exception as e:
            self.rollback_transaction()
            raise e
        finally:
            self.close_transaction()
    
    def update_shard(self, shard: BatchDataShard) -> Optional[BatchDataShard]:
        self.begin_transaction()
        try:
            result = self.update(shard)
            self.commit_transaction()
            # noinspection PyTypeChecker
            return result
        except Exception as e:
            self.rollback_transaction()
            raise e
        finally:
            self.close_transaction()
    
    def find_shard_by_id(self, shard_id: str) -> Optional[BatchDataShard]:
        self.begin_transaction()
        try:
            result = self.find_by_id(shard_id)
            self.commit_transaction()
            # noinspection PyTypeChecker
            return result
        except Exception as e:
            self.rollback_transaction()
            raise e
        finally:
            self.close_transaction()
            
    def find_unfinished(self) -> Optional[List[BatchDataShard]]:
        self.begin_transaction()
        try:
            # noinspection PyTypeChecker
            return self.storage.find_distinct_values(
                self.get_entity_finder_for_columns(
                    criteria=[
                        EntityCriteriaExpression(left=ColumnNameLiteral(columnName='status'), right=0)
                    ],
                    distinctColumnNames=['shard_id',
                                         'tenant_id'],
                    distinctValueOnSingleColumn=False,
                    sort=[EntitySortColumn(name='shard_id', method=EntitySortMethod.ASC)]
                )
            )
        finally:
            self.close_transaction()
            
    def find_latest_shard(self, table_name: str) -> Optional[BatchDataShard]:
        try:
            self.storage.connect()
            return self.storage.find_limited(
                EntityLimitedFinder(
                    name=self.get_entity_name(),
                    shaper=self.get_entity_shaper(),
                    criteria=[
                        EntityCriteriaExpression(left=ColumnNameLiteral(columnName='status'), right=0),
                        EntityCriteriaExpression(left=ColumnNameLiteral(columnName='table_name'), right=table_name)
                    ],
                    sort=[EntitySortColumn(name='shard_id', method=EntitySortMethod.DESC)],
                    limit=1
                )
            )
        finally:
            self.storage.close()


def get_batch_data_shard_service(storage: TransactionalStorageSPI,
                                 snowflake_generator: SnowflakeGenerator,
                                 principal_service: PrincipalService
                                 ) -> BatchDataShardService:
    return BatchDataShardService(storage, snowflake_generator, principal_service)
