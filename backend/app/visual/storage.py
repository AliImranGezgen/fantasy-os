"""Owner-locked, immutable visual assets. Only server UUIDs form storage paths."""

from __future__ import annotations

import json
import os
import re
import stat
import struct
import threading
import zlib
from io import BytesIO
from typing import Any
from uuid import UUID

from PIL import Image

from app.config import get_settings
from app.lore.document import LoreError, checksum
from app.lore.storage import Storage, parts

MAX_BYTES = 6 * 1024 * 1024
MAX_PIXELS = 4 * 1024 * 1024
FORMATS = ("png", "jpeg", "webp")
# Avoid concurrent decoder allocations in the API's thread pool.
_DECODER = threading.BoundedSemaphore(1)


def _invalid() -> LoreError:
    return LoreError("invalid_image", "Geçerli, tek kareli PNG, JPEG veya WebP gerekiyor.", 422)


def _bounds(width: int, height: int) -> None:
    if not (0 < width <= 4096 and 0 < height <= 4096 and width * height <= MAX_PIXELS):
        raise LoreError("image_dimensions", "Görsel boyut sınırını aşıyor.", 413)


def _signature(raw: bytes) -> str:
    if raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9"):
        return "jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and raw.endswith(b"\0\0\0\0IEND\xaeB`\x82"):
        # Cap ancillary parsing before Pillow can inflate compressed metadata.
        pos = 8
        for _ in range(4096):
            length, kind = struct.unpack_from(">I4s", raw, pos)
            if kind == b"iTXt":
                # International text with no compression is bounded by upload size.
                end = raw.find(b"\0", pos + 8, min(pos + 88, pos + 8 + length))
                if end == -1 or raw[end + 1] != 0:
                    raise _invalid()
            if kind in {b"acTL", b"zTXt", b"iCCP"}:
                raise _invalid()
            pos += 12 + length
            if kind == b"IEND":
                if pos != len(raw) or length:
                    raise _invalid()
                return "png"
        raise _invalid()
    if (
        raw[:4] == b"RIFF"
        and raw[8:12] == b"WEBP"
        and int.from_bytes(raw[4:8], "little") == len(raw) - 8
    ):
        # Check dimensions before entering libwebp, including the extended canvas.
        pos = 12
        frames = 0
        for _ in range(32):
            kind, length = struct.unpack_from("<4sI", raw, pos)
            start = pos + 8
            pos = start + length + (length % 2)
            if kind == b"VP8X":
                if raw[start] & 2:
                    raise _invalid()
                _bounds(
                    1 + int.from_bytes(raw[start + 4 : start + 7], "little"),
                    1 + int.from_bytes(raw[start + 7 : start + 10], "little"),
                )
            elif kind == b"VP8L":
                bits = struct.unpack_from("<I", raw, start + 1)[0]
                _bounds(1 + (bits & 16383), 1 + ((bits >> 14) & 16383))
                frames += 1
            elif kind == b"VP8 ":
                w, h = struct.unpack_from("<HH", raw, start + 6)
                _bounds(w & 16383, h & 16383)
                frames += 1
            elif kind in {b"ANIM", b"ANMF"}:
                raise _invalid()
            if pos == len(raw) and frames == 1:
                return "webp"
    raise _invalid()


def validate(raw: bytes) -> tuple[str, int, int, bytes]:
    if len(raw) > MAX_BYTES:
        raise LoreError("image_size", "Görsel en fazla 6 MiB olabilir.", 413)
    if not _DECODER.acquire(timeout=2):
        raise LoreError("image_busy", "Görsel işleniyor. Daha sonra tekrar deneyin.", 503)
    try:
        fmt = _signature(raw)
        with Image.open(BytesIO(raw), formats=[fmt.upper()]) as probe:
            w, h = probe.size
            _bounds(w, h)
            if getattr(probe, "n_frames", 1) != 1:
                raise _invalid()
            probe.verify()
        with Image.open(BytesIO(raw), formats=[fmt.upper()]) as image:
            image.load()
            image.thumbnail((320, 320))
            thumb = BytesIO()
            with image.convert("RGB") as rgb:
                rgb.info.clear()
                rgb.save(thumb, format="JPEG", quality=82)
            return fmt, w, h, thumb.getvalue()
    except LoreError:
        raise
    except (
        OSError,
        SyntaxError,
        ValueError,
        IndexError,
        struct.error,
        zlib.error,
        OverflowError,
        Image.DecompressionBombError,
    ):
        raise _invalid() from None
    finally:
        _DECODER.release()


def _conflict() -> LoreError:
    return LoreError("image_conflict", "Görsel veya kayıt değişti. Kurtarma verileri korundu.")


def _folder(identity: str) -> list[str]:
    try:
        if str(UUID(identity)) != identity:
            raise _conflict()
    except ValueError:
        raise _conflict() from None
    return [".fantasy", "visuals", identity]


def _read(fd: int, name: str, expected: str, *, linked: bool = False) -> bytes | None:
    try:
        file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(file, "rb") as stream:
        info = os.fstat(file)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_size > MAX_BYTES
            or info.st_nlink > (2 if linked else 1)
        ):
            raise _conflict()
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or checksum(raw) != expected:
        raise _conflict()
    return raw


def _save(storage: Storage, folder: list[str], fd: int, name: str, raw: bytes) -> None:
    try:
        storage.internal_write("/".join([*folder, name]), raw)
    except FileExistsError:
        if _read(fd, name, checksum(raw), linked=True) is None:
            raise _conflict() from None


def _cleanup(src: int, expected: str) -> None:
    # Clean up only interrupted Storage.internal_write scratch files in
    # this private transaction directory. Never sweep user attachments.
    with os.scandir(src) as entries:
        for index, entry in enumerate(entries):
            if index >= 16:
                break
            if re.fullmatch(r"tmp-[a-f0-9-]{36}", entry.name) and entry.is_file(
                follow_symlinks=False
            ):
                # A fully flushed original may still have its temporary name.
                # Preserve it before cleanup if the worker died before link().
                info = entry.stat(follow_symlinks=False)
                if info.st_nlink == 1 and info.st_size <= MAX_BYTES:
                    try:
                        raw = _read(src, entry.name, expected)
                    except LoreError as exc:
                        if exc.code != "image_conflict":
                            raise
                    else:
                        if raw is not None:
                            try:
                                os.link(
                                    entry.name,
                                    "raw",
                                    src_dir_fd=src,
                                    dst_dir_fd=src,
                                    follow_symlinks=False,
                                )
                            except FileExistsError:
                                if _read(src, "raw", expected, linked=True) is None:
                                    raise _conflict() from None
                            os.fsync(src)
                os.unlink(entry.name, dir_fd=src)


def stage(storage: Storage, identity: str, raw: bytes, thumbnail: bytes) -> None:
    """Caller holds the vault lock and has persisted expected hashes in SQL."""
    folder = _folder(identity)
    with storage.directory(folder, create=True) as fd:
        _cleanup(fd, checksum(raw))
        disk = os.fstatvfs(fd)
        if (
            disk.f_bavail * disk.f_frsize
            < get_settings().image_min_free_bytes + len(raw) + len(thumbnail) + 65536
        ):
            raise LoreError("image_disk_full", "Kasada yeterli boş alan yok.", 507)
        _save(storage, folder, fd, "raw", raw)
        _save(storage, folder, fd, "thumb", thumbnail)


def _names(storage: Storage, record: dict[str, Any]) -> tuple[str, str, str]:
    identity = record["id"]
    _folder(identity)
    if storage.owner != record["owner_id"] or record["format"] not in FORMATS:
        raise _conflict()
    return f"{identity}.{record['format']}", f"{identity}.jpg", f"{identity}.md"


def _note(record: dict[str, Any], attachment: str) -> bytes:
    # Keep prose and prompts out of executable Markdown. Serialize metadata
    # as single-line JSON scalars/arrays compatible with YAML frontmatter.
    meta = {
        key: record[key]
        for key in (
            "id",
            "checksum",
            "width",
            "height",
            "format",
            "provider",
            "model",
            "created_at",
            "entity_ids",
            "reference_ids",
            "cost_micros",
        )
    }
    meta["initial_status"] = "draft"
    meta["sources"] = []
    links = []
    for source in record["sources"]:
        meta["sources"].append(
            {k: source[k] for k in ("entity_id", "revision", "checksum", "status")}
        )
        path = "/".join(parts(source["path"]))
        # Obsidian cannot unambiguously target every valid filesystem name.
        if re.fullmatch(r"[\w ./()'-]+\.md", path, re.IGNORECASE):
            links.append(f"- [[notes/{path[:-3]}]]")
    header = [f"{key}: {json.dumps(value, default=str)}" for key, value in meta.items()]
    return "\n".join(
        [
            "---",
            *header,
            "---",
            "",
            "# Görsel kaydı",
            "",
            f"![[Visuals/{attachment}]]",
            "",
            "## Kaynaklar",
            "",
            *links,
            "",
        ]
    ).encode()


def publish(storage: Storage, record: dict[str, Any]) -> None:
    """Caller holds the vault lock. Publish the note last, retry after any cut."""
    asset, thumb, note = _names(storage, record)
    folder = _folder(record["id"])
    markdown = _note(record, asset)
    with storage.directory(folder, create=True) as src:
        _cleanup(src, record["checksum"])
        _save(storage, folder, src, "note", markdown)
        for temp, dest, name, expected in (
            ("raw", ["Visuals"], asset, record["checksum"]),
            ("thumb", [".fantasy", "thumbnails"], thumb, record["thumbnail_checksum"]),
            ("note", ["Visuals"], note, checksum(markdown)),
        ):
            with storage.directory(dest, create=True) as dst:
                staged = _read(src, temp, expected, linked=True)
                if staged is not None:
                    try:
                        os.link(temp, name, src_dir_fd=src, dst_dir_fd=dst, follow_symlinks=False)
                    except FileExistsError:
                        pass
                if temp == "thumb" and staged is None and _read(dst, name, expected) is None:
                    # The worker may have died after persisting the original.
                    rebuilt = validate(media(storage, record))[3]
                    if checksum(rebuilt) != expected:
                        raise _conflict()
                    _save(storage, folder, src, temp, rebuilt)
                    os.link(temp, name, src_dir_fd=src, dst_dir_fd=dst, follow_symlinks=False)
                    staged = rebuilt
                if _read(dst, name, expected, linked=True) is None:
                    raise _conflict()
                target = os.stat(name, dir_fd=dst, follow_symlinks=False)
                if target.st_nlink != 1 and (
                    staged is None
                    or not os.path.samestat(
                        target, os.stat(temp, dir_fd=src, follow_symlinks=False)
                    )
                ):
                    raise _conflict()
                os.fsync(dst)
                if staged is not None:
                    os.unlink(temp, dir_fd=src)
                    os.fsync(src)
                if os.stat(name, dir_fd=dst, follow_symlinks=False).st_nlink != 1:
                    raise _conflict()


def media(storage: Storage, record: dict[str, Any], thumbnail: bool = False) -> bytes:
    asset, thumb, _ = _names(storage, record)
    with storage.directory([".fantasy", "thumbnails"] if thumbnail else ["Visuals"]) as fd:
        raw = _read(
            fd,
            thumb if thumbnail else asset,
            record["thumbnail_checksum" if thumbnail else "checksum"],
        )
        if raw is None:
            raise _conflict()
        return raw
