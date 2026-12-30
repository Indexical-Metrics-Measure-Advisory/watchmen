from logging import getLogger
from typing import Optional, List, Union, Dict

from fastapi import APIRouter, Depends

from watchmen_auth import PrincipalService
from watchmen_collector_batch.common import ask_batch_collector_loading_shard_step_rows, ask_batch_collector_pipeline_shard_step_rows
from watchmen_collector_batch.database import ask_batch_storage
from watchmen_collector_batch.model import FilterDef
from watchmen_collector_batch.service import BatchShardGenerator
from watchmen_collector_batch.storage.batch_table_config_service import get_collector_batch_table_config_service
from watchmen_data_kernel.meta import DataSourceService
from watchmen_data_kernel.meta import TopicService
from watchmen_meta.common import ask_meta_storage, ask_snowflake_generator
from watchmen_model.admin import UserRole
from watchmen_rest import get_console_principal
from watchmen_storage import DataSourceHelper
from watchmen_utilities import ExtendedBaseModel, ArrayHelper

router = APIRouter()

logger = getLogger(__name__)



def construct_filter_define(filter_define: Optional[Union[FilterDef, Dict]]) -> Optional[FilterDef]:
    if filter_define is None:
        return None
    elif isinstance(filter_define, FilterDef):
        return filter_define
    else:
        return FilterDef(**filter_define)


def construct_filter_defines(filter_defines: Optional[List[Union[FilterDef, Dict]]]) -> Optional[List[FilterDef]]:
    if filter_defines is None:
        return None
    else:
        return ArrayHelper(filter_defines).map(lambda x: construct_filter_define(x)).to_list()


class CreateBatchShardRequest(ExtendedBaseModel):
    name: str
    filterDefines: Optional[List[FilterDef]] = None
    
    def __setattr__(self, name, value):
        if name == 'filterDefines':
            super().__setattr__(name, construct_filter_defines(value))
        else:
            super().__setattr__(name, value)
    
    
@router.post('/collector/batch/table/data/shard', tags=[UserRole.CONSOLE, UserRole.ADMIN], response_model=None)
async def create_collector_batch_table_config(
        req: CreateBatchShardRequest, principal_service: PrincipalService = Depends(get_console_principal)
):
    collector_batch_table_config_service = get_collector_batch_table_config_service(ask_meta_storage(),
                                                                                    ask_snowflake_generator(),
                                                                                    principal_service)
    
    batch_table_config = collector_batch_table_config_service.find_batch_table_config_by_name(req.name, principal_service.tenantId)
    source_datasource = DataSourceService(principal_service).find_by_id(batch_table_config.sourceDataSourceId)
    schema = DataSourceHelper.find_param(source_datasource.params, "schema")
    batch_storage = ask_batch_storage(source_datasource)
    generator =  BatchShardGenerator(
        ask_meta_storage(),
        ask_snowflake_generator(),
        principal_service,
        batch_table_config.configId,
        batch_table_config.sourceTableName,
        schema,
        batch_table_config.primaryKey,
        ask_batch_collector_loading_shard_step_rows(),
        batch_storage,
        1,
        filter_defs=req.filterDefines
    )
    generator.generate_shard()



class CreateTopicShardRequest(ExtendedBaseModel):
    topicId: str
    pipelineId: Optional[str] = None
    filterDefines: Optional[List[FilterDef]] = None
    
    def __setattr__(self, name, value):
        if name == 'filterDefines':
            super().__setattr__(name, construct_filter_defines(value))
        else:
            super().__setattr__(name, value)
            

@router.post('/collector/batch/topic/data/shard', tags=[UserRole.CONSOLE, UserRole.ADMIN], response_model=None)
async def create_collector_batch_table_config(
        req: CreateTopicShardRequest, principal_service: PrincipalService = Depends(get_console_principal)
):
    topic = TopicService(principal_service).find_by_id(req.topicId)
    datasource = DataSourceService(principal_service).find_by_id(topic.dataSourceId)
    schema = DataSourceHelper.find_param(datasource.params, "schema")
    batch_storage = ask_batch_storage(datasource)
    generator = BatchShardGenerator(
        ask_meta_storage(),
        ask_snowflake_generator(),
        principal_service,
        int(topic.topicId),
        "topic_"+topic.name,
        schema,
        ["id_"],
        ask_batch_collector_pipeline_shard_step_rows(),
        batch_storage,
        2,
        filter_defs=req.filterDefines
    )
    generator.generate_shard({"pipeline_id": req.pipelineId})