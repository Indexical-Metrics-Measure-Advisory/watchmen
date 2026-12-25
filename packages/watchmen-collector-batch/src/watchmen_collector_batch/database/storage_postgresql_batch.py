import logging
from typing import Dict, Sequence, List, Optional, Tuple, Iterator, Any
from sqlalchemy import Engine, text

from watchmen_model.system import DataSource
from watchmen_storage import DataSourceHelper
from .batch_storage_spi import BatchStorageSPI


logger = logging.getLogger(__name__)


class StoragePostgreSQLBatch(BatchStorageSPI):
    
    def __init__(self,
                 engine: Engine):
        self.engine = engine
    
    def get_shard_bound_cursor(
            self,
            cursor: Optional[Tuple],
            table_name: str,
            pk_columns: List[str],
            shard_step_rows: int,
            schema: str
    ) -> Optional[Tuple]:
        """
        Get the maximum pk tuple within the next up to shard_step_rows rows.
        Used for shard planner only, not returning full rows.

        Returns:
            - Tuple: the end cursor of this shard segment
            - None: no more data after given cursor
        """
        pk_columns = list(pk_columns)
        pk_len = len(pk_columns)
        _pk_col_str = ", ".join(pk_columns)
        
        if schema is None:
            _table_name = table_name
        else:
            _table_name = f"{schema}.{table_name}"
        
        bind_params: dict = {"step": shard_step_rows}
        where_clause = ""
        
        if cursor is not None:
            self._validate_cursor(cursor, pk_columns)
            col_tuple = f"({_pk_col_str})"
            val_tuple = ", ".join(f":v{i}" for i in range(pk_len))
            where_clause = f"WHERE {col_tuple} > ({val_tuple})"
            for idx, val in enumerate(cursor):
                bind_params[f"v{idx}"] = val
        
        sql = f"""
    SELECT MAX(({_pk_col_str}))
    FROM (
        SELECT {_pk_col_str}
        FROM {_table_name}
        {where_clause}
        ORDER BY {_pk_col_str} ASC
        LIMIT :step
    ) AS sub
    """
        
        with self.engine.connect() as conn:
            result = conn.execute(text(sql), bind_params)
            row = result.fetchone()
        
        bound_cursor = row[0] if row is not None else None
        logger.debug(
            "Shard bound: start_cursor=%s, step=%s, bound_cursor=%s, table=%s",
            cursor, shard_step_rows, bound_cursor, _table_name
        )
        return bound_cursor
    
    def _validate_cursor(self, cursor: Tuple, pk_columns: List[str]) -> None:
        """Ensure cursor matches pk_columns in length and type."""
        if len(cursor) != len(pk_columns):
            raise ValueError(
                f"Cursor length ({len(cursor)}) != pk_columns length "
                f"({len(pk_columns)}): {pk_columns}"
            )
        
    def fetch_keys_in_shard(
            self,
            start_cursor: Optional[Tuple],
            end_cursor: Tuple,
            table_name: str,
            pk_columns: List[str],
            chunk_size: int,
            schema: str
    ) -> Tuple[List[Tuple], Optional[Tuple]]:
        """
        Fetch a chunk of primary keys inside one shard: (start_cursor, end_cursor].
        Return: (key_list, next_cursor)
        next_cursor = None means we have reached end_cursor (shard exhausted).

        :param start_cursor: previous chunk boundary, None = start of shard
        :param end_cursor: fixed right boundary of this shard, inclusive
        :param chunk_size: how many keys to fetch per call (e.g. 500)
        """
        if start_cursor is not None and len(start_cursor) != len(pk_columns):
            raise ValueError(
                f"start_cursor length mismatch, expect {len(pk_columns)}, got {len(start_cursor)}"
            )
        if len(end_cursor) != len(pk_columns):
            raise ValueError(
                f"end_cursor length mismatch, expect {len(pk_columns)}, got {len(end_cursor)}"
            )
        
        pk_col_str = ", ".join(pk_columns)
        order_by_str = ", ".join(pk_columns)
        table_ident = f"{schema}.{table_name}" if schema else table_name
        
        cond_parts = []
        bind_params: Dict[str, object] = {}
        
        if start_cursor is not None:
            param_names = [f":s{i}" for i in range(len(pk_columns))]
            cond_parts.append(f"({pk_col_str}) > ({','.join(param_names)})")
            for idx, val in enumerate(start_cursor):
                bind_params[f"s{idx}"] = val
        
        param_names_end = [f":e{i}" for i in range(len(pk_columns))]
        cond_parts.append(f"({pk_col_str}) <= ({','.join(param_names_end)})")
        for idx, val in enumerate(end_cursor):
            bind_params[f"e{idx}"] = val
        
        where_clause = "WHERE " + " AND ".join(cond_parts)
        bind_params["chunk_size"] = chunk_size
        
        sql_text = f"""
            SELECT {pk_col_str}
            FROM {table_ident}
            {where_clause}
            ORDER BY {order_by_str}
            LIMIT :chunk_size
        """.strip()
        
        with self.engine.connect() as conn:
            result = conn.execute(text(sql_text), bind_params)
            rows = [tuple(row) for row in result.fetchall()]
        
        if not rows:
            return [], None
        
        if len(rows) == chunk_size:
            next_cursor = rows[-1]
        else:
            next_cursor = None
        
        return rows, next_cursor
    
    def fetch_detail_by_keys(
            self,
            key_list: List[Tuple],
            table_name: str,
            pk_columns: List[str],
            select_columns: List[str],
            schema: str
    ) -> List[Optional[dict]]:
        """
        Fetch full detail rows by a batch of primary key tuples.
        Return list aligned with input key_list:
            matched -> row dict, missing -> None

        :param key_list: list of pk tuple, from fetch_keys_in_shard
        :param table_name: source table
        :param pk_columns: ordered primary key columns
        :param select_columns: columns to select for ELT
        :param schema: postgresql schema name
        :return: aligned list, same length as key_list
        """
        if not key_list:
            return []
        
        pk_count = len(pk_columns)
        for k in key_list:
            if len(k) != pk_count:
                raise ValueError(f"key tuple length mismatch, expect {pk_count}")
        
        table_ident = f"{schema}.{table_name}" if schema else table_name
        col_str = ", ".join(select_columns)
        pk_col_str = ", ".join(pk_columns)
        
        value_clauses = []
        bind_params: Dict[str, object] = {}
        for row_idx, key_tuple in enumerate(key_list):
            param_items = []
            for col_idx, val in enumerate(key_tuple):
                pname = f"k{row_idx}_{col_idx}"
                bind_params[pname] = val
                param_items.append(f":{pname}")
            value_clauses.append(f"({','.join(param_items)})")
        
        in_expr = ", ".join(value_clauses)
        sql_text = f"""
            SELECT {col_str}
            FROM {table_ident}
            WHERE ({pk_col_str}) IN ({in_expr})
        """.strip()
        
        with self.engine.connect() as conn:
            result = conn.execute(text(sql_text), bind_params)
            row_dicts = [dict(row._mapping) for row in result]
        
        pk_map: Dict[Tuple, dict] = {}
        for row in row_dicts:
            pk_tuple = tuple(row[col] for col in pk_columns)
            pk_map[pk_tuple] = row
        
        aligned_result: List[Optional[dict]] = []
        for key in key_list:
            aligned_result.append(pk_map.get(key, None))
        
        return aligned_result
    
    def insert_or_merge_all(
            self,
            table_name: str,
            pk_columns: Sequence[str],
            columns: Sequence[str],
            records: List[Dict[str, Any]],
            batch_size: int,
            schema: str
    ) -> Optional[List[Dict]]:
        """
        PostgreSQL batch upsert using INSERT ... ON CONFLICT.
        Important limitation: psycopg does not support batcherrors.
        Any error in a batch causes the whole batch to fail.
        Failure entry records the whole failed batch, not individual row.

        :param table_name: target table name
        :param pk_columns: primary key columns for conflict target
        :param columns: full column list to upsert
        :param records: list of row dict
        :param batch_size: batch chunk size
        :param schema: target postgresql schema
        :return: failure list if any batch failed, None otherwise
        """
        if not records:
            return None
        
        pk_list = list(pk_columns)
        col_list = list(columns)
        if not pk_list:
            raise ValueError("pk_columns cannot be empty for on-conflict upsert")
        if not col_list:
            raise ValueError("columns cannot be empty")
        
        table_ident = f"{schema}.{table_name}" if schema else table_name
        sql = self._build_upsert_sql(table_ident, col_list, pk_list)
        
        failures: List[Dict] = []
        
        with self.engine.connect() as conn:
            for i in range(0, len(records), batch_size):
                batch = records[i:i + batch_size]
                try:
                    conn.execute(text(sql), batch)
                    conn.commit()
                except Exception as batch_err:
                    conn.rollback()
                    failures.append({
                        "offset": i,
                        "batch_size": len(batch),
                        "code": getattr(batch_err, "pgcode", None),
                        "message": str(batch_err),
                        "batch": batch
                    })
                    
        return failures if failures else None


    @staticmethod
    def _build_upsert_sql(table_ident: str, columns: List[str], pk: List[str]) -> str:
        """
        Build PostgreSQL ON CONFLICT upsert statement for executemany.
        If all columns are primary key, use DO NOTHING instead of empty UPDATE SET.
        """
        col_names = ", ".join(columns)
        placeholders = ", ".join(f"%({c})s" for c in columns)
        conflict_target = ", ".join(pk)
    
        update_exprs = [f"{c} = EXCLUDED.{c}" for c in columns if c not in pk]
        if update_exprs:
            update_set = ",\n    ".join(update_exprs)
            action = f"""
    ON CONFLICT ({conflict_target}) DO UPDATE SET
        {update_set}
    """
        else:
            action = f"ON CONFLICT ({conflict_target}) DO NOTHING"
    
        return f"""
    INSERT INTO {table_ident} ({col_names})
    VALUES ({placeholders})
    {action}
    """.strip()