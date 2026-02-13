from __future__ import annotations

import glob
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


def discover_files(source_dir: str | Path, pattern: str) -> list[Path]:
    base = Path(source_dir)
    if Path(pattern).is_absolute():
        matches = [Path(p) for p in glob.glob(pattern)]
    else:
        matches = [Path(p) for p in glob.glob(str(base / pattern))]
    return sorted(
        p for p in matches if p.is_file() and not p.name.startswith("~$") and not p.name.startswith(".")
    )


def archive_file(path: str | Path, archive_dir: str | Path, batch_id: str) -> Path:
    src = Path(path)
    target_dir = Path(archive_dir) / batch_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / src.name
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        target = target_dir / f"{src.stem}_{stamp}{src.suffix}"
    return Path(shutil.move(str(src), str(target)))


def file_meta(path: str | Path) -> dict[str, Any]:
    file_path = Path(path)
    stat = file_path.stat()
    return {
        "name": file_path.name,
        "path": str(file_path.resolve()),
        "size_bytes": stat.st_size,
        "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }
