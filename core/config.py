from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore
except ModuleNotFoundError:  # pragma: no cover
    yaml = None


@dataclass(frozen=True)
class RuntimeConfig:
    project_root: Path
    config_dir: Path
    env_path: Path
    sources: dict[str, Any]
    mappings: dict[str, Any]
    definitions: dict[str, Any]

    def source_rule(self, source_id: str) -> dict[str, Any]:
        sources = self.sources.get("sources")
        if not isinstance(sources, dict):
            raise ValueError("configs/sources.yml must contain 'sources' mapping")
        rule = sources.get(source_id)
        if not isinstance(rule, dict):
            available = ", ".join(sorted(sources.keys()))
            raise KeyError(f"Unknown source_id={source_id}. available=[{available}]")
        return rule


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def _parse_scalar(value: str) -> Any:
    lower = value.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if lower in {"null", "none", "~"}:
        return None
    if value in {"[]", "{}"}:
        return json.loads(value)
    if value.startswith('"') and value.endswith('"') and len(value) >= 2:
        return value[1:-1]
    if value.startswith("'") and value.endswith("'") and len(value) >= 2:
        return value[1:-1]
    if value.replace("_", "").isdigit() or (value.startswith("-") and value[1:].replace("_", "").isdigit()):
        return int(value.replace("_", ""))
    try:
        if any(ch in value for ch in (".", "e", "E")):
            return float(value)
    except ValueError:
        pass
    return value


def _parse_yaml_like(raw: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        stripped = line.lstrip(" ")
        if stripped.startswith("#"):
            continue
        lines.append((len(line) - len(stripped), stripped.rstrip()))

    if not lines:
        return {}

    def parse_block(idx: int, indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        _, text = lines[idx]
        if text.startswith("- "):
            return parse_list(idx, indent)
        return parse_dict(idx, indent)

    def parse_dict(idx: int, indent: int) -> tuple[dict[str, Any], int]:
        out: dict[str, Any] = {}
        i = idx
        while i < len(lines):
            line_indent, text = lines[i]
            if line_indent < indent:
                break
            if line_indent > indent:
                raise ValueError(f"Invalid indent near: {text}")
            if text.startswith("- "):
                break
            if ":" not in text:
                raise ValueError(f"Invalid mapping line: {text}")
            key, rhs = text.split(":", 1)
            key = key.strip()
            rhs = rhs.strip()
            i += 1
            if rhs:
                out[key] = _parse_scalar(rhs)
                continue
            if i >= len(lines) or lines[i][0] <= indent:
                out[key] = {}
                continue
            nested, i = parse_block(i, lines[i][0])
            out[key] = nested
        return out, i

    def parse_list(idx: int, indent: int) -> tuple[list[Any], int]:
        out: list[Any] = []
        i = idx
        while i < len(lines):
            line_indent, text = lines[i]
            if line_indent < indent:
                break
            if line_indent != indent or not text.startswith("- "):
                break
            item_text = text[2:].strip()
            i += 1

            if not item_text:
                if i < len(lines) and lines[i][0] > indent:
                    nested, i = parse_block(i, lines[i][0])
                    out.append(nested)
                else:
                    out.append(None)
                continue

            if ":" not in item_text:
                out.append(_parse_scalar(item_text))
                continue

            key, rhs = item_text.split(":", 1)
            row: dict[str, Any] = {}
            key = key.strip()
            rhs = rhs.strip()
            if rhs:
                row[key] = _parse_scalar(rhs)
            elif i < len(lines) and lines[i][0] > indent:
                nested, i = parse_block(i, lines[i][0])
                row[key] = nested
            else:
                row[key] = {}

            while i < len(lines):
                child_indent, child_text = lines[i]
                if child_indent <= indent:
                    break
                if child_indent != indent + 2:
                    break
                if child_text.startswith("- "):
                    break
                if ":" not in child_text:
                    raise ValueError(f"Invalid list mapping line: {child_text}")
                c_key, c_rhs = child_text.split(":", 1)
                c_key = c_key.strip()
                c_rhs = c_rhs.strip()
                i += 1
                if c_rhs:
                    row[c_key] = _parse_scalar(c_rhs)
                elif i < len(lines) and lines[i][0] > indent + 2:
                    nested, i = parse_block(i, lines[i][0])
                    row[c_key] = nested
                else:
                    row[c_key] = {}

            out.append(row)

        return out, i

    parsed, next_idx = parse_block(0, lines[0][0])
    if next_idx != len(lines):
        raise ValueError("Unexpected trailing YAML content")
    if not isinstance(parsed, dict):
        raise ValueError("YAML root must be a mapping")
    return parsed


def _read_yaml(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        if yaml is not None:
            parsed = yaml.safe_load(raw) or {}
        else:
            parsed = _parse_yaml_like(raw)

    if not isinstance(parsed, dict):
        raise ValueError(f"Config root must be a mapping: {path}")
    return parsed


def _resolve_env_path(project_root: Path, env_path: str | Path | None) -> Path:
    if env_path is None:
        env_path = Path.home() / ".finance_auto" / ".env"
    else:
        env_path = Path(env_path)
        if not env_path.is_absolute():
            env_path = (project_root / env_path).resolve()

    env_path = env_path.expanduser().resolve()
    if project_root in env_path.parents:
        raise ValueError(
            f".env must be outside project root. env_path={env_path} project_root={project_root}"
        )
    return env_path


def load_runtime_config(
    config_dir: str | Path = "configs",
    env_path: str | Path | None = None,
) -> RuntimeConfig:
    project_root = Path.cwd().resolve()
    cfg_dir = Path(config_dir)
    if not cfg_dir.is_absolute():
        cfg_dir = (project_root / cfg_dir).resolve()
    if not cfg_dir.exists():
        raise FileNotFoundError(f"config directory not found: {cfg_dir}")

    resolved_env_path = _resolve_env_path(project_root=project_root, env_path=env_path)
    env_from_file = _read_env_file(resolved_env_path)
    for key, value in env_from_file.items():
        os.environ.setdefault(key, value)

    sources = _read_yaml(cfg_dir / "sources.yml")
    mappings = _read_yaml(cfg_dir / "mappings.yml")
    definitions = _read_yaml(cfg_dir / "definitions.yml")

    return RuntimeConfig(
        project_root=project_root,
        config_dir=cfg_dir,
        env_path=resolved_env_path,
        sources=sources,
        mappings=mappings,
        definitions=definitions,
    )
