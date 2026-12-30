from datetime import datetime
from decimal import Decimal
from typing import List, Tuple, Dict, Any, Optional
from watchmen_collector_batch.model import FilterDef

def parse_filter_defs(filter_defs: List[FilterDef]) -> Tuple[Optional[str], Dict[str, Any]]:
    """
    Parse list of FilterDef into sql filter expression and bind parameters.
    All conditions are combined with AND.
    Supported type: str, int, decimal, bool, datetime
    Return: (filter_expr, filter_params)
    """
    expr_parts: List[str] = []
    params: Dict[str, Any] = {}
    
    type_converters = {
        "str": lambda v: str(v),
        "int": lambda v: int(v),
        "decimal": lambda v: Decimal(v),
        "bool": lambda v: bool(v),
        "datetime": lambda v: datetime.fromisoformat(v),
    }
    
    for idx, item in enumerate(filter_defs):
        # skip incomplete filter
        if not item.field or not item.op or item.value is None:
            continue
        
        field = item.field
        op = item.op
        raw_val = item.value
        val_type = item.type or "str"
        
        param_name = f"p_{idx}"
        converter = type_converters.get(val_type, lambda v: str(v))
        real_val = converter(raw_val)
        
        expr_parts.append(f"{field} {op} :{param_name}")
        params[param_name] = real_val
    
    if not expr_parts:
        return None, {}
    
    filter_expr = " AND ".join(expr_parts)
    return filter_expr, params