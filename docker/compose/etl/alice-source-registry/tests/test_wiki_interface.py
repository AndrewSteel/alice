"""Wiki access of the register (PROJ-129): atomic commit below wiki/, hand changes committed (never a stage
reset, never `manual`), journal recovery, reset for a rebuild, listing of due sources."""
import pytest

from app.gitrepo import PIPELINE_EMAILS
from app.wiki import WikiPathInvalid

from .conftest import git
from .test_registry import _done, register, stages


async def test_commit_is_one_commit_of_the_pipeline_author(reg, repo_dir):  # AK-1, AK-8
    res = await reg.wiki_commit({"wiki/organizations/a-1.md": "A\n", "wiki/contracts/b-2.md": "B\n"}, "wiki: x y")
    assert res["commit"] and res["files"] == 2
    assert git(repo_dir, "log", "-1", "--format=%an|%ae|%s") == "Alice ETL|etl@alice.invalid|wiki: x y\n"
    assert sorted(git(repo_dir, "show", "--name-only", "--format=", "HEAD").split()) == [
        "wiki/contracts/b-2.md", "wiki/organizations/a-1.md"]
    tree = (await reg.wiki_tree())["files"]
    assert sorted(tree) == ["wiki/contracts/b-2.md", "wiki/organizations/a-1.md"]
    assert (await reg.wiki_read(["wiki/contracts/b-2.md"]))["files"] == {"wiki/contracts/b-2.md": "B\n"}
    res = await reg.wiki_commit({"wiki/organizations/a-1.md": None}, "wiki: delete")
    assert res["commit"] and "wiki/organizations/a-1.md" not in (await reg.wiki_tree())["files"]
    assert (await reg.wiki_commit({"wiki/contracts/b-2.md": "B\n"}, "wiki: same"))["commit"] is None


@pytest.mark.parametrize("path", ["../x.md", "wiki/../x.md", "documents/x.md", "wiki/a.txt", "/wiki/a.md", "wiki//a.md"])
async def test_only_paths_below_wiki(reg, path):
    with pytest.raises(WikiPathInvalid):
        await reg.wiki_commit({path: "x"}, "bad")


async def test_hand_changes_are_committed_without_touching_sources(reg, repo_dir):  # AK-46, AK-54
    sid = (await register(reg))["id"]
    await _done(reg, sid, "extract", "database", "rag", "wiki")
    await reg.wiki_commit({"wiki/SCHEMA.md": "Regeln\n", "wiki/topics/t-1.md": "T\n"}, "wiki: init")
    (repo_dir / "wiki/SCHEMA.md").write_text("Neue Regeln\n")
    (repo_dir / "wiki/topics/t-1.md").write_text("T von Hand\n")
    (repo_dir / "wiki/topics/new-2.md").write_text("neu\n")
    result = await reg.scan()
    assert result["wiki"] == 3 and git(repo_dir, "status", "--porcelain") == ""
    subjects = git(repo_dir, "log", "-2", "--format=%an|%s").splitlines()
    assert "Alice Hand-Korrektur|manual: wiki/SCHEMA.md" in subjects and "Alice Hand-Korrektur|manual: wiki 2 files" in subjects
    st = await stages(reg, sid)
    assert st["wiki"]["state"] == "done" and st["rag"]["state"] == "done"  # no stage reset
    assert "manual" not in (await reg.read_document(sid))["frontmatter"] or (await reg.read_document(sid))["frontmatter"]["manual"] == []


async def test_failed_write_is_reverted_and_crash_is_recovered(reg, repo_dir):  # AK-42
    await reg.wiki_commit({"wiki/topics/t-1.md": "alt\n"}, "wiki: base")
    head = git(repo_dir, "rev-parse", "HEAD")
    real = reg.repo.write
    n = {"i": 0}

    def write(rel, text):
        if rel.startswith("wiki/"):
            n["i"] += 1
            if n["i"] == 2:
                raise OSError("disk full")
        return real(rel, text)

    reg.repo.write = write
    with pytest.raises(Exception):
        await reg.wiki_commit({"wiki/topics/t-1.md": "neu\n", "wiki/topics/t-2.md": "zwei\n", "wiki/topics/t-3.md": "drei\n"}, "wiki: x")
    reg.repo.write = real
    assert git(repo_dir, "rev-parse", "HEAD") == head and git(repo_dir, "status", "--porcelain") == ""
    assert (repo_dir / "wiki/topics/t-1.md").read_text() == "alt\n"
    # crash: the journal stays; recovery reverts the half written files
    (repo_dir / ".git/alice-wiki-journal.json").write_text('{"pending": ["wiki/topics/t-1.md", "wiki/topics/t-2.md"], "batched": []}')
    (repo_dir / "wiki/topics/t-1.md").write_text("halb\n")
    (repo_dir / "wiki/topics/t-2.md").write_text("halb\n")
    assert await reg.wiki_recover() == {"reverted": 2, "committed": 0}
    assert (repo_dir / "wiki/topics/t-1.md").read_text() == "alt\n" and not (repo_dir / "wiki/topics/t-2.md").exists()
    assert not (repo_dir / ".git/alice-wiki-journal.json").exists()


async def test_batch_commit_collects_ingests(reg, repo_dir):  # AK-38
    for i in range(3):
        res = await reg.wiki_commit({f"wiki/topics/t-{i}.md": f"{i}\n"}, "ignored", batch=True, key=f"src{i:09d}")
        assert res["batched"] and res["commit"] is None
    assert git(repo_dir, "status", "--porcelain").count("wiki/") >= 1
    await reg.scan()  # a running batch is not taken for hand changes
    assert not any(l.startswith("Alice Hand-Korrektur") for l in git(repo_dir, "log", "--format=%an").splitlines())
    await reg.flush_due(force=True)
    assert git(repo_dir, "log", "-1", "--format=%an|%s") == "Alice ETL|rebuild: wiki 3 sources\n"
    assert git(repo_dir, "status", "--porcelain") == "" and not (repo_dir / ".git/alice-wiki-journal.json").exists()


async def test_reset_keeps_schema_and_readme(reg, repo_dir):  # AK-47
    await reg.wiki_commit({"wiki/SCHEMA.md": "S\n", "wiki/README.md": "R\n", "wiki/index.md": "I\n",
                           "wiki/topics/t-1.md": "T\n"}, "wiki: init")
    res = await reg.wiki_reset()
    assert res["removed"] == 2 and set((await reg.wiki_tree())["files"]) == {"wiki/SCHEMA.md", "wiki/README.md"}
    assert git(repo_dir, "log", "-1", "--format=%an|%s") == "Alice ETL|wiki: reset for rebuild\n"


async def test_stage_ids_lists_due_sources(reg):
    a = (await register(reg))["id"]
    b = (await register(reg, h="sha256:" + "b" * 16, path="/nas/x/b.pdf"))["id"]
    await _done(reg, a, "wiki")
    assert (await reg.stage_ids("wiki", None, None, 100))["ids"] == [b]
    assert (await reg.stage_ids("wiki", ["email"], None, 100))["ids"] == []


async def test_tree_without_scan_changes_nothing_in_the_repo(reg, repo_dir):  # PROJ-131 AK-4
    await reg.wiki_commit({"wiki/topics/t-1.md": "T\n"}, "wiki: init")
    (repo_dir / "wiki/topics/t-1.md").write_text("T von Hand\n")
    head = git(repo_dir, "rev-parse", "HEAD")
    tree = await reg.wiki_tree(scan=False)
    assert "wiki/topics/t-1.md" in tree["files"] and git(repo_dir, "rev-parse", "HEAD") == head
    assert git(repo_dir, "status", "--porcelain").strip() == "M wiki/topics/t-1.md"


async def test_skipped_wiki_stage_is_reset_by_a_field_change(reg):  # AK-31
    sid = (await register(reg, kind="email", path=None, h="sha256:" + "c" * 16, **{})) if False else None
    sid = (await register(reg))["id"]
    token = (await reg.claim("wiki", 100, ["document"]))["items"][0]["token"]
    await reg.complete(sid, "wiki", token, skipped=True)
    assert (await stages(reg, sid))["wiki"]["state"] == "skipped"
    await reg.write_document(sid, stage="classify", fields={"category": "important"})
    assert (await stages(reg, sid))["wiki"]["state"] == "pending"
