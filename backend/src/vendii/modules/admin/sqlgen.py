"""SQL for the generic admin resources. Pure: returns (sql, params).

Identifiers come only from the registry (constants in code) and are double-quoted; every value
is a bind parameter. Casts are explicit so asyncpg infers the right parameter types.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from vendii.modules.admin.model import Field, Resource

POSTGIS = True  # tests on vanilla Postgres switch this off (geography columns are shimmed)
MAX_PAGE = 200
COUNT_CAP = 100_000


def q(ident: str) -> str:
    if not ident.replace("_", "").isalnum():
        raise ValueError(f"bad identifier {ident!r}")
    return f'"{ident}"'


def table(res: Resource) -> str:
    schema, name = res.table.split(".")
    return f"{q(schema)}.{q(name)}"


def select_expr(f: Field) -> str:
    col = f"t.{q(f.name)}"
    if f.kind in {"ltree", "range"}:
        return f"{col}::text AS {q(f.name)}"
    if f.kind == "point":
        if not POSTGIS:
            return f"NULL::json AS {q(f.name)}"
        return (f"CASE WHEN {col} IS NULL THEN NULL ELSE json_build_object("
                f"'lat', ST_Y({col}::geometry), 'lng', ST_X({col}::geometry)) END AS {q(f.name)}")
    return col


def columns(res: Resource, *, detail: bool) -> str:
    return ", ".join(select_expr(f) for f in res.fields if detail or not f.detail_only)


def value_expr(f: Field, p: str) -> str:
    k = f.kind
    if k in {"i18n", "json"}:
        return f"CAST(:{p} AS jsonb)"
    if k == "tags":
        return f"CAST(:{p} AS text[])"
    if k == "refs":
        return f"CAST(:{p} AS {'text' if f.ref_text else 'uuid'}[])"
    if k == "ltree":
        return f"CAST(:{p} AS ltree)"
    if k == "range":
        return f"CAST(:{p} AS {f.cast or 'tstzrange'})"
    if k == "uuid" or (k == "ref" and not f.ref_text):
        return f"CAST(:{p} AS uuid)"
    if k == "point":
        if not POSTGIS:
            return "NULL"
        lat, lng = f"CAST(:{p}_lat AS double precision)", f"CAST(:{p}_lng AS double precision)"
        return f"CASE WHEN {lat} IS NULL THEN NULL ELSE ST_SetSRID(ST_MakePoint({lng}, {lat}), 4326)::geography END"
    if k == "number":
        return f"CAST(:{p} AS numeric)"
    if k in {"int", "money"}:
        return f"CAST(:{p} AS bigint)"
    if k == "bool":
        return f"CAST(:{p} AS boolean)"
    if k == "date":
        return f"CAST(:{p} AS date)"
    if k == "datetime":
        return f"CAST(:{p} AS timestamptz)"
    return f"CAST(:{p} AS text)"


def bind(f: Field, p: str, value: Any, params: dict[str, Any]) -> None:
    if f.kind in {"i18n", "json"}:
        params[p] = None if value is None else json.dumps(value, ensure_ascii=False)
    elif f.kind == "point":
        params[f"{p}_lat"] = None if value is None else value["lat"]
        params[f"{p}_lng"] = None if value is None else value["lng"]
    elif f.kind in {"uuid", "ref"} and value is not None and not f.ref_text:
        params[p] = str(value)
    elif f.kind == "refs" and value is not None and not f.ref_text:
        params[p] = [str(v) for v in value]
    else:
        params[p] = value


def pk_where(res: Resource, key: Sequence[Any], params: dict[str, Any]) -> str:
    parts = []
    for i, (name, value) in enumerate(zip(res.pk, key, strict=True)):
        f = res.field(name)
        bind(f, f"k{i}", value, params)
        parts.append(f"t.{q(name)} = {value_expr(f, f'k{i}')}")
    return " AND ".join(parts)


@dataclass(frozen=True)
class ListQuery:
    q: str | None = None
    filters: Mapping[str, Any] | None = None   # already coerced values
    sort: str | None = None
    page: int = 1
    page_size: int = 50
    include_deleted: bool = False
    scope: Sequence[str] | None = None   # country codes a scoped staff member may see (None = all)


def build_list(res: Resource, lq: ListQuery) -> tuple[str, str, dict[str, Any]]:
    params: dict[str, Any] = {}
    where = ["true"]
    if res.hide_deleted and not lq.include_deleted:
        where.append(f"t.{q(res.hide_deleted)} IS NULL")
    if lq.scope is not None and res.country_column:
        params["scope"] = list(lq.scope)
        col = f"t.{q(res.country_column)}"
        where.append(f"({col} IS NULL OR {col}::text = ANY(CAST(:scope AS text[])))")
    if lq.q and lq.q.strip():
        text = lq.q.strip()[:120].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params["q"] = f"%{text}%"
        ors = [f"t.{q(f.name)}::text ILIKE :q" for f in res.fields if f.search]
        if not ors:  # nothing marked searchable: match the visible text-like columns and the key
            text_kinds = {"text", "textarea", "char", "enum", "ltree", "i18n", "uuid", "ref", "tags"}
            names = dict.fromkeys([*(f.name for f in res.fields if f.list and f.kind in text_kinds), *res.pk])
            ors = [f"t.{q(n)}::text ILIKE :q" for n in names]
        where.append("(" + " OR ".join(ors) + ")")
    for i, (name, value) in enumerate(sorted((lq.filters or {}).items())):
        try:
            f = res.field(name)
        except KeyError as exc:
            raise ValueError(f"{name} is not filterable") from exc
        if not f.filter:
            raise ValueError(f"{name} is not filterable")
        if value is None:
            where.append(f"t.{q(name)} IS NULL")
            continue
        if f.kind == "tags":
            params[f"f{i}"] = [value] if isinstance(value, str) else value
            where.append(f"t.{q(name)} && CAST(:f{i} AS text[])")
            continue
        bind(f, f"f{i}", value, params)
        where.append(f"t.{q(name)} = {value_expr(f, f'f{i}')}")
    sort = lq.sort or res.default_sort
    desc = sort.startswith("-")
    try:
        sort_field = res.field(sort.lstrip("-"))
    except KeyError as exc:
        raise ValueError(f"cannot sort by {sort.lstrip('-')}") from exc
    if not (sort_field.sort or sort == res.default_sort):
        raise ValueError(f"cannot sort by {sort_field.name}")
    order = f"t.{q(sort_field.name)} {'DESC' if desc else 'ASC'} NULLS LAST, " + ", ".join(
        f"t.{q(n)} ASC" for n in res.pk)
    size = max(1, min(lq.page_size, MAX_PAGE))
    page = max(1, lq.page)
    params["limit"], params["offset"] = size, (page - 1) * size
    where_sql = " AND ".join(where)
    sql = (f"SELECT {columns(res, detail=False)} FROM {table(res)} t WHERE {where_sql} "
           f"ORDER BY {order} LIMIT :limit OFFSET :offset")
    count_sql = f"SELECT count(*) FROM (SELECT 1 FROM {table(res)} t WHERE {where_sql} LIMIT {COUNT_CAP + 1}) c"
    return sql, count_sql, params


def build_get(res: Resource, key: Sequence[Any]) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {}
    return f"SELECT {columns(res, detail=True)} FROM {table(res)} t WHERE {pk_where(res, key, params)}", params


def _returning(res: Resource) -> str:
    return ", ".join(q(n) for n in res.pk)


def build_insert(res: Resource, data: Mapping[str, Any], system: Mapping[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {}
    cols, vals = [], []
    for i, (name, value) in enumerate([*data.items(), *(system or {}).items()]):
        f = res.field(name)
        bind(f, f"v{i}", value, params)
        cols.append(q(name))
        vals.append(value_expr(f, f"v{i}"))
    if not cols:
        return f"INSERT INTO {table(res)} DEFAULT VALUES RETURNING {_returning(res)}", params
    return (f"INSERT INTO {table(res)} ({', '.join(cols)}) VALUES ({', '.join(vals)}) RETURNING {_returning(res)}",
            params)


def build_update(res: Resource, key: Sequence[Any], data: Mapping[str, Any],
                 system: Mapping[str, Any] | None = None) -> tuple[str, dict[str, Any]] | None:
    params: dict[str, Any] = {}
    sets = []
    for i, (name, value) in enumerate([*data.items(), *(system or {}).items()]):
        f = res.field(name)
        bind(f, f"v{i}", value, params)
        sets.append(f"{q(name)} = {value_expr(f, f'v{i}')}")
    if not sets:
        return None
    where = pk_where(res, key, params)
    return f"UPDATE {table(res)} t SET {', '.join(sets)} WHERE {where} RETURNING {_returning(res)}", params


SOFT_DELETE_SQL = {"now()", "false", "true"}


def build_delete(res: Resource, key: Sequence[Any]) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {}
    where = pk_where(res, key, params)
    if res.soft_delete:
        sets = []
        for col, expr in res.soft_delete.items():
            if expr not in SOFT_DELETE_SQL and not (expr.startswith("'") and expr.endswith("'") and expr[1:-1].isalnum()):
                raise ValueError(f"unsafe soft-delete expression {expr!r}")
            sets.append(f"{q(col)} = {expr}")
        return f"UPDATE {table(res)} t SET {', '.join(sets)} WHERE {where} RETURNING {_returning(res)}", params
    return f"DELETE FROM {table(res)} t WHERE {where} RETURNING {_returning(res)}", params


def build_lookup(res: Resource, text: str | None, ids: Sequence[Any] | None, limit: int = 20,
                 scope: Sequence[str] | None = None) -> tuple[str, dict[str, Any]]:
    if len(res.pk) != 1:
        raise ValueError("lookup needs a single-column key")
    pk = res.field(res.pk[0])
    label = res.label_sql or f"t.{q(pk.name)}::text"
    params: dict[str, Any] = {"limit": min(max(limit, 1), 50)}
    where = ["true"]
    if res.hide_deleted:
        where.append(f"t.{q(res.hide_deleted)} IS NULL")
    if scope is not None and res.country_column:
        params["scope"] = list(scope)
        col = f"t.{q(res.country_column)}"
        where.append(f"({col} IS NULL OR {col}::text = ANY(CAST(:scope AS text[])))")
    if ids:
        params["ids"] = [str(i) for i in ids][:200]
        where.append(f"t.{q(pk.name)}::text = ANY(CAST(:ids AS text[]))")
        params["limit"] = len(params["ids"])
    elif text and text.strip():
        params["q"] = "%" + text.strip()[:80].replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(f"(({label}) ILIKE :q OR t.{q(pk.name)}::text ILIKE :q)")
    sql = (f"SELECT t.{q(pk.name)}::text AS value, ({label}) AS label FROM {table(res)} t "
           f"WHERE {' AND '.join(where)} ORDER BY 2 LIMIT :limit")
    return sql, params
