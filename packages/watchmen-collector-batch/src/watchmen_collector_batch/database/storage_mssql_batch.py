import logging
from typing import Dict, Any, Sequence, List, Optional, Tuple

from sqlalchemy import Engine, text
from .batch_storage_spi import BatchStorageSPI
from .where import build_composite_pk_lex_where, _build_composite_pk_lex_gt_expr, _build_composite_pk_lex_le_expr

logger = logging.getLogger("storage-mssql-batch")


class StorageMssqlBatch(BatchStorageSPI):
    def __init__(self, engine: Engine):
        """
        :param engine: sqlalchemy engine instance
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
        :param filter_expr: extra filter condition fragment, no WHERE keyword
        :param filter_params: named bind params for filter_expr
        :return: next split‑point tuple, return None if reach end of filtered subset.
        """
        if cursor is not None and len(cursor) != len(pk_columns):
            raise ValueError(f"cursor length mismatch, expect {len(pk_columns)}")

        pk_col_str = ", ".join(pk_columns)
        order_by_str = ", ".join(pk_columns)
        step = shard_step_rows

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

        where_clause = "WHERE " + " AND ".join(where_parts) if where_parts else ""
        bind_params["step"] = step

        sql_text = f"""
            SELECT {pk_col_str}
            FROM {table_ident}
            {where_clause}
            ORDER BY {order_by_str}
            OFFSET 0 ROWS FETCH NEXT :step ROWS ONLY
        """.strip()

        with self.engine.connect() as conn:
            result = conn.execute(text(sql_text), bind_params)
            rows = result.fetchall()

        if rows:
            return tuple(rows[-1])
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
        :param end_cursor: fixed right boundary of this shard, inclusive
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

        if filter_expr:
            cond_exprs.append(filter_expr)
            if filter_params:
                bind_params.update(filter_params)

        if start_cursor is not None:
            gt_expr, gt_bind = _build_composite_pk_lex_gt_expr(pk_columns, start_cursor)
            cond_exprs.append(gt_expr)
            bind_params.update(gt_bind)

        le_expr, le_bind = _build_composite_pk_lex_le_expr(pk_columns, end_cursor)
        cond_exprs.append(le_expr)
        bind_params.update(le_bind)

        where_clause = "WHERE " + " AND ".join(cond_exprs)
        bind_params["chunk_size"] = chunk_size

        sql_text = f"""
            SELECT {pk_col_str}
            FROM {table_ident}
            {where_clause}
            ORDER BY {order_by_str}
            OFFSET 0 ROWS FETCH NEXT :chunk_size ROWS ONLY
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
    ) -> List[Optional[Dict]]:
        """
        Fetch full detail rows by a batch of primary key tuples.
        Return list aligned with input key_list:
            matched -> row dict, missing -> None
        """
        if not key_list:
            return []

        pk_count = len(pk_columns)
        for k in key_list:
            if len(k) != pk_count:
                raise ValueError(f"key tuple length mismatch, expect {pk_count}")

        # MSSQL IN list practical limit, adjust if your environment differs
        if len(key_list) > 1000:
            raise ValueError("key list too large, exceed IN list limit")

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

        pk_map: Dict[Tuple, dict] = {}
        for row in row_dicts:
            pk_tuple = tuple(row[col] for col in pk_columns)
            pk_map[pk_tuple] = row

        aligned_result: List[Optional[dict]] = []
        for key in key_list:
            aligned_result.append(pk_map.get(tuple(key), None))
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
        Write batch upsert using MSSQL MERGE.
        Return None if all succeeded; return failure list if any batch failed.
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
        Build MSSQL MERGE statement for batch upsert.
        """
        on_clause = " AND ".join(f"t.{c} = s.{c}" for c in pk)
        update_exprs = [f"t.{c} = s.{c}" for c in columns if c not in pk]

        if update_exprs:
            update_set = ",\n    ".join(update_exprs)
            update_part = f"""
        WHEN MATCHED THEN
            UPDATE SET {update_set}
            """
        else:
            update_part = ""

        insert_cols = ", ".join(columns)
        insert_vals = ", ".join(f"s.{c}" for c in columns)
        select_bind = ", ".join(f":{c} AS {c}" for c in columns)

        return f"""
        MERGE INTO {table_ident} t
        USING (
            SELECT {select_bind}
        ) s
        ON ({on_clause})
        {update_part}
        WHEN NOT MATCHED THEN
            INSERT ({insert_cols})
            VALUES ({insert_vals});
        """.strip()
