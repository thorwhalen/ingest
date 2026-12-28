"""A raw place that is not committed is ignored by git whatever ``.gitignore`` it already had."""

import json
import shutil
import subprocess

import pytest

from ingest import guard, tools

WORK = {"rule": {"name": "ingest-demo"}, "items": [{
    "key": "ingest-demo/demo/m1", "context": "demo", "subscription": "demo",
    "message": {"id": "m1", "conversation": {"ref": "fake:example/demo"}, "author": {"handle": "ada", "channel": "fake"},
                "sent_at": "2031-03-04T09:30:00Z", "text": "The oven arrives Monday.", "url": "https://example.org/m1"},
}]}

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def loose(tmp_path, monkeypatch):
    (tmp_path / "loose.toml").write_text('name = "loose"\n[raw]\npath = "raw"\n')
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    (tmp_path / "raw").mkdir()
    return tmp_path


def _untracked(root):
    return _git(root, "status", "--porcelain", "--untracked-files=all", "--", "raw").splitlines()


@needs_git
@pytest.mark.parametrize("own", [".DS_Store\n", "*.tmp", "*\n!*.json\n!*/\n", "# kept\r\n.DS_Store\r\n"])
def test_a_place_with_its_own_gitignore_is_still_kept_out_of_git(loose, own):
    _git(loose, "init", "-q")
    (loose / "raw" / ".gitignore").write_text(own, newline="")
    assert tools.take("loose", payload=json.dumps(WORK))["ok"]
    assert _untracked(loose) == []
    kept = (loose / "raw" / ".gitignore").read_bytes().decode()
    assert kept.startswith(own)  # the place's own lines stay


def test_ignores_all():
    assert guard.ignores_all("*\n") and guard.ignores_all("# x\n.DS_Store\n*\n.DS_Store\n")
    assert not guard.ignores_all(".DS_Store\n") and not guard.ignores_all("")
    assert not guard.ignores_all("*\n!keep.md\n")  # a later exception lets a file in
    assert not guard.ignores_all(" * \n") and not guard.ignores_all("\\*\n")
    assert guard.ignores_all("* \n") and guard.ignores_all("*\r\n") and guard.ignores_all("\ufeff*\n")
    for line in ("*\t", "*\r ", "*\r\r", "*\t\r", "*\\ "):  # git reads none of these as everything
        assert not guard.ignores_all(line + "\n"), repr(line)


@needs_git
@pytest.mark.parametrize("line", ["*\t\n", "*\r \n", "*\r\r\n"])
def test_a_line_git_does_not_read_as_everything_is_not_taken_for_it(loose, line):
    _git(loose, "init", "-q")
    (loose / "raw" / ".gitignore").write_bytes(line.encode())
    assert tools.take("loose", payload=json.dumps(WORK))["ok"]
    assert _untracked(loose) == []


def test_a_linked_or_folder_gitignore_is_refused(loose):
    elsewhere = loose / "shared.gitignore"
    elsewhere.write_text("*\n")
    link = loose / "raw" / ".gitignore"
    try:
        link.symlink_to(elsewhere)
    except OSError:
        pytest.skip("no symlinks here")
    out = tools.take("loose", payload=json.dumps(WORK))
    assert not out["ok"] and out["error_kind"] == "unsafe_place"
    assert elsewhere.read_text() == "*\n"
    link.unlink()
    link.mkdir()
    out = tools.take("loose", payload=json.dumps(WORK))
    assert not out["ok"] and out["error_kind"] == "unsafe_place"


def test_a_gitignore_that_ignores_all_already_is_left_as_it_is(loose):
    (loose / "raw" / ".gitignore").write_text("*\n")
    assert tools.take("loose", payload=json.dumps(WORK))["ok"]
    assert (loose / "raw" / ".gitignore").read_text() == "*\n"
