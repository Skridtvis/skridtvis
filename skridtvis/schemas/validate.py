# SPDX-License-Identifier: Apache-2.0
"""A small JSON Schema validator, stdlib only, for the subset of draft 2020-12 the schemas beside it use: `type`
(one or a list), `properties`, `required`, `additionalProperties` (a schema or false), `items`, `enum`, `const`,
`minimum`, `minLength`, `minItems`, `maxItems`, `pattern`, `$ref` to `#/$defs/...`. A keyword outside that subset is
refused rather than ignored, so a schema cannot claim more than is checked.

    python3 -m skridtvis.schemas.validate SCHEMA.json FILE.json
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KNOWN = {"$schema", "$id", "title", "description", "$defs", "type", "properties", "required",
         "additionalProperties", "items", "enum", "const", "minimum", "minLength", "minItems", "maxItems",
         "pattern", "$ref"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


def _is(v, t):
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return isinstance(v, TYPES[t])


def errors(value, schema, root=None, path="$"):
    """[message] for `value` against `schema` (empty when it validates)."""
    root = root if root is not None else schema
    unknown = set(schema) - KNOWN
    if unknown:
        raise ValueError(f"schema keyword(s) outside the supported subset: {sorted(unknown)}")
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            raise ValueError(f"unsupported $ref {ref}")
        return errors(value, root["$defs"][ref[len("#/$defs/"):]], root, path)
    out = []
    if "type" in schema:
        ts = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is(value, t) for t in ts):
            return [f"{path}: {type(value).__name__} is not {' or '.join(ts)}"]
    if "const" in schema and value != schema["const"]:
        out.append(f"{path}: not {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path}: {value!r} not one of {schema['enum']}")
    if "minimum" in schema and _is(value, "number") and value < schema["minimum"]:
        out.append(f"{path}: {value} below {schema['minimum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            out.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append(f"{path}: does not match {schema['pattern']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            out.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            out.append(f"{path}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, v in enumerate(value):
                out += errors(v, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        for k in schema.get("required", ()):
            if k not in value:
                out.append(f"{path}: `{k}` is required")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for k, v in value.items():
            if k in props:
                out += errors(v, props[k], root, f"{path}.{k}")
            elif extra is False:
                out.append(f"{path}: `{k}` is not allowed")
            elif isinstance(extra, dict):
                out += errors(v, extra, root, f"{path}.{k}")
    return out


def main(argv):
    if len(argv) != 2:
        print("usage: python3 -m skridtvis.schemas.validate SCHEMA.json FILE.json", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as f:
        schema = json.load(f)
    with open(argv[1], encoding="utf-8") as f:
        value = json.load(f)
    errs = errors(value, schema)
    for e in errs[:50]:
        print(e)
    print("valid" if not errs else f"{len(errs)} error(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
