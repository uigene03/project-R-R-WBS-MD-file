from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

from .simple_yaml import parse_yaml_like

try:
    import yaml  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    yaml = None


@dataclass(frozen=True)
class AppSettings:
    project_root: Path
    project_config_path: Path
    project_config: Dict[str, Any]

    @property
    def db_dsn_env(self) -> str:
        db_cfg = self.project_config.get("db", {})
        return str(db_cfg.get("dsn_env", "DATABASE_URL"))

    @property
    def evidence_dir(self) -> Path:
        paths_cfg = self.project_config.get("paths", {})
        raw_path = paths_cfg.get("evidence_dir", "outputs/evidence")
        return (self.project_root / str(raw_path)).resolve()

    @property
    def report_dir(self) -> Path:
        paths_cfg = self.project_config.get("paths", {})
        raw_path = paths_cfg.get("report_dir", "outputs/reports")
        return (self.project_root / str(raw_path)).resolve()

    @property
    def ledger_config(self) -> Dict[str, Any]:
        return dict(self.project_config.get("ledger", {}))



def _read_yaml(path: Path) -> Dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        if yaml is not None:
            data = yaml.safe_load(raw) or {}
        else:
            data = parse_yaml_like(raw)
    if not isinstance(data, dict):
        raise ValueError(f"YAML root must be a mapping: {path}")
    return data



def load_settings(project_config_path: str | Path = "configs/project.yaml") -> AppSettings:
    root = Path.cwd()
    config_path = Path(project_config_path)
    if not config_path.is_absolute():
        config_path = root / config_path
    config_path = config_path.resolve()
    if not config_path.exists():
        raise FileNotFoundError(f"project config not found: {config_path}")

    config = _read_yaml(config_path)
    return AppSettings(
        project_root=root,
        project_config_path=config_path,
        project_config=config,
    )
