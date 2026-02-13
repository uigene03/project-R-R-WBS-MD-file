from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, List, Tuple


@dataclass(frozen=True)
class _Line:
    indent: int
    text: str


class SimpleYAMLParser:
    """A tiny YAML subset parser for configs used in this project.

    Supported:
    - mapping: key: value / key:\n  nested...
    - list: - value / - key: value
    - scalars: quoted/unquoted strings, booleans, null, numbers, [] and {}
    """

    def __init__(self, raw: str) -> None:
        self.lines = self._preprocess(raw)

    @staticmethod
    def _preprocess(raw: str) -> List[_Line]:
        prepared: List[_Line] = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            stripped = line.lstrip(" ")
            if stripped.startswith("#"):
                continue
            indent = len(line) - len(stripped)
            prepared.append(_Line(indent=indent, text=stripped.rstrip()))
        return prepared

    def parse(self) -> Any:
        if not self.lines:
            return {}
        value, next_idx = self._parse_block(0, self.lines[0].indent)
        if next_idx != len(self.lines):
            raise ValueError("Unexpected trailing YAML content")
        return value

    def _parse_block(self, idx: int, indent: int) -> Tuple[Any, int]:
        if idx >= len(self.lines):
            return {}, idx
        line = self.lines[idx]
        if line.text.startswith("- "):
            return self._parse_list(idx, indent)
        return self._parse_dict(idx, indent)

    def _parse_dict(self, idx: int, indent: int) -> Tuple[dict[str, Any], int]:
        result: dict[str, Any] = {}
        i = idx
        while i < len(self.lines):
            line = self.lines[i]
            if line.indent < indent:
                break
            if line.indent > indent:
                raise ValueError(f"Invalid indent at line: {line.text}")
            if line.text.startswith("- "):
                break
            if ":" not in line.text:
                raise ValueError(f"Invalid mapping line: {line.text}")

            key, raw_value = line.text.split(":", 1)
            key = key.strip()
            value_text = raw_value.strip()
            if value_text:
                result[key] = self._parse_scalar(value_text)
                i += 1
                continue

            i += 1
            if i >= len(self.lines) or self.lines[i].indent <= indent:
                result[key] = {}
                continue

            nested, i = self._parse_block(i, self.lines[i].indent)
            result[key] = nested
        return result, i

    def _parse_list(self, idx: int, indent: int) -> Tuple[list[Any], int]:
        result: list[Any] = []
        i = idx
        while i < len(self.lines):
            line = self.lines[i]
            if line.indent < indent:
                break
            if line.indent != indent or not line.text.startswith("- "):
                break

            item_text = line.text[2:].strip()
            if not item_text:
                i += 1
                if i >= len(self.lines) or self.lines[i].indent <= indent:
                    result.append(None)
                else:
                    nested, i = self._parse_block(i, self.lines[i].indent)
                    result.append(nested)
                continue

            if ":" not in item_text:
                result.append(self._parse_scalar(item_text))
                i += 1
                continue

            first_key, first_value = item_text.split(":", 1)
            item_dict: dict[str, Any] = {}
            first_key = first_key.strip()
            first_value = first_value.strip()
            i += 1

            if first_value:
                item_dict[first_key] = self._parse_scalar(first_value)
            else:
                if i < len(self.lines) and self.lines[i].indent > indent:
                    nested, i = self._parse_block(i, self.lines[i].indent)
                    item_dict[first_key] = nested
                else:
                    item_dict[first_key] = {}

            while i < len(self.lines):
                if self.lines[i].indent <= indent:
                    break
                if self.lines[i].indent != indent + 2:
                    break
                if self.lines[i].text.startswith("- "):
                    break
                if ":" not in self.lines[i].text:
                    raise ValueError(f"Invalid list mapping line: {self.lines[i].text}")

                key, raw_value = self.lines[i].text.split(":", 1)
                key = key.strip()
                value_text = raw_value.strip()
                i += 1

                if value_text:
                    item_dict[key] = self._parse_scalar(value_text)
                elif i < len(self.lines) and self.lines[i].indent > indent + 2:
                    nested, i = self._parse_block(i, self.lines[i].indent)
                    item_dict[key] = nested
                else:
                    item_dict[key] = {}

            result.append(item_dict)
        return result, i

    @staticmethod
    def _parse_scalar(value: str) -> Any:
        lower = value.lower()
        if lower in {"true", "false"}:
            return lower == "true"
        if lower in {"null", "none", "~"}:
            return None
        if value in {"[]", "{}"}:
            return json.loads(value)

        if value.startswith('"') and value.endswith('"') and len(value) >= 2:
            return value[1:-1]
        if value.startswith("'") and value.endswith("'") and len(value) >= 2:
            return value[1:-1]

        if value.replace("_", "").isdigit() or (
            value.startswith("-") and value[1:].replace("_", "").isdigit()
        ):
            return int(value.replace("_", ""))

        try:
            if any(ch in value for ch in (".", "e", "E")):
                return float(value)
        except ValueError:
            pass

        return value



def parse_yaml_like(raw: str) -> Any:
    return SimpleYAMLParser(raw).parse()
