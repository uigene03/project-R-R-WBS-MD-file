from __future__ import annotations

import logging
from typing import Any


class ContextAdapter(logging.LoggerAdapter):
    def process(self, msg: str, kwargs: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        batch_id = self.extra.get("batch_id", "-")
        source_file = self.extra.get("source_file", "-")
        return f"batch_id={batch_id} source_file={source_file} {msg}", kwargs


def get_logger(name: str, *, batch_id: str = "-", source_file: str = "-") -> ContextAdapter:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return ContextAdapter(logger, {"batch_id": batch_id, "source_file": source_file})
