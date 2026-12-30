from typing import List, Optional, Tuple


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