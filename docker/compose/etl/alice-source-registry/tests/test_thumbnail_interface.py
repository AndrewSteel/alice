"""Stage `thumbnail` (PROJ-126): a mail goes back to pending when its subject (`title`) or content part
changes (by hand or by a stage); other frontmatter fields and documents/images never reset it."""
from datetime import datetime, timezone

from .test_registry import _done, register, stages

NOV = datetime(2026, 11, 5, 10, 0, tzinfo=timezone.utc)


async def _mail(reg, n="m"):
    sid = (await reg.register(kind="email", hash="mid:" + n * 16, title=f"Mail {n}",
                              location={"mailbox": "inbox", "message_id": f"<{n}@example.invalid>"},
                              captured=NOV))["id"]
    await reg.write_document(sid, stage="extract", fields={"category": "Wichtig"}, content="Hallo,\n\nText.\n")
    return sid


async def _hand_edit(reg, repo_dir, sid, old, new):
    path = repo_dir / (await reg.get_source(sid))["path"]
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    await reg.scan()


async def test_stage_reset_rules(reg):
    st = {s["name"]: s for s in await reg.list_stages()}
    assert st["thumbnail"]["resets_on_fields"] == ["title", "content"]
    assert st["thumbnail"]["reset_kinds"] == ["email"]
    assert st["classify"]["reset_kinds"] == []


async def test_mail_subject_by_hand_resets_thumbnail(reg, repo_dir):  # AK-25
    sid = await _mail(reg)
    await _done(reg, sid, "thumbnail")
    await _hand_edit(reg, repo_dir, sid, "title: Mail m", "title: Neuer Betreff")
    assert (await stages(reg, sid))["thumbnail"]["state"] == "pending"


async def test_mail_content_by_hand_resets_thumbnail(reg, repo_dir):  # AK-25
    sid = await _mail(reg)
    await _done(reg, sid, "thumbnail")
    await _hand_edit(reg, repo_dir, sid, "Text.", "Korrigierter Text.")
    assert (await stages(reg, sid))["thumbnail"]["state"] == "pending"


async def test_mail_category_keeps_thumbnail(reg, repo_dir):  # AK-26
    sid = await _mail(reg)
    await _done(reg, sid, "thumbnail")
    await _hand_edit(reg, repo_dir, sid, "category: Wichtig", "category: Werbung")
    assert (await stages(reg, sid))["thumbnail"]["state"] == "done"


async def test_document_title_and_content_keep_thumbnail(reg):  # spec: documents get their thumbnail once
    sid = (await register(reg))["id"]
    await _done(reg, sid, "extract", "thumbnail")
    await reg.write_document(sid, stage="classify", fields={"title": "2026-11-05 Rechnung"}, content="Neu")
    assert (await stages(reg, sid))["thumbnail"]["state"] == "done"
