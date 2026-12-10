from __future__ import annotations

import fcntl
import json
import os
import re
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.lore.document import MAX_DOCUMENT, LoreError, checksum


def parts(path: str) -> list[str]:
    result = path.split("/")
    if (
        len(path) > 500
        or not path
        or "\\" in path
        or "\x00" in path
        or any(
            not p or p in {".", ".."} or p.startswith(".") or len(p.encode()) > 240 for p in result
        )
    ):
        raise LoreError("unsafe_path", "Güvenli bir göreli dosya yolu gerekiyor.", 422)
    return result


class Storage:
    """All descriptors use NOFOLLOW. The configured host root must already exist."""

    def __init__(self, root: str, owner: str):
        if not re.fullmatch(r"[a-zA-Z0-9-]{1,64}", owner):
            raise LoreError("owner", "Geçersiz kullanıcı kimliği.", 422)
        base = Path(root)
        if not base.is_absolute() or base.resolve() != base or not base.is_dir():
            raise LoreError(
                "storage_unavailable", "Kasa kökü güvenli veya kullanılabilir değil.", 503
            )
        if base.stat().st_mode & 0o022:
            raise LoreError(
                "unsafe_storage", "Kasa kökü başkaları tarafından yazılabilir olamaz.", 503
            )
        from app.config import get_settings

        if get_settings().environment == "production" and base.stat().st_mode & 0o077:
            raise LoreError("unsafe_storage", "Üretim kasası izinleri 0700 olmalıdır.", 503)
        self.root, self.owner = base, owner

    @contextmanager
    def directory(self, path: list[str], *, create: bool = False) -> Iterator[int]:
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
        try:
            for component in self.root.parts[1:]:
                child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
        except OSError as exc:
            os.close(fd)
            raise LoreError("unsafe_storage", "Kasa kökü güvenli değil.", 409) from exc
        try:
            for component in [self.owner, *path]:
                if create:
                    try:
                        os.mkdir(component, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            yield fd
        except FileExistsError:
            raise
        except OSError as exc:
            raise LoreError(
                "unsafe_storage", "Kasa yolu güvenli değil veya erişilemiyor.", 409
            ) from exc
        finally:
            os.close(fd)

    @contextmanager
    def lock(self, *, shared: bool = False) -> Iterator[None]:
        with self.directory([".fantasy"], create=True) as fd:
            lock = os.open("writer.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            try:
                deadline = time.monotonic() + 3
                while True:
                    try:
                        mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
                        fcntl.flock(lock, mode | fcntl.LOCK_NB)
                        break
                    except BlockingIOError as exc:
                        if time.monotonic() >= deadline:
                            raise LoreError("writer_busy", "Kasa yazıcısı meşgul.", 409) from exc
                        time.sleep(0.02)
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
                os.close(lock)

    def read(self, path: str, *, internal: bool = False) -> bytes:
        components = path.split("/") if internal else ["notes", *parts(path)]
        with self.directory(components[:-1]) as fd:
            try:
                file = os.open(
                    components[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
                )
            except FileNotFoundError as exc:
                raise LoreError("not_found", "Belge bulunamadı.", 404) from exc
            try:
                info = os.fstat(file)
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_DOCUMENT * 3:
                    raise LoreError("unsafe_file", "Dosya türü veya boyutu desteklenmiyor.", 422)
                with os.fdopen(file, "rb", closefd=False) as stream:
                    return stream.read(MAX_DOCUMENT * 3 + 1)
            finally:
                os.close(file)

    def internal_write(self, path: str, raw: bytes, *, replace: bool = False) -> None:
        components = path.split("/")
        with self.directory(components[:-1], create=True) as fd:
            temp = f"tmp-{uuid4()}"
            handle = os.open(
                temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd
            )
            try:
                with os.fdopen(handle, "wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                if replace:
                    os.replace(temp, components[-1], src_dir_fd=fd, dst_dir_fd=fd)
                else:
                    os.link(
                        temp, components[-1], src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False
                    )
                os.fsync(fd)
            finally:
                try:
                    os.unlink(temp, dir_fd=fd)
                except FileNotFoundError:
                    pass

    def json_write(self, path: str, data: dict[str, Any]) -> None:
        self.internal_write(path, json.dumps(data, ensure_ascii=False).encode(), replace=True)

    def publish(
        self, target: str, raw: bytes, old: str | None, expected_hash: str | None, transaction: str
    ) -> None:
        """No-clobber publication: preserve moved inode before publishing new bytes.

        A short absent-path interval is deliberate: never replace an uncooperative
        editor's new inode. The durable journal allows restart recovery.
        """
        target_parts = parts(target)
        stage = f".fantasy/transactions/{transaction}.new"
        self.internal_write(stage, raw)
        held = f"{transaction}.old"
        with self.directory([".fantasy", "transactions"]) as recovery:
            if old:
                old_parts = parts(old)
                with self.directory(["notes", *old_parts[:-1]]) as source:
                    os.rename(old_parts[-1], held, src_dir_fd=source, dst_dir_fd=recovery)
                    os.fsync(source)
                    os.fsync(recovery)
                actual = self.read(f".fantasy/transactions/{held}", internal=True)
                if checksum(actual) != expected_hash:
                    self.restore_held(old, transaction)
                    raise LoreError(
                        "external_conflict", "Harici değişiklik korundu; yeniden inceleyin."
                    )
            try:
                with self.directory(["notes", *target_parts[:-1]], create=True) as dest:
                    os.link(
                        f"{transaction}.new",
                        target_parts[-1],
                        src_dir_fd=recovery,
                        dst_dir_fd=dest,
                        follow_symlinks=False,
                    )
                    os.fsync(dest)
            except (OSError, LoreError) as exc:
                if old:
                    self.restore_held(old, transaction)
                raise LoreError(
                    "write_conflict", "Yazma tamamlanamadı; kurtarma kopyası korundu."
                ) from exc

    def restore_held(self, path: str, transaction: str) -> None:
        components = parts(path)
        with self.directory([".fantasy", "transactions"]) as source:
            with self.directory(["notes", *components[:-1]], create=True) as dest:
                try:
                    os.link(
                        f"{transaction}.old",
                        components[-1],
                        src_dir_fd=source,
                        dst_dir_fd=dest,
                        follow_symlinks=False,
                    )
                    os.fsync(dest)
                except FileExistsError:
                    pass  # An external replacement wins; held bytes remain recoverable.

    def scan(self, max_files: int) -> list[str]:
        files: list[str] = []
        try:
            with self.directory(["notes"]) as root:
                self._walk(root, "", files, max_files, [0, 0])
        except LoreError:
            if not (self.root / self.owner / "notes").exists():
                return []
            raise
        return files

    def _walk(
        self, fd: int, prefix: str, files: list[str], maximum: int, visited: list[int]
    ) -> None:
        if prefix.count("/") > 20:
            raise LoreError("scan_limit", "Kasa klasör derinliği sınırı aşıldı.", 413)
        for name in sorted(os.listdir(fd)):
            visited[0] += 1
            if visited[0] > max(64, maximum * 2):
                raise LoreError("scan_limit", "Kasa girdi sınırı aşıldı.", 413)
            if name.startswith("."):
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            path = prefix + name
            if stat.S_ISLNK(info.st_mode):
                raise LoreError("symlink", "Sembolik bağlantı içeren kasa taranamaz.", 422)
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    self._walk(child, path + "/", files, maximum, visited)
                finally:
                    os.close(child)
            elif name.lower().endswith(".md"):
                from app.config import get_settings

                visited[1] += info.st_size
                if visited[1] > get_settings().vault_scan_max_bytes:
                    raise LoreError("scan_limit", "Kasa toplam tarama boyutu sınırı aşıldı.", 413)
                files.append(path)
                if len(files) > maximum:
                    raise LoreError("scan_limit", "Kasa tarama sınırı aşıldı.", 413)
