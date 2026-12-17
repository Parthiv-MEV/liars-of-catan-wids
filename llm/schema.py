"""Describing the JSON you want back from a model."""

from __future__ import annotations

import json
import re
import types
import typing

import jsonschema

_SIMPLE = {bool: "boolean", int: "integer", float: "number", str: "string"}


def to_schema(fields) -> dict:
    """Turn a short description into a JSON schema.

    ==============================  ==========================================
    ``str``, ``int``, ``bool``...   a value of that type
    ``["accept", "reject"]``        one of these values
    ``{"a": int, "b": str}``        an object with exactly these fields
    ``list[int]``                   a list
    ``[{"a": int}]``                a list of objects
    ``str | None``                  may also be null
    ==============================  ==========================================

    A dict that already is a JSON schema (it has a ``"type"`` text) is returned unchanged.
    """
    if isinstance(fields, dict):
        if isinstance(fields.get("type"), str):
            return fields
        return {
            "type": "object",
            "properties": {name: to_schema(value) for name, value in fields.items()},
            "required": list(fields),
            "additionalProperties": False,
        }
    if isinstance(fields, (list, tuple)):
        if len(fields) == 1 and isinstance(fields[0], dict):
            return {"type": "array", "items": to_schema(fields[0])}
        return {"enum": list(fields)}
    if fields in _SIMPLE:
        return {"type": _SIMPLE[fields]}
    if typing.get_origin(fields) is list:
        return {"type": "array", "items": to_schema(typing.get_args(fields)[0])}
    if isinstance(fields, types.UnionType):
        return {"anyOf": [{"type": "null"} if a is type(None) else to_schema(a) for a in typing.get_args(fields)]}
    raise ValueError(f"can't turn {fields!r} into a JSON schema; see llm/schema.py for what works")


def parse_json(text: str, schema: dict) -> dict:
    """Read a JSON reply and check it. Accepts code fences and text around the JSON.

    Raises:
        ValueError: if it isn't valid. The message says what is wrong, so that the model can fix it.
    """
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError as e:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("there is no JSON object in the reply") from None
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            raise ValueError(f"the JSON is broken: {e}") from None
    try:
        jsonschema.validate(value, schema)
    except jsonschema.ValidationError as e:
        where = ".".join(str(p) for p in e.absolute_path)
        raise ValueError(f"{where + ': ' if where else ''}{e.message}") from None
    return value
