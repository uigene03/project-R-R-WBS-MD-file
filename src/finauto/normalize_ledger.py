from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from .db import connect_db, ensure_ledger_stage_table
from .evidence import file_sha256
from .simple_yaml import parse_yaml_like
from .settings import AppSettings

try:
    import yaml  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    yaml = None


class LedgerNormalizeError(RuntimeError):
    """Raised when ledger normalization configuration is invalid."""



def _read_yaml(path: str | Path) -> Dict[str, Any]:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"normalize config not found: {config_path}")
    raw = config_path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        if yaml is not None:
            data = yaml.safe_load(raw) or {}
        else:
            data = parse_yaml_like(raw)
    if not isinstance(data, dict):
        raise LedgerNormalizeError("ledger_normalize.yaml root must be a mapping")
    return data



def _normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value)



def _canonicalize(value: Any, canonicalization: Dict[str, Any]) -> str:
    if value is None:
        return ""
    text = str(value)

    if canonicalization.get("trim", True):
        text = text.strip()
    if canonicalization.get("collapse_spaces", True):
        text = _normalize_space(text)
    if canonicalization.get("remove_special_chars", False):
        text = re.sub(r"[^0-9A-Za-z가-힣_\s]", "", text)
        if canonicalization.get("collapse_spaces", True):
            text = _normalize_space(text)
        if canonicalization.get("trim", True):
            text = text.strip()
    return text



def _prepare_synonym_rules(
    synonyms_cfg: Dict[str, Any],
    canonicalization: Dict[str, Any],
) -> Dict[str, List[Tuple[str, str, str]]]:
    rules: Dict[str, List[Tuple[str, str, str]]] = {}
    for column_name, raw_rules in (synonyms_cfg or {}).items():
        prepared: List[Tuple[str, str, str]] = []
        if not isinstance(raw_rules, list):
            raise LedgerNormalizeError(f"synonyms.{column_name} must be a list")

        for idx, item in enumerate(raw_rules, start=1):
            if not isinstance(item, dict):
                raise LedgerNormalizeError(f"synonyms.{column_name}[{idx}] must be an object")
            if "from" not in item or "to" not in item:
                raise LedgerNormalizeError(f"synonyms.{column_name}[{idx}] requires from/to")
            src = _canonicalize(item["from"], canonicalization)
            dst = _canonicalize(item["to"], canonicalization)
            rule_id = f"synonym:{column_name}:{idx}"
            prepared.append((src, dst, rule_id))
        rules[column_name] = prepared
    return rules



def _prepare_regex_rules(regex_cfg: Any) -> Dict[str, List[Tuple[re.Pattern[str], str, str]]]:
    rules: Dict[str, List[Tuple[re.Pattern[str], str, str]]] = defaultdict(list)

    if not regex_cfg:
        return dict(rules)

    if isinstance(regex_cfg, dict):
        iterable: Iterable[Tuple[str, Any]] = regex_cfg.items()
        for column_name, raw_rules in iterable:
            if not isinstance(raw_rules, list):
                raise LedgerNormalizeError(f"regex_rules.{column_name} must be a list")
            for idx, item in enumerate(raw_rules, start=1):
                pattern = item.get("pattern") if isinstance(item, dict) else None
                repl = item.get("to", item.get("replacement", "")) if isinstance(item, dict) else ""
                if not pattern:
                    raise LedgerNormalizeError(f"regex_rules.{column_name}[{idx}] requires pattern")
                rules[column_name].append((re.compile(str(pattern)), str(repl), f"regex:{column_name}:{idx}"))
        return dict(rules)

    if isinstance(regex_cfg, list):
        for idx, item in enumerate(regex_cfg, start=1):
            if not isinstance(item, dict):
                raise LedgerNormalizeError("regex_rules list entries must be objects")
            column_name = item.get("column")
            pattern = item.get("pattern")
            repl = item.get("to", item.get("replacement", ""))
            if not column_name or not pattern:
                raise LedgerNormalizeError("regex_rules list entries require column/pattern")
            rules[str(column_name)].append((re.compile(str(pattern)), str(repl), f"regex:{column_name}:{idx}"))
        return dict(rules)

    raise LedgerNormalizeError("regex_rules must be a list or mapping")



def _apply_rules(
    value: Any,
    column_name: str,
    canonicalization: Dict[str, Any],
    synonym_rules: Dict[str, List[Tuple[str, str, str]]],
    regex_rules: Dict[str, List[Tuple[re.Pattern[str], str, str]]],
    replacement_counts: Dict[str, int],
) -> Tuple[str, List[str], str]:
    base_value = _canonicalize(value, canonicalization)
    current = base_value
    applied: List[str] = []

    for src, dst, rule_id in synonym_rules.get(column_name, []):
        if current == src:
            current = dst
            replacement_counts[rule_id] += 1
            applied.append(rule_id)

    for pattern, repl, rule_id in regex_rules.get(column_name, []):
        new_value, changed = pattern.subn(repl, current)
        if changed > 0:
            current = new_value
            replacement_counts[rule_id] += changed
            applied.append(rule_id)

    return current, applied, base_value



def _query_ledger_rows(
    conn: psycopg.Connection,
    target_cfg: Dict[str, Any],
    party_column_name: str,
    memo_column_name: str,
) -> List[Tuple[str, str, str]]:
    schema_name = str(target_cfg.get("schema", "raw"))
    table_name = str(target_cfg.get("table", "records"))
    source_mode = str(target_cfg.get("source_mode", "payload_jsonb"))
    id_column = str(target_cfg.get("id_column", "id"))
    source_id = target_cfg.get("source_id")

    with conn.cursor() as cur:
        if source_mode == "payload_jsonb":
            query = (
                sql.SQL("SELECT {}::text, payload ->> %s, payload ->> %s FROM {}.{}")
                .format(
                    sql.Identifier(id_column),
                    sql.Identifier(schema_name),
                    sql.Identifier(table_name),
                )
            )
            params: List[Any] = [party_column_name, memo_column_name]
            if source_id:
                query += sql.SQL(" WHERE source_id = %s")
                params.append(str(source_id))
            cur.execute(query, params)
            return [(str(r[0]), r[1], r[2]) for r in cur.fetchall()]

        if source_mode == "columns":
            query = sql.SQL("SELECT {}::text, {}::text, {}::text FROM {}.{}")
            query = query.format(
                sql.Identifier(id_column),
                sql.Identifier(party_column_name),
                sql.Identifier(memo_column_name),
                sql.Identifier(schema_name),
                sql.Identifier(table_name),
            )
            params = []
            source_id_column = target_cfg.get("source_id_column")
            if source_id and source_id_column:
                query += sql.SQL(" WHERE {} = %s").format(sql.Identifier(str(source_id_column)))
                params.append(str(source_id))
            cur.execute(query, params)
            return [(str(r[0]), r[1], r[2]) for r in cur.fetchall()]

    raise LedgerNormalizeError(f"Unsupported source_mode: {source_mode}")



def run_normalize_ledger(
    *,
    settings: AppSettings,
    approval_id: str,
    run_id: str,
    normalize_config_path: str | Path = "configs/ledger_normalize.yaml",
    dsn: str | None = None,
) -> Dict[str, Any]:
    normalize_cfg_path = Path(normalize_config_path)
    if not normalize_cfg_path.is_absolute():
        normalize_cfg_path = settings.project_root / normalize_cfg_path

    config = _read_yaml(normalize_cfg_path)
    target_cfg = ((config.get("targets") or {}).get("ledger") or {})
    if not target_cfg:
        raise LedgerNormalizeError("targets.ledger config is required")

    columns_cfg = target_cfg.get("columns") or {}
    party_column_name = str(columns_cfg.get("party_name", "거래처"))
    memo_column_name = str(columns_cfg.get("memo", "적요"))

    canonicalization = dict(config.get("canonicalization") or {})
    synonym_rules = _prepare_synonym_rules(dict(config.get("synonyms") or {}), canonicalization)
    regex_rules = _prepare_regex_rules(config.get("regex_rules"))

    ledger_cfg = settings.ledger_config
    stage_schema = str(ledger_cfg.get("normalized_schema", "raw"))
    stage_table = str(ledger_cfg.get("normalized_table", "ledger_normalized_stage"))
    source_schema = str(target_cfg.get("schema", ledger_cfg.get("source_schema", "raw")))
    source_table = str(target_cfg.get("table", ledger_cfg.get("source_table", "records")))

    output_columns = dict(config.get("output_columns") or {})
    party_alias = str(output_columns.get("party_name_norm", "party_name_norm"))
    memo_alias = str(output_columns.get("memo_norm", "memo_norm"))

    replacement_counts: Dict[str, int] = defaultdict(int)
    unresolved_count = 0
    changed_row_count = 0

    with connect_db(dsn=dsn, dsn_env=settings.db_dsn_env) as conn:
        with conn.transaction():
            ensure_ledger_stage_table(conn=conn, schema=stage_schema, table=stage_table)

            source_rows = _query_ledger_rows(
                conn=conn,
                target_cfg=target_cfg,
                party_column_name=party_column_name,
                memo_column_name=memo_column_name,
            )
            row_count_before = len(source_rows)

            insert_query = sql.SQL(
                """
                INSERT INTO {}.{} (
                    approval_id,
                    run_id,
                    source_schema,
                    source_table,
                    source_pk,
                    party_name_raw,
                    memo_raw,
                    party_name_norm,
                    memo_norm,
                    normalized_values,
                    applied_rules
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (run_id, source_schema, source_table, source_pk)
                DO UPDATE SET
                    approval_id = EXCLUDED.approval_id,
                    party_name_raw = EXCLUDED.party_name_raw,
                    memo_raw = EXCLUDED.memo_raw,
                    party_name_norm = EXCLUDED.party_name_norm,
                    memo_norm = EXCLUDED.memo_norm,
                    normalized_values = EXCLUDED.normalized_values,
                    applied_rules = EXCLUDED.applied_rules,
                    created_at = now()
                """
            ).format(sql.Identifier(stage_schema), sql.Identifier(stage_table))

            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("DELETE FROM {}.{} WHERE run_id = %s")
                    .format(sql.Identifier(stage_schema), sql.Identifier(stage_table)),
                    (run_id,),
                )

                insert_rows: List[tuple] = []
                for source_pk, party_raw, memo_raw in source_rows:
                    party_norm, party_applied, party_base = _apply_rules(
                        value=party_raw,
                        column_name=party_column_name,
                        canonicalization=canonicalization,
                        synonym_rules=synonym_rules,
                        regex_rules=regex_rules,
                        replacement_counts=replacement_counts,
                    )
                    memo_norm, memo_applied, memo_base = _apply_rules(
                        value=memo_raw,
                        column_name=memo_column_name,
                        canonicalization=canonicalization,
                        synonym_rules=synonym_rules,
                        regex_rules=regex_rules,
                        replacement_counts=replacement_counts,
                    )

                    all_applied = list(dict.fromkeys(party_applied + memo_applied))
                    if not all_applied and (party_base or memo_base):
                        unresolved_count += 1

                    if (party_raw or "") != party_norm or (memo_raw or "") != memo_norm:
                        changed_row_count += 1

                    normalized_values = {
                        party_alias: party_norm,
                        memo_alias: memo_norm,
                    }
                    insert_rows.append(
                        (
                            approval_id,
                            run_id,
                            source_schema,
                            source_table,
                            source_pk,
                            party_raw,
                            memo_raw,
                            party_norm,
                            memo_norm,
                            Jsonb(normalized_values),
                            Jsonb(all_applied),
                        )
                    )

                if insert_rows:
                    cur.executemany(insert_query, insert_rows)

                cur.execute(
                    sql.SQL("SELECT count(*) FROM {}.{} WHERE run_id = %s")
                    .format(sql.Identifier(stage_schema), sql.Identifier(stage_table)),
                    (run_id,),
                )
                row_count_after = int(cur.fetchone()[0])

    return {
        "command": "normalize-ledger",
        "approval_id": approval_id,
        "run_id": run_id,
        "normalize_config_path": str(normalize_cfg_path),
        "normalize_config_sha256": file_sha256(normalize_cfg_path),
        "target": {
            "source_schema": source_schema,
            "source_table": source_table,
            "party_column": party_column_name,
            "memo_column": memo_column_name,
            "stage_schema": stage_schema,
            "stage_table": stage_table,
        },
        "row_count_before": row_count_before,
        "row_count_after": row_count_after,
        "changed_row_count": changed_row_count,
        "replacement_counts": dict(sorted(replacement_counts.items())),
        "unresolved_count": unresolved_count,
    }
