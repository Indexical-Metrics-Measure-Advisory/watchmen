from enum import Enum
from typing import Dict, Optional, Any, Tuple, List, Union

from watchmen_model.common import TenantBasedTuple
from watchmen_utilities import ExtendedBaseModel, ArrayHelper


class ShardType(int, Enum):
    LOAD = 1
    PIPELINE = 2


class FilterDef(ExtendedBaseModel):
    field: Optional[str] = None
    op: Optional[str] = None
    value: Optional[str] = None
    type: Optional[str] = None
    

class BatchDataShard(TenantBasedTuple):
    shardId: int
    configId: int
    name: str
    tableName: str
    startId: Tuple
    endId: Tuple
    rowsCount: int
    chunkProgress: Optional[Dict[str, Any]] = None
    type: int
    status: int
    result: Dict
    filterDefines: Optional[List[FilterDef]] = None
    
    def __setattr__(self, name, value):
        if name == 'filterDefines':
            super().__setattr__(name, construct_filter_defines(value))
        else:
            super().__setattr__(name, value)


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