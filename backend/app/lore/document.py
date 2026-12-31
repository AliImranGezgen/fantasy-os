from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

MAX_DOCUMENT = 512 * 1024
STATUSES = ("canon", "draft", "proposed", "deprecated")
TYPES = (
    "race",
    "country",
    "kingdom",
    "region",
    "city",
    "settlement",
    "character",
    "creature",
    "language",
    "religion",
    "mythology",
    "military",
    "culture",
    "era",
    "event",
    "war",
    "artifact",
    "magic_system",
    "chapter",
    "scene",
    "custom",
)


class LoreError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)


def normalized(value: str) -> str:
    return unicodedata.normalize("NFC", value).replace("I", "ı").replace("İ", "i").casefold()


def checksum(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class RelationSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: UUID
    type: str = Field(min_length=1, max_length=80)


class Chronology(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calendar: str = Field(default="Bilinmiyor", max_length=120)
    label: str | None = Field(default=None, max_length=300)
    start_label: str | None = Field(default=None, max_length=200)
    end_label: str | None = Field(default=None, max_length=200)
    sort_order: int | None = Field(default=None, ge=-2147483648, le=2147483647)


class Metadata(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: UUID
    type: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list, max_length=50)
    status: Literal["canon", "draft", "proposed", "deprecated"]
    revision: UUID
    created_at: datetime
    updated_at: datetime
    sources: list[str] = Field(default_factory=list, max_length=100)
    relations: list[RelationSpec] = Field(default_factory=list, max_length=100)
    chronology: Chronology | None = None


class StrictLoader(yaml.SafeLoader):
    """Disallow duplicate keys and alias expansion, even for otherwise safe tags."""


def mapping(loader: StrictLoader, node: yaml.MappingNode) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str) or key in result:
            raise LoreError("invalid_yaml", "YAML anahtarları benzersiz metin olmalıdır.", 422)
        result[key] = loader.construct_object(value_node, deep=True)
    return result


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)


@dataclass(frozen=True)
class Document:
    raw: bytes
    frontmatter: str
    body: str
    values: dict[str, Any]
    metadata: Metadata | None
    newline: str

    def render(self) -> bytes:
        return self.raw

    def changed(self, updates: dict[str, Any], body: str | None = None) -> bytes:
        # Only changed top-level fields are emitted anew; untouched frontmatter is preserved.
        lines = self.frontmatter.splitlines(keepends=True)
        for key, value in updates.items():
            starts = [
                i for i, line in enumerate(lines) if re.match(rf"^{re.escape(key)}\s*:", line)
            ]
            emitted = yaml.safe_dump({key: value}, allow_unicode=True, sort_keys=False).replace(
                "\n", self.newline
            )
            if starts:
                start = starts[0]
                end = start + 1
                while end < len(lines) and (
                    lines[end].startswith((" ", "\t", "-")) or not lines[end].strip()
                ):
                    end += 1
                lines[start:end] = [emitted]
            else:
                if lines and not lines[-1].endswith(("\n", "\r")):
                    lines[-1] += self.newline
                lines.append(emitted)
        return (
            "---"
            + self.newline
            + "".join(lines)
            + "---"
            + self.newline
            + (self.body if body is None else body)
        ).encode("utf-8")


def parse(raw: bytes, *, require_metadata: bool = True) -> Document:
    if len(raw) > MAX_DOCUMENT:
        raise LoreError("too_large", "Belge boyutu sınırı aşıldı.", 413)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LoreError("encoding", "Belge UTF-8 olmalıdır.", 422) from exc
    newline = "\r\n" if "\r\n" in text else "\n"
    match = re.match(r"\A---\r?\n(.*?)^---[ \t]*\r?\n", text, re.MULTILINE | re.DOTALL)
    values: dict[str, Any] = {}
    frontmatter, body = "", text
    if match:
        frontmatter, body = match.group(1), text[match.end() :]
        try:
            depth = 0
            for token in yaml.scan(frontmatter):
                if isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken)):
                    raise LoreError("invalid_yaml", "YAML takma başvuruları desteklenmiyor.", 422)
                if isinstance(
                    token,
                    (
                        yaml.tokens.BlockMappingStartToken,
                        yaml.tokens.BlockSequenceStartToken,
                        yaml.tokens.FlowMappingStartToken,
                        yaml.tokens.FlowSequenceStartToken,
                    ),
                ):
                    depth += 1
                    if depth > 20:
                        raise LoreError("invalid_yaml", "YAML iç içe geçme sınırı aşıldı.", 422)
                elif isinstance(
                    token,
                    (
                        yaml.tokens.BlockEndToken,
                        yaml.tokens.FlowMappingEndToken,
                        yaml.tokens.FlowSequenceEndToken,
                    ),
                ):
                    depth -= 1
            loaded = yaml.load(frontmatter, Loader=StrictLoader)
            if loaded is not None and not isinstance(loaded, dict):
                raise LoreError("invalid_yaml", "Ön bilgi bir eşleme olmalıdır.", 422)
            values = loaded or {}
        except yaml.YAMLError as exc:
            raise LoreError("invalid_yaml", "YAML ön bilgisi geçersiz.", 422) from exc
    elif text.startswith("---"):
        raise LoreError("invalid_yaml", "YAML ön bilgisi kapatılmamış.", 422)
    metadata = None
    try:
        metadata = Metadata.model_validate(values)
        if any(not a.strip() or len(a) > 200 for a in metadata.aliases):
            raise ValueError("invalid alias")
        if any(len(s) > 1000 for s in metadata.sources):
            raise ValueError("invalid source")
    except (ValidationError, ValueError) as exc:
        if require_metadata:
            raise LoreError(
                "missing_metadata", "Kimlik, tür, ad, durum ve sürüm bilgilerini doğrulayın.", 422
            ) from exc
    return Document(raw, frontmatter, body, values, metadata, newline)


def references(body: str) -> list[dict[str, Any]]:
    """Extract explicit links only. Code fences and inline code are not lore links."""

    def mask(value: str) -> str:
        return "".join("\n" if char == "\n" else " " for char in value)

    lines: list[str] = []
    fence = ""
    for line in body.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            lines.append(mask(line))
            if re.fullmatch(
                r" {0,3}" + re.escape(fence[0]) + r"{" + str(len(fence)) + r",}\s*", line
            ):
                fence = ""
        elif marker:
            fence = marker.group(1)
            lines.append(mask(line))
        else:
            lines.append(mask(line) if line.startswith(("    ", "\t")) else line)
    clean = "".join(lines)
    clean = re.sub(
        r"<!--.*?(?:-->|$)|%%.*?(?:%%|$)", lambda m: mask(m.group()), clean, flags=re.DOTALL
    )
    # Pair equal-length delimiters without backtracking over untrusted note text.
    delimiters = list(re.finditer(r"`+", clean))
    next_run: dict[int, int] = {}
    following: dict[int, int] = {}
    for index in range(len(delimiters) - 1, -1, -1):
        width = len(delimiters[index].group())
        if width in next_run:
            following[index] = next_run[width]
        next_run[width] = index
    spans: list[str] = []
    consumed = 0
    for index, opening in enumerate(delimiters):
        if opening.start() < consumed or index not in following:
            continue
        end = delimiters[following[index]].end()
        spans.extend((clean[consumed : opening.start()], mask(clean[opening.start() : end])))
        consumed = end
    clean = "".join([*spans, clean[consumed:]])
    found = []
    for match in re.finditer(r"(?<!\\)(!?)\[\[([^\]\n]+)\]\]", clean):
        target = match.group(2).split("|", 1)[0]
        path, _, fragment = target.partition("#")
        found.append(
            {
                "target": path,
                "fragment": fragment,
                "attachment": bool(match.group(1)),
                "line": clean[: match.start()].count("\n") + 1,
            }
        )
        if len(found) >= 500:
            return found
    for match in re.finditer(r"(?<!\\)!\[[^\]\n]*\]\(([^)\n]+)\)", clean):
        found.append(
            {
                "target": match.group(1),
                "fragment": "",
                "attachment": True,
                "line": clean[: match.start()].count("\n") + 1,
            }
        )
        if len(found) >= 500:
            break
    return found
