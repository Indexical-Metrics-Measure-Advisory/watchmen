from enum import Enum
from typing import Dict, Optional, Any, Tuple

from watchmen_model.common import TenantBasedTuple

class ShardType(int, Enum):
    LOAD = 1,
    PIPELINE = 2
    
 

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
