import logging
from typing import Dict, Any
from typing import Sequence, List, Optional, Tuple

from sqlalchemy import Engine, text
from .batch_storage_spi import BatchStorageSPI


logger = logging.getLogger("storage-oracle-batch")


class StorageOracleBatch(BatchStorageSPI):
    def __init__(
            self,
            engine: Engine
    ):
        """
        :param engine: sqlalchemy engine instance
        :param table_name: target table name
        :param pk_columns: primary key column list, support composite key
        :param shard_step_rows: expected row count for each logical shard
        """
        self.engine = engine
    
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
        """
        Sample primary keys to get next shard split point for ONE single shard step.
        Shard range semantic: (prev_split, current_split].
        Apply additional business filter if provided; shard split is computed within the filtered subset.
        :param cursor: previous split point tuple; None means start from first record.
        :param filter_expr: extra filter condition (e.g. "status = :status AND create_time >= :start_t")
        :param filter_params: named bind params for filter_expr
        :return: next split‑point tuple, return None if reach end of filtered subset.
        """
        
        # validate input
        if cursor is not None and len(cursor) != len(pk_columns):
            raise ValueError(f"cursor length mismatch, expect {len(pk_columns)}")
        
        pk_col_str = ", ".join(pk_columns)
        order_by_str = ", ".join(pk_columns)
        step = shard_step_rows
        
        # build table identifier
        table_ident = f"{schema}.{table_name}" if schema else table_name
        
        pk_where, pk_bind = build_composite_pk_lex_where(pk_columns, cursor)
        
        where_parts = []
        bind_params = {}
        
        if filter_expr:
            where_parts.append(filter_expr)
            if filter_params:
                bind_params.update(filter_params)
        
        if pk_where:
            where_parts.append(pk_where)
            bind_params.update(pk_bind)
        
        if where_parts:
            where_clause = "WHERE " + " AND ".join(where_parts)
        else:
            where_clause = ""
        
        sql_text = f"""
                SELECT {pk_col_str}
                FROM {table_ident}
                {where_clause}
                ORDER BY {order_by_str}
                FETCH FIRST :step ROWS ONLY
            """.strip()
        
        bind_params["step"] = step
        
        with self.engine.connect() as conn:
            result = conn.execute(text(sql_text), bind_params)
            rows = result.fetchall()
        
        if rows:
            split_tuple = tuple(rows[-1])
            return split_tuple
        else:
            # No matched row, reach end of table
            return None
        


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
        """
        Fetch a chunk of primary keys inside one shard: (start_cursor, end_cursor].
        Additional business filter is applied together with pk range condition.
        Return: (key_list, next_cursor)
        next_cursor = None means we have reached end_cursor (shard exhausted).

        :param start_cursor: previous chunk boundary, None = start of shard
        :param end_cursor: fixed right boundary of this shard (exclusive upper bound)
        :param chunk_size: how many keys to fetch per call (e.g. 500)
        :param filter_expr: extra filter condition fragment, no WHERE keyword
        :param filter_params: bind parameters for filter_expr
        """
        if start_cursor is not None and len(start_cursor) != len(pk_columns):
            raise ValueError(f"start_cursor length mismatch, expect {len(pk_columns)}")
        if len(end_cursor) != len(pk_columns):
            raise ValueError(f"end_cursor length mismatch, expect {len(pk_columns)}")
        
        pk_col_str = ", ".join(pk_columns)
        order_by_str = ", ".join(pk_columns)
        table_ident = f"{schema}.{table_name}" if schema else table_name
        
        cond_exprs = []
        bind_params = {}
        
        # business filter
        if filter_expr:
            cond_exprs.append(filter_expr)
            if filter_params:
                bind_params.update(filter_params)
                
        # lower bound: > start_cursor
        if start_cursor is not None:
            gt_expr, gt_bind = _build_composite_pk_lex_gt_expr(pk_columns, start_cursor)
            cond_exprs.append(gt_expr)
            bind_params.update(gt_bind)
            
        # upper bound: <= end_cursor
        le_expr, le_bind = _build_composite_pk_lex_le_expr(pk_columns, end_cursor)
        cond_exprs.append(le_expr)
        bind_params.update(le_bind)
        
        where_clause = "WHERE " + " AND ".join(cond_exprs)
        
        sql_text = f"""
                SELECT {pk_col_str}
                FROM (
                    SELECT {pk_col_str}, ROWNUM AS rn
                    FROM (
                        SELECT {pk_col_str}
                        FROM {table_ident}
                        {where_clause}
                        ORDER BY {order_by_str}
                    ) t
                )
                WHERE rn <= :chunk_size
            """.strip()
        bind_params["chunk_size"] = chunk_size
        
        with self.engine.connect() as conn:
            result = conn.execute(text(sql_text), bind_params)
            rows = [tuple(row) for row in result.fetchall()]
        
        if not rows:
            return [], None
        
        # if we got exactly chunk_size, there may be more in this shard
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
    ) -> List[Optional[Dict]]:
        """
        Fetch full detail rows by a batch of primary key tuples.
        Return list aligned with input key_list:
            matched -> row dict, missing -> None

        :param key_list: list of pk tuple, from fetch_keys_in_shard
        :param table_name: source table
        :param pk_columns: ordered primary key columns
        :param select_columns: columns to select for ELT
        :param schema: oracle schema name
        :return: aligned list, same length as key_list
        """
        if not key_list:
            return []
        
        pk_count = len(pk_columns)
        for k in key_list:
            if len(k) != pk_count:
                raise ValueError(f"key tuple length mismatch, expect {pk_count}")
        
        if len(key_list) > 1000:
            raise ValueError("key list too large, Oracle tuple IN limit (1000) exceeded")
        
        table_ident = f"{schema}.{table_name}" if schema else table_name
        col_str = ", ".join(select_columns) if select_columns else "*"
        pk_col_str = ", ".join(pk_columns)
        
        value_clauses = []
        bind_params = {}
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
            
        # build lookup map: pk_tuple -> row
        pk_map: Dict[Tuple, dict] = {}
        for row in row_dicts:
            pk_tuple = tuple(row[col] for col in pk_columns)
            pk_map[pk_tuple] = row
        
        # align result strictly to input order
        aligned_result: List[Optional[dict]] = []
        for key in key_list:
            lookup_key = tuple(key)
            aligned_result.append(pk_map.get(lookup_key, None))
        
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
        Write a batch of records to Oracle using MERGE + executemany.
        - Batch-level Oracle error: raise exception
        - Row-level error: captured and returned as failure list
        - Return None if all succeeded; return failure list if any row failed.

        :param table_name: target table name
        :param pk_columns: primary key columns for merge match condition
        :param columns: full column list to merge
        :param records: list of row dict
        :param schema: target oracle schema
        :return: failure list if any row failed, None otherwise
        """
        
        if not records:
            return None
        
        pk_list = list(pk_columns)
        col_list = list(columns)
        if not pk_list:
            raise ValueError("pk_columns cannot be empty for merge")
        if not col_list:
            raise ValueError("columns cannot be empty")
        
        table_ident = f"{schema}.{table_name}" if schema else table_name
        sql = self._build_merge_sql(table_ident, col_list, pk_list)
        
        failures: List[Dict] = []
        
        with self.engine.connect() as conn:
            for i in range(0, len(records), batch_size):
                batch = records[i:i + batch_size]
                try:
                    conn.execute(text(sql), batch)
                    conn.commit()
                except Exception as e:
                    conn.rollback()
                    failures.append({
                        "offset": i,
                        "batch_size": len(batch),
                        "code": getattr(e, "code", None),
                        "message": str(e),
                        "batch": batch
                    })
                    logger.exception("batch insert failed", extra={"failures": failures})
        return failures if failures else None
    
    @staticmethod
    def _build_merge_sql(table_ident: str, columns: List[str], pk: List[str]) -> str:
        """
        Build Oracle MERGE statement for executemany batch upsert.
        """
        on_clause = " AND ".join(f"t.{c} = s.{c}" for c in pk)
        
        update_exprs = [f"t.{c} = s.{c}" for c in columns if c not in pk]
        if update_exprs:
            update_set = ",\n    ".join(update_exprs)
            update_part = f"""
    WHEN MATCHED THEN
        UPDATE SET
            {update_set}
    """
        else:
            # all columns are primary key: no update needed
            update_part = ""
        
        insert_cols = ", ".join(columns)
        insert_vals = ", ".join(f"s.{c}" for c in columns)
        select_bind = ", ".join(f":{c} AS {c}" for c in columns)
        
        return f"""
    MERGE /*+ INDEX(t ({','.join(pk)})) */
    INTO {table_ident} t
    USING (
        SELECT {select_bind}
        FROM dual
    ) s
    ON ({on_clause})
    {update_part}
    WHEN NOT MATCHED THEN
        INSERT ({insert_cols})
        VALUES ({insert_vals})
    """.strip()


def build_composite_pk_lex_where(pk_columns: List[str], cursor: Optional[Tuple]) -> Tuple[str, dict]:
    """
    Build lexicographical comparison condition for composite primary key:
    (col1, col2, col3) > (val1, val2, val3), Oracle-safe, avoid ORA-01796.
    Return: (where_clause, bind_params)
    where_clause is empty string if cursor is None.
    """
    if cursor is None:
        return "", {}
    
    expr, bind = _build_composite_pk_lex_gt_expr(pk_columns, cursor)
    return expr, bind


def _build_composite_pk_lex_gt_expr(pk_columns: List[str], cursor: Tuple) -> Tuple[str, dict]:
    """
    Build expression: (col1,col2,...) > (v1,v2,...), no WHERE prefix.
    """
    if len(cursor) != len(pk_columns):
        raise ValueError(f"cursor length mismatch, expect {len(pk_columns)}")

    cond_parts = []
    bind_params = {}

    for i in range(len(pk_columns)):
        eq_cols = pk_columns[:i]
        comp_col = pk_columns[i]
        eq_cond = " AND ".join(f"{c} = :gt_{i}_{c}" for c in eq_cols)
        comp_cond = f"{comp_col} > :gt_{i}_{comp_col}"

        if eq_cond:
            cond_parts.append(f"({eq_cond} AND {comp_cond})")
        else:
            cond_parts.append(comp_cond)

        for c in pk_columns[:i + 1]:
            bind_params[f"gt_{i}_{c}"] = cursor[pk_columns.index(c)]

    return "(" + " OR ".join(cond_parts) + ")", bind_params


def _build_composite_pk_lex_le_expr(pk_columns: List[str], cursor: Tuple) -> Tuple[str, dict]:
    """
    Build expression: (col1,col2,...) <= (v1,v2,...), no WHERE prefix.
    """
    if len(cursor) != len(pk_columns):
        raise ValueError(f"cursor length mismatch, expect {len(pk_columns)}")

    cond_parts = []
    bind_params = {}

    for i in range(len(pk_columns)):
        eq_cols = pk_columns[:i]
        comp_col = pk_columns[i]
        eq_cond = " AND ".join(f"{c} = :le_{i}_{c}" for c in eq_cols)
        comp_cond = f"{comp_col} < :le_{i}_{comp_col}"

        if eq_cond:
            cond_parts.append(f"({eq_cond} AND {comp_cond})")
        else:
            cond_parts.append(comp_cond)

        for c in pk_columns[:i + 1]:
            bind_params[f"le_{i}_{c}"] = cursor[pk_columns.index(c)]

    # full equal case
    all_eq = " AND ".join(f"{c} = :le_eq_{c}" for c in pk_columns)
    cond_parts.append(f"({all_eq})")
    for c in pk_columns:
        bind_params[f"le_eq_{c}"] = cursor[pk_columns.index(c)]

    return "(" + " OR ".join(cond_parts) + ")", bind_params