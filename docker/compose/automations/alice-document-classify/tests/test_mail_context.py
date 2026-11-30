"""PROJ-124: classification of mail attachments with the mail context (AK-24–27)."""
from app.worker import Worker

from .conftest import drain


def _mail(registry, sid, subject, date, sender=None, text="Geheimer Mailtext 4711"):
    registry.docs[sid] = {"id": sid, "content": f"**Von:** x\n\n{text}\n",
                          "frontmatter": {"id": sid, "kind": "email", "title": subject, "date": date,
                                          "captured": date,
                                          "from": sender or {"name": "Stadtwerke", "address": "info@stadtwerke.invalid"}}}


async def _run(settings, registry, classifier):
    await drain(Worker(settings, registry, classifier))


async def test_prompt_contains_mail_context_not_mail_text(settings, registry, classifier, gateway):  # AK-24
    _mail(registry, "mailaaaaaaaa", "Ihre Rechnung Oktober", "2026-01-15T08:30:00+00:00")
    registry.add("attaaaaaaaaa", content="Scan Seite 1", title="scan0001.pdf", parents=["mailaaaaaaaa"])
    await _run(settings, registry, classifier)
    assert registry.state["attaaaaaaaaa"] == "done"
    for task in ("classify", "extract"):
        user = gateway.calls(task)[0]["user"]
        assert "Subject: Ihre Rechnung Oktober" in user
        assert "From: Stadtwerke <info@stadtwerke.invalid>" in user
        assert "Date: 2026-01-15 09:30" in user  # local time (Europe/Berlin)
        assert "Geheimer Mailtext" not in user
        assert user.index("Scan Seite 1") < user.index("<mail>")  # document text first, hint after it


async def test_oldest_mail_is_used(settings, registry, classifier, gateway):  # AK-25
    _mail(registry, "mailnewaaaaa", "AW: Vertrag", "2026-03-01T10:00:00+00:00")
    _mail(registry, "mailoldaaaaa", "Vertrag", "2026-02-01T10:00:00+00:00")
    registry.add("attaaaaaaaaa", title="vertrag.pdf", parents=["mailnewaaaaa", "mailoldaaaaa"])
    await _run(settings, registry, classifier)
    user = gateway.calls("classify")[0]["user"]
    assert "Subject: Vertrag\n" in user and "AW: Vertrag" not in user


async def test_unreadable_mail_runs_without_context(settings, registry, classifier, gateway):  # AK-26
    registry.add("attaaaaaaaaa", title="scan.pdf", parents=["mailgoneaaaa"])  # not in the fake register
    await _run(settings, registry, classifier)
    assert registry.state["attaaaaaaaaa"] == "done"
    assert "<mail>" not in gateway.calls("classify")[0]["user"]


async def test_without_parents_prompt_unchanged(settings, registry, classifier, gateway):  # AK-27
    from app import prompts

    registry.add("docaaaaaaaaa", content="Rechnung Nr. 1", title="rechnung.pdf")
    await _run(settings, registry, classifier)
    sys_c, user_c = prompts.classify("Rechnung Nr. 1", "de")
    call = gateway.calls("classify")[0]
    assert call["user"] == user_c and call["system"] == sys_c
    assert prompts.mail_hint(None) == "" and prompts.mail_hint({}) == ""


async def test_title_prefix_is_oldest_mail_date(settings, registry, classifier, gateway):  # AK-51
    _mail(registry, "mailnewaaaaa", "AW: Rechnung", "2015-01-02T07:00:00+00:00")
    _mail(registry, "mailoldaaaaa", "Rechnung", "2014-07-31T14:06:22+00:00")
    registry.add("attaaaaaaaaa", title="rechnung.pdf", parents=["mailnewaaaaa", "mailoldaaaaa"],
                 modified="2026-11-27T09:00:00+00:00")
    await _run(settings, registry, classifier)
    assert registry.written["attaaaaaaaaa"]["fields"]["title"].startswith("2014-07-31 16.06.22 ")  # Berlin


async def test_attachment_also_on_nas_uses_mail_date(settings, registry, classifier, gateway):  # AK-52
    _mail(registry, "mailaaaaaaaa", "Flyer", "2014-07-31T14:06:22+00:00")
    registry.add("attaaaaaaaaa", title="flyer.pdf", parents=["mailaaaaaaaa"], modified="2025-10-19T14:39:41+00:00",
                 locations=[{"path": "/mnt/nas/ai/mail/x/flyer.pdf"}, {"path": "/mnt/nas/share/flyer.pdf"}])
    await _run(settings, registry, classifier)
    assert registry.written["attaaaaaaaaa"]["fields"]["title"].startswith("2014-07-31 16.06.22 ")


async def test_mail_without_date_falls_back_to_modified(settings, registry, classifier, gateway):  # EC-16
    _mail(registry, "mailaaaaaaaa", "Ohne Datum", None)
    registry.add("attaaaaaaaaa", title="scan.pdf", parents=["mailaaaaaaaa"])
    await _run(settings, registry, classifier)
    assert registry.written["attaaaaaaaaa"]["fields"]["title"].startswith("2026-10-14 09.32.11 ")


async def test_existing_titles_corrected_once(settings, registry, classifier, gateway):  # AK-53
    from .conftest import frontmatter

    _mail(registry, "mailaaaaaaaa", "Rechnung", "2014-07-31T14:06:22+00:00")
    for sid, title, manual in (("attaaaaaaaaa", "2026-11-27 10.00.00 Rechnung Stadtwerke Juli 2014", []),
                               ("attbbbbbbbbb", "2026-11-27 10.00.00 Von Hand", ["title"]),
                               ("attccccccccc", "2014-07-31 16.06.22 Schon richtig", [])):
        registry.docs[sid] = {"id": sid, "content": "x", "frontmatter": frontmatter(
            id=sid, title=title, manual=manual, parents=["mailaaaaaaaa"])}
    registry.classified = ["attaaaaaaaaa", "attbbbbbbbbb", "attccccccccc", "attgoneaaaaa"]
    w = Worker(settings, registry, classifier)
    assert await w.fix_attachment_titles() == 1
    assert registry.written["attaaaaaaaaa"]["fields"] == {"title": "2014-07-31 16.06.22 Rechnung Stadtwerke Juli 2014"}
    assert registry.written["attaaaaaaaaa"]["token"] is None and registry.written["attaaaaaaaaa"]["batch"]
    assert set(registry.written) == {"attaaaaaaaaa"} and gateway.calls("classify") == []
    registry.docs["attaaaaaaaaa"]["frontmatter"]["title"] = registry.written["attaaaaaaaaa"]["fields"]["title"]
    registry.written.clear()
    assert await w.fix_attachment_titles() == 0 and registry.written == {}


async def test_same_title_for_two_attachments_of_one_mail(settings, registry, classifier, gateway):  # AK-54
    _mail(registry, "mailaaaaaaaa", "Zwei Rechnungen", "2014-07-31T14:06:22+00:00")
    registry.add("attaaaaaaaaa", title="a.pdf", parents=["mailaaaaaaaa"])
    registry.add("attbbbbbbbbb", title="b.pdf", parents=["mailaaaaaaaa"])
    await _run(settings, registry, classifier)
    titles = {registry.written[s]["fields"]["title"] for s in ("attaaaaaaaaa", "attbbbbbbbbb")}
    assert len(titles) == 1 and next(iter(titles)).startswith("2014-07-31 16.06.22 ")
