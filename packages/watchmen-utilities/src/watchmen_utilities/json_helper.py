from json import dumps, JSONEncoder, loads
from typing import Any, Type, Optional

from watchmen_utilities.datetime_helper import DateTimeEncoder


DEFAULT_JSON_CONFIG = {
    "cls": DateTimeEncoder,
    "ensure_ascii": False,
    "indent": None,
    "sort_keys": False
}

def serialize_to_json(
        o: Any,
        cls: Optional[Type[JSONEncoder]] = None,
        ensure_ascii: Optional[bool] = None,
        ** kwargs) -> str:
    config = {
        **DEFAULT_JSON_CONFIG,
        "cls": cls if cls is not None else DEFAULT_JSON_CONFIG["cls"],
        "ensure_ascii": ensure_ascii if ensure_ascii is not None else DEFAULT_JSON_CONFIG["ensure_ascii"],
        **kwargs
    }
    config = {k: v for k, v in config.items() if v is not None}
    return dumps(o, **config)


def deserialize_from_json(
    s: Optional[str],
    object_hook: Optional[Any] = None,
    parse_float: Optional[Any] = None,
    parse_int: Optional[Any] = None,
    parse_constant: Optional[Any] = None,
    object_pairs_hook: Optional[Any] = None
) -> Any:
    """
    Deserialize json string back to python object.
    Returns None if input string is None or empty.
    """
    if s is None or s.strip() == "":
        return None
    return loads(
        s,
        object_hook=object_hook,
        parse_float=parse_float,
        parse_int=parse_int,
        parse_constant=parse_constant,
        object_pairs_hook=object_pairs_hook
    )