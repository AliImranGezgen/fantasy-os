from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml
from PIL import Image, PngImagePlugin

from app.lore.document import LoreError, checksum
from app.lore.storage import Storage
from app.visual import storage
from app.visual.storage import MAX_BYTES, media, publish, stage, validate


def picture(fmt="PNG", size=(640, 160), **kwargs):
    buf = BytesIO()
    with Image.new("RGB", size, "#467783") as image:
        image.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_decodes_and_scales_single_frames(fmt):
    kind, w, h, thumb = validate(picture(fmt))
    assert (kind, w, h) == (fmt.lower(), 640, 160)
    with Image.open(BytesIO(thumb)) as preview:
        assert (preview.format, preview.size) == ("JPEG", (320, 80))
        assert not preview.getexif()


def test_invalid_signatures_limits_and_frames():
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("notes", "do not inflate", zip=True)
    raw = picture()
    corrupt = bytearray(raw)
    corrupt[-17] ^= 1
    invalid = [
        b"<svg/>",
        b"\xff\xd8\xffgarbage\xff\xd9",
        b"RIFF\x04\x00\x00\x00WEBP",
        b"x" * (MAX_BYTES + 1),
        raw + b"junk",
        raw[:-4],
        bytes(corrupt),
        picture(size=(4100, 1)),
        picture(size=(2049, 2049)),
        picture(pnginfo=metadata),
        picture(save_all=True, append_images=[Image.new("RGB", (640, 160), "white")]),
    ]
    for blob in invalid:
        with pytest.raises(LoreError) as err:
            validate(blob)
        assert err.value.status in (413, 422)


@pytest.fixture
def transaction(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "get_settings", lambda: SimpleNamespace(image_min_free_bytes=0))
    vault = Storage(str(tmp_path.resolve()), "author")
    raw = picture()
    fmt, w, h, thumb = validate(raw)
    entity = str(uuid4())
    source = dict(
        entity_id=entity,
        status="canon",
        revision=str(uuid4()),
        checksum=checksum(b"test"),
        path="canon/İz sürücü.md",
    )
    record = dict(
        id=str(uuid4()),
        owner_id="author",
        format=fmt,
        width=w,
        height=h,
        provider="upload",
        model=None,
        created_at="2026-01-01T00:00:00Z",
        checksum=checksum(raw),
        thumbnail_checksum=checksum(thumb),
        entity_ids=[entity],
        reference_ids=[],
        cost_micros=0,
        sources=[source],
        original="![[secret.md]]",
    )
    with vault.lock():
        yield vault, record, raw, thumb


def test_publish_idempotence_and_obsidian(transaction, tmp_path):
    vault, r, raw, thumb = transaction
    identity = r["id"]
    stage(vault, identity, raw, thumb)
    stage(vault, identity, raw, thumb)
    publish(vault, r)
    visual = tmp_path / "author" / "Visuals"
    note = visual / f"{identity}.md"
    saved = note.stat()
    text = note.read_text()
    assert "[[notes/canon/İz sürücü]]" in text
    assert f"![[Visuals/{identity}.png]]" in text and "secret" not in text
    header = yaml.safe_load(text.split("---")[1])
    assert header["initial_status"] == "draft"
    assert header["sources"][0]["revision"] == r["sources"][0]["revision"]
    assert header["checksum"] == checksum(raw)
    publish(vault, r)
    assert saved.st_ino == note.stat().st_ino
    assert media(vault, r) == raw and media(vault, r, True) == thumb
    assert not vault.scan(3)
    note.write_text("Kendi kaydım")
    with pytest.raises(LoreError):
        publish(vault, r)
    assert note.read_text() == "Kendi kaydım"


@pytest.mark.parametrize("cut", ["raw", "thumb", "note"])
def test_resume_after_link_before_cleanup(transaction, tmp_path, monkeypatch, cut):
    vault, r, raw, thumb = transaction
    stage(vault, r["id"], raw, thumb)
    original = storage.os.unlink

    def stop(name, *args, **kwargs):
        if name == cut:
            raise InterruptedError()
        original(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(storage.os, "unlink", stop)
        with pytest.raises(LoreError):
            publish(vault, r)
    publish(vault, r)
    assert media(vault, r) == raw and media(vault, r, True) == thumb
    assert not list((tmp_path / "author" / ".fantasy" / "visuals" / r["id"]).iterdir())


def test_rebuild_interrupted_thumbnail(transaction, tmp_path):
    vault, r, raw, thumb = transaction
    folder = tmp_path / "author" / ".fantasy" / "visuals" / r["id"]
    folder.mkdir(parents=True)
    (folder / "raw").write_bytes(raw)
    scratch = folder / f"tmp-{uuid4()}"
    scratch.write_bytes(b"partial")
    publish(vault, r)
    assert media(vault, r, True) == thumb and not scratch.exists()


def test_conflict_preserves_evidence_and_isolation(transaction, tmp_path):
    vault, r, raw, thumb = transaction
    stage(vault, r["id"], raw, thumb)
    dest = tmp_path / "author" / "Visuals"
    dest.mkdir()
    existing = dest / (r["id"] + ".png")
    existing.write_bytes(b"external changes")
    with pytest.raises(LoreError):
        publish(vault, r)
    assert existing.read_bytes() == b"external changes"
    assert (tmp_path / "author" / ".fantasy" / "visuals" / r["id"] / "raw").read_bytes() == raw
    with pytest.raises(LoreError):
        media(vault, r)
    with pytest.raises(LoreError):
        publish(Storage(str(tmp_path.resolve()), "someone"), r)
    with pytest.raises(LoreError):
        stage(vault, "../wrong", raw, thumb)
    with pytest.raises(LoreError):
        media(vault, {**r, "format": "png/../../other"})


@pytest.mark.parametrize("where", ["folder", "attachment", "staged"])
def test_symlink_refusal(transaction, tmp_path, where):
    vault, r, raw, thumb = transaction
    target = tmp_path / "outside"
    target.mkdir()
    secret = target / "secret"
    secret.write_bytes(raw)
    dest = tmp_path / "author" / "Visuals"
    if where == "folder":
        dest.symlink_to(target)
    elif where == "attachment":
        dest.mkdir()
        (dest / (r["id"] + ".png")).symlink_to(secret)
    else:
        folder = tmp_path / "author" / ".fantasy" / "visuals" / r["id"]
        folder.mkdir(parents=True)
        (folder / "raw").symlink_to(secret)
    with pytest.raises(LoreError):
        stage(vault, r["id"], raw, thumb)
        publish(vault, r)
    with pytest.raises(LoreError):
        media(vault, r)
    assert list(target.iterdir()) == [secret] and secret.read_bytes() == raw


def test_disk_floor_and_untrusted_link(transaction, monkeypatch, tmp_path):
    vault, r, raw, thumb = transaction
    with monkeypatch.context() as patch:
        patch.setattr(storage, "get_settings", lambda: SimpleNamespace(image_min_free_bytes=2**62))
        with pytest.raises(LoreError) as err:
            stage(vault, r["id"], raw, thumb)
        assert err.value.status == 507
    stage(vault, r["id"], raw, thumb)
    r["sources"][0]["path"] = "malicious]] ![[secret.md"
    publish(vault, r)
    text = (tmp_path / "author" / "Visuals" / (r["id"] + ".md")).read_text()
    assert "secret" not in text and r["entity_ids"][0] in text


def test_resume_staged_original_with_scratch_name(transaction, tmp_path):
    vault, r, raw, thumb = transaction
    folder = tmp_path / "author" / ".fantasy" / "visuals" / r["id"]
    folder.mkdir(parents=True)
    (folder / f"tmp-{uuid4()}").write_bytes(raw)
    publish(vault, r)
    assert media(vault, r) == raw and media(vault, r, True) == thumb
    assert not list(folder.iterdir())


def test_external_hard_link_is_not_media(transaction, tmp_path):
    vault, r, raw, thumb = transaction
    stage(vault, r["id"], raw, thumb)
    dest = tmp_path / "author" / "Visuals"
    dest.mkdir()
    secret = tmp_path / "external"
    secret.write_bytes(raw)
    (dest / (r["id"] + ".png")).hardlink_to(secret)
    with pytest.raises(LoreError):
        publish(vault, r)
    with pytest.raises(LoreError):
        media(vault, r)
    assert secret.read_bytes() == raw
    assert (tmp_path / "author" / ".fantasy" / "visuals" / r["id"] / "raw").read_bytes() == raw
