"""Generic JSON codec for the domain's dataclasses, driven by their type hints.

The domain stays free of serialisation concerns (no pydantic, no ``to_dict``);
persistence round-trips entities with this one module. Supports nested dataclasses,
enums, datetimes, numpy arrays (``NDArray[dtype]``), tuples, lists, dicts, optionals
and unions of dataclasses discriminated by a ``kind`` field.
"""

from __future__ import annotations

import dataclasses
import types
import typing
from datetime import datetime
from enum import Enum
from functools import cache
from typing import Any, Literal, Union, get_args, get_origin

import numpy as np
from numpy.typing import NDArray


def encode(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if np.isfinite(value) else None
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, np.ndarray):
        return np.where(np.isfinite(value), value, 0).tolist() if value.dtype.kind == "f" else value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [encode(v) for v in value]
    raise TypeError(f"cannot encode {type(value).__name__}")


@cache
def _hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def decode(tp: Any, data: Any) -> Any:
    if tp is Any:
        return data
    origin = get_origin(tp)
    if origin in (Union, types.UnionType):
        return _decode_union(get_args(tp), data)
    if data is None:
        return None
    if origin is Literal:
        return data
    if origin is NDArray:  # numpy >= 2.2: NDArray is a PEP 695 alias, NDArray[T] keeps T as its arg
        return np.asarray(data, dtype=get_args(tp)[0])
    if origin is np.ndarray:
        dtype_arg = get_args(tp)[1]
        scalar = get_args(dtype_arg)[0] if get_args(dtype_arg) else np.float64
        return np.asarray(data, dtype=scalar)
    if origin is tuple:
        args = get_args(tp)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(decode(args[0], v) for v in data)
        return tuple(decode(a, v) for a, v in zip(args, data, strict=True))
    if origin is list:
        (arg,) = get_args(tp)
        return [decode(arg, v) for v in data]
    if origin is dict:
        _, val = get_args(tp)
        return {k: decode(val, v) for k, v in data.items()}
    if isinstance(tp, type):
        if issubclass(tp, Enum):
            return tp(data)
        if tp is datetime:
            return datetime.fromisoformat(data)
        if dataclasses.is_dataclass(tp):
            hints = _hints(tp)
            kwargs = {f.name: decode(hints[f.name], data[f.name]) for f in dataclasses.fields(tp) if f.name in data}
            return tp(**kwargs)
        if tp is float:
            return float(data)
        if tp in (int, str, bool):
            return tp(data)
    return data


def _decode_union(options: tuple[Any, ...], data: Any) -> Any:
    if data is None:
        if type(None) in options:
            return None
        raise ValueError("None for a non-optional value")
    candidates = [o for o in options if o is not type(None)]
    if isinstance(data, dict) and "kind" in data:
        for o in candidates:
            if dataclasses.is_dataclass(o):
                kind_field = next((f for f in dataclasses.fields(o) if f.name == "kind"), None)
                if kind_field is not None and kind_field.default == data["kind"]:
                    return decode(o, data)
    if len(candidates) == 1:
        return decode(candidates[0], data)
    errors: list[str] = []
    for o in candidates:
        try:
            return decode(o, data)
        except (TypeError, ValueError, KeyError) as exc:
            errors.append(f"{o}: {exc}")
    raise ValueError(f"no union member matched: {errors}")
