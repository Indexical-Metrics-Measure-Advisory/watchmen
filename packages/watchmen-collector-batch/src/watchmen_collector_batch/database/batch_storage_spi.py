from abc import ABC, abstractmethod
from typing import Optional, Tuple, List, Dict, Sequence, Any


class BatchStorageSPI(ABC):
    
    @abstractmethod
    def get_shard_bound_cursor(
            self,
            cursor: Optional[Tuple],
            table_name: str,
            pk_columns: List[str],
            shard_step_rows: int,
            schema: str,
            filter_expr: Optional[str] = None,
            filter_params: Optional[Dict[str, Any]] = None
    ) -> Optional[Tuple]:
        pass

    @abstractmethod
    def fetch_keys_in_shard(
            self,
            start_cursor: Optional[Tuple],
            end_cursor: Tuple,
            table_name: str,
            pk_columns: List[str],
            chunk_size: int,
            schema: str,
            filter_expr: Optional[str] = None,
            filter_params: Optional[Dict[str, Any]] = None
    ) -> Tuple[List, Optional[Tuple]]:
        pass
    
    @abstractmethod
    def fetch_detail_by_keys(
            self,
            key_list: List[Tuple],
            table_name: str,
            pk_columns: List[str],
            select_columns: List[str],
            schema: str
    ) -> List[Dict]:
        pass

    @abstractmethod
    def insert_or_merge_all(
            self,
            table_name: str,
            pk_columns: Sequence[str],
            columns: Sequence[str],
            records: List[Dict[str, object]],
            batch_size: int,
            schema: str
    ) -> Optional[List[Dict]]:
        pass

