# SPDX-License-Identifier: MIT
"""Uploads: what an app's users send is checked, stored once, and waits for a job that a person starts."""

import asyncio
import hashlib
import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import anyio
import pytest
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.testclient import TestClient

from ingest import __main__ as cli
from ingest import guard, record, tools, uploads
from ingest.intake import Limits
from ingest.items import OverQuota
from ingest.web import upload_route

PDF, PNG = b"%PDF-1.7 the autumn menu", b"\x89PNG\r\n\x1a\n an oven"
PROFILE = 'name = "demo"\n[raw]\npath = "comms"\n'


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    _limits(tmp_path, "")
    return tmp_path


def _limits(hub, text):
    (hub / "demo.toml").write_text(PROFILE + ("[limits]\n" + text if text else ""), encoding="utf-8")


def _signed_in(request):
    return request.headers.get("x-test-user")


def _client(who=_signed_in, **kw):
    return TestClient(Starlette(routes=[upload_route("/uploads", "demo", who=who, **kw)]))


def _send(client, data=PDF, name="menu.pdf", user="ada", **headers):
    named = {} if name is None else {"X-File-Name": quote(name)}
    signed = {} if user is None else {"X-Test-User": user}
    return client.post("/uploads", content=data, headers={**named, **signed, **headers})


def _mine(client, user="ada"):
    return client.get("/uploads", headers={"X-Test-User": user}).json()["uploads"]


def _contents(hub):
    return sorted(p for p in (hub / "state" / "demo" / "uploads" / "content").rglob("*") if p.is_file())


def _run(capsys, *args):
    with pytest.raises(SystemExit) as done:
        cli.main(list(args))
    assert not done.value.code
    return capsys.readouterr().out


# --------------------------------------------------------------------- the whole way


def test_an_upload_is_stored_once_waits_and_is_filed_by_the_job(hub, capsys):
    client = _client()
    first, second = _send(client), _send(client, name="the same again.pdf")
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json() == second.json() and len(_contents(hub)) == 1
    assert [(u["name"], u["state"]) for u in _mine(client)] == [("menu.pdf", "waiting")]
    assert not (hub / "comms").exists()  # the request files nothing

    waits = tools.uploads("demo")
    assert [(u["who"], u["name"]) for u in waits["uploads"]] == [("ada", "menu.pdf")]
    assert "1 upload(s) filed" in _run(capsys, "take-uploads", "demo")

    (pending,) = tools.pending("demo")["records"]
    assert (hub / "comms" / pending["id"] / "upload.pdf").read_bytes() == PDF
    assert tools.usage("demo")["by_who"] == {"ada": {"received": 1, "bytes": len(PDF)}}
    assert [u["state"] for u in _mine(client)] == ["taken"] and not _contents(hub)
    # taken is not forgotten: it does not come in, or wait, a second time
    assert _send(client).status_code == 200 and not _contents(hub)
    assert tools.take_uploads("demo")["records"] == [] and len(tools.pending("demo")["records"]) == 1


def test_a_queue_of_the_apps_own(hub):
    queue = {}
    client = _client(queue=queue)
    assert _send(client).status_code == 201 and len(queue) == 3
    assert tools.uploads("demo")["uploads"] == []
    assert len(tools.take_uploads("demo", queue=queue)["records"]) == 1
    assert sorted(k.split("/")[0] for k in queue) == ["days", "people"]


def test_a_queue_in_another_folder(hub, capsys):
    client = _client(queue=str(hub / "q"))
    assert _send(client).status_code == 201 and not _contents(hub)
    assert "1 upload(s) waiting" in _run(capsys, "uploads", "demo", "--queue", str(hub / "q"))
    assert "1 upload(s) filed" in _run(capsys, "take-uploads", "demo", "--queue", str(hub / "q"))


# ---------------------------------------------------------------------- the sign-in


@pytest.mark.parametrize("nobody", [None, ""])
def test_without_a_sign_in_nothing_is_taken_or_told(hub, nobody):
    client = _client(who=lambda request: nobody)
    assert _send(client).json()["error"] == "signed_out"
    assert client.get("/uploads").status_code == 401
    assert not _contents(hub)


def test_the_sign_in_check_cannot_be_left_out(hub):
    with pytest.raises(TypeError, match="who"):
        upload_route("/uploads", "demo")


@pytest.mark.parametrize("said", [True, False, {"id": 1}, b"ada"])
def test_a_check_that_does_not_say_who_takes_nothing(hub, said):
    with pytest.raises(TypeError, match="id of the person"):
        _send(_client(who=lambda request: said))
    assert not _contents(hub)


def test_the_check_may_be_async_or_refuse_in_its_own_way(hub):
    async def who(request):
        if request.headers.get("x-test-user") != "7":
            raise HTTPException(403)
        return 7

    client = _client(who=who)
    assert _send(client).status_code == 403
    assert _send(client, user="7").status_code == 201
    assert tools.uploads("demo")["uploads"][0]["who"] == "7"


def test_the_check_may_wait_without_holding_up_the_app(hub):
    def who(request):
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        return "ada"

    assert _send(_client(who=who)).status_code == 201


def test_no_answer_is_kept_by_a_browser_or_a_proxy(hub):
    client = _client()
    answers = [_send(client), _send(client, user=None), _send(client, name="a.exe")]
    answers.append(client.get("/uploads", headers={"X-Test-User": "ada"}))
    assert {a.headers["cache-control"] for a in answers} == {"no-store"}


def test_one_upload_of_a_person_at_a_time_is_read(hub):
    route, going, most = upload_route("/uploads", "demo", who=_signed_in), {}, {}

    def person(user, n):
        async def receive():
            going[user] = going.get(user, 0) + 1
            most[user] = max(most.get(user, 0), going[user])
            await anyio.sleep(0.02)
            going[user] -= 1
            return {"type": "http.request", "body": PDF + b"%d" % n, "more_body": False}

        async def send(message):
            pass

        headers = [(b"x-file-name", b"a.pdf"), (b"x-test-user", user.encode())]
        scope = {"type": "http", "method": "POST", "path": "/uploads", "headers": headers, "query_string": b""}
        return scope, receive, send

    async def all_at_once():
        app = Starlette(routes=[route])
        async with anyio.create_task_group() as tasks:
            for n in range(4):
                tasks.start_soon(app, *person("ada", n))

    anyio.run(all_at_once)
    assert most == {"ada": 1} and len(_contents(hub)) == 4


def test_nobody_learns_what_another_sent(hub):
    client = _client()
    assert _send(client).status_code == 201
    assert _mine(client, "bob") == []
    assert _send(client, user="bob").status_code == 201  # as if nobody had sent it
    said = _send(client, user="bob").json()
    assert "ada" not in json.dumps(said) and set(said) == {"id", "name", "bytes", "at", "state"}


def test_no_answer_holds_the_content_or_the_record(hub):
    client = _client()
    uid = _send(client).json()["id"]
    tools.take_uploads("demo")
    assert "record" not in _mine(client)[0]
    for path in (f"/uploads/{uid}", f"/uploads/{uid}/content", "/uploads/../demo.toml"):
        assert client.get(path, headers={"X-Test-User": "ada"}).status_code == 404


def test_another_site_cannot_upload_for_a_visitor(hub):
    # what a page elsewhere can send without asking the browser: no header of its own
    client = _client()
    r = _send(client, name=None, **{"Content-Type": "text/plain"})
    assert r.json()["error"] == "no_name"
    asked = client.options("/uploads", headers={"Access-Control-Request-Headers": "x-file-name"})
    assert asked.status_code == 405 and "access-control-allow-origin" not in asked.headers


# ------------------------------------------------------------------- type and size


@pytest.mark.parametrize(
    "name, data",
    [
        ("menu.exe", b"MZ"),
        ("menu.pdf.exe", PDF),
        ("menu.html", b"<script>"),
        ("menu", PDF),
        ("pdf", PDF),
        ("menu.pdf", PNG),
        ("menu.png", PDF),
        ("menu.pdf", b""),
        ("menu.txt", b"a\x00b"),
        ("menu.txt", b"\x1b]0;x"),
        ("menu.txt", "\x9b31m".encode()),
        ("menu.csv", b"\xff\xfe"),
        ("menu.webp", b"RIFF1234WAVE"),
    ],
)
def test_the_bytes_say_what_a_file_is(hub, name, data):
    r = _send(_client(), data, name, **{"Content-Type": "application/pdf"})
    assert r.status_code == 415 and r.json()["error"] == "wrong_type"
    assert not _contents(hub)


def test_an_app_can_take_other_types(hub):
    client = _client(types={"yaml": lambda data: True})
    assert _send(client).status_code == 415
    assert _send(client, b"a: 1", "record.yaml").status_code == 201
    (rec,) = tools.take_uploads("demo")["records"]
    assert [f["name"] for f in rec["files"]] == ["upload.yaml"]  # never the name of a file of the record's


@pytest.mark.parametrize("ending", ["PDF", ".pdf", "tar.gz", ""])
def test_an_ending_that_no_name_would_have_is_an_error(hub, ending):
    with pytest.raises(ValueError, match="endings like"):
        _client(types={ending: lambda data: True})


def _raw(messages, *, user="ada", name=b"menu.pdf", headers=()):
    """Send the messages of a server to the route, one by one: the status, the answer, how many it took."""
    route, taken, sent = upload_route("/uploads", "demo", who=_signed_in), [], []

    async def receive():
        taken.append(1)
        return messages[len(taken) - 1]

    async def send(message):
        sent.append(message)

    named = [(b"x-file-name", name), *([(b"x-test-user", user.encode())] if user else []), *headers]
    scope = {"type": "http", "method": "POST", "path": "/uploads", "headers": named, "query_string": b""}
    anyio.run(Starlette(routes=[route]), scope, receive, send)
    return sent[0]["status"], json.loads(sent[1]["body"])["error"], len(taken)


def test_a_file_over_the_cap_is_not_read_to_its_end(hub):
    _limits(hub, "item_bytes = 100\n")
    body = [{"type": "http.request", "body": PDF.ljust(40), "more_body": True}] * 1000
    assert _raw(body) == (413, "too_large", 3)
    assert _raw(body, headers=[(b"content-length", b"40000")]) == (413, "too_large", 0)
    assert _raw(body, user=None) == (401, "signed_out", 0)
    assert _raw(body, name=b"menu.exe") == (415, "wrong_type", 0)
    assert not _contents(hub)
    client = _client()
    assert _send(client, PDF.ljust(101)).json()["item_bytes"] == 100
    assert _send(client, PDF.ljust(100)).status_code == 201


def test_a_file_that_is_cut_short_is_not_kept(hub):
    body = [{"type": "http.request", "body": PDF, "more_body": True}, {"type": "http.disconnect"}]
    assert _raw(body)[:2] == (400, "cut_short")
    assert not _contents(hub)


def test_a_file_that_stands_still_is_given_up(hub):
    route = upload_route("/uploads", "demo", who=_signed_in, idle_seconds=0.05)
    sent = []

    async def receive():
        if not sent and not getattr(receive, "began", False):
            receive.began = True
            return {"type": "http.request", "body": PDF, "more_body": True}
        await anyio.sleep_forever()

    async def send(message):
        sent.append(message)

    async def run():
        with anyio.fail_after(5):
            headers = [(b"x-file-name", b"menu.pdf"), (b"x-test-user", b"ada")]
            scope = {"type": "http", "method": "POST", "path": "/uploads", "headers": headers, "query_string": b""}
            await Starlette(routes=[route])(scope, receive, send)

    anyio.run(run)
    assert sent[0]["status"] == 400 and not _contents(hub)


@pytest.mark.parametrize(
    "sent, kept",
    [
        ("../../../etc/menu.pdf", "menu.pdf"),
        ("C:\\menus\\menu.pdf", "menu.pdf"),
        ("..pdf", "upload.pdf"),
        ("a\nb|[c](d)\u202e.pdf", "a_b__c_(d)_.pdf"),
        ("takeaways.pdf", "takeaways.pdf"),
        ("été.PDF", "été.pdf"),
        ("मेन्यू.pdf", "मेन्यू.pdf"),
        ("e" + "\u0301" * 90 + ".pdf", "é" + "\u0301" * 89 + ".pdf"),
        ("é" * 400 + ".pdf", "é" * 120 + ".pdf"),
    ],
)
def test_a_name_is_a_title_and_never_that_of_a_file(hub, sent, kept):
    assert _send(_client(), name=sent).json()["name"] == kept
    (rec,) = tools.take_uploads("demo")["records"]
    assert rec["title"] == kept[:-4]
    folder = hub / "comms" / rec["id"]
    assert (folder / "upload.pdf").read_bytes() == PDF and len(list(folder.iterdir())) == 2


@pytest.mark.parametrize("header", ["%ff%fe.pdf", ""])
def test_a_name_that_cannot_be_read_is_asked_for(hub, header):
    r = _client().post("/uploads", content=PDF, headers={"X-Test-User": "ada", "X-File-Name": header})
    assert r.json()["error"] == "no_name"


@pytest.mark.parametrize("who", ["../../bob", "a/b", "x" * 5000, "\x00", "é"])
def test_any_id_of_a_person_is_a_safe_place(hub, who):
    queue = uploads.folder_queue(hub / "q")
    entry, _ = uploads.accept(PDF, name="menu.pdf", who=who, queue=queue)
    assert uploads.uploads_of(who, queue=queue) == [entry]
    assert {p.name for p in hub.iterdir()} <= {"q", "state", "demo.toml"}


# ----------------------------------------------------------------- the caps of a day


def _on(monkeypatch, day):
    monkeypatch.setattr(uploads, "now_iso", lambda: f"{day}T09:30:00Z")


def test_each_person_and_each_day_has_a_cap(hub, monkeypatch):
    _limits(hub, "person_items_per_day = 2\nitems_per_day = 3\n")
    client = _client()
    _on(monkeypatch, "2031-03-04")
    assert [_send(client, PDF + b"%d" % n).status_code for n in range(3)] == [201, 201, 429]
    assert _send(client, PDF + b"0").status_code == 200  # what is there costs nothing
    tools.take_uploads("demo")
    assert _send(client, PDF + b"3").status_code == 429  # filing gives nothing back
    assert _send(client, user="bob").status_code == 201
    r = _send(client, PDF + b"x", user="bob")  # over what everybody may send
    assert r.json() == {"error": "day_full", "message": "no more is taken today: try again tomorrow (UTC)"}
    assert 0 < int(r.headers["Retry-After"]) <= 86_401
    _on(monkeypatch, "2031-03-05")
    assert _send(client, PDF + b"0").status_code == 200  # the same as the day before
    assert _send(client, PDF + b"4").status_code == 201


def test_the_bytes_of_a_day_are_capped_too(hub):
    _limits(hub, f"person_bytes_per_day = {len(PDF) + 1}\nbytes_per_day = {2 * len(PDF) + 1}\n")
    client = _client()
    assert _send(client).status_code == 201
    assert _send(client, PDF[:-1]).status_code == 429
    assert _send(client, PDF * 2).status_code == 413  # no day would take it
    assert _send(client, user="bob").status_code == 201
    assert _send(client, PDF[:-1], user="cleo").status_code == 429


def test_an_open_door_always_has_every_cap(hub):
    _limits(hub, "item_bytes = 100\n")
    assert _send(_client(), PDF * 100).status_code == 413
    limits = uploads.upload_limits(Limits(item_bytes=100))
    assert limits.item_bytes == 100 and None not in vars(limits).values()


@pytest.mark.parametrize("is_folder", [True, False])
def test_many_at_once_do_not_pass_the_cap(hub, is_folder):
    queue = uploads.folder_queue(hub / "q") if is_folder else {}

    def send(n):
        try:
            return uploads.accept(PDF + b"%d" % (n % 8), name="a.pdf", who="ada", queue=queue, limits=limits)[1]
        except OverQuota:
            return None

    limits = uploads.upload_limits(Limits(person_items_per_day=3))
    with ThreadPoolExecutor(8) as pool:
        sent = list(pool.map(send, range(24)))
    assert sent.count(True) == 3 == len(uploads.waiting(queue)[0])


def test_a_folder_is_locked_for_every_process(hub, monkeypatch):
    places = []
    alone = uploads.one_at_a_time
    monkeypatch.setattr(uploads, "one_at_a_time", lambda place: places.append(place) or alone(place))
    _send(_client(queue=hub / "q"))
    assert places == [hub / "q"]


def test_an_app_can_bring_a_lock_of_its_own(hub):
    held = []

    class Lock:
        def __enter__(self):
            held.append(1)

        def __exit__(self, *exc):
            held.append(-1)

    assert _send(_client(queue={}, lock=Lock())).status_code == 201 and held == [1, -1]


def test_a_person_who_may_send_nothing_is_told_so(hub):
    _limits(hub, "person_items_per_day = 0\n")
    assert _send(_client()).json()["error"] == "day_full"


# ------------------------------------------------------------------------- the job


def test_several_days_are_filed_at_once(hub, monkeypatch):
    _limits(hub, "person_items_per_day = 1\n")
    client = _client()
    for n in range(3):
        _on(monkeypatch, f"2031-03-0{n + 1}")
        assert _send(client, PDF + b"%d" % n, f"menu {n}.pdf").status_code == 201
    out = tools.take_uploads("demo")
    assert out["ok"] and [r["sent"][:10] for r in out["records"]] == ["2031-03-01", "2031-03-02", "2031-03-03"]


def test_what_is_not_filed_goes_on_waiting(hub):
    client = _client()
    _send(client, PDF * 10, "big.pdf")
    _send(client, PNG, "oven.png")
    _limits(hub, "item_bytes = 100\n")
    out = tools.take_uploads("demo")
    assert (out["ok"], out["error_kind"], len(out["records"])) == (False, "left_waiting", 1)
    assert [u["name"] for u in tools.uploads("demo")["uploads"]] == ["big.pdf"]
    _limits(hub, "")
    assert tools.take_uploads("demo")["ok"] and not _contents(hub)


def test_a_place_that_is_not_safe_keeps_everything_waiting(hub):
    client = _client()
    _send(client)
    _send(client, PNG, "oven.png")
    (hub / "demo.toml").write_text(PROFILE + "commit = true\n", encoding="utf-8")  # in no repository
    out = tools.take_uploads("demo")
    assert not out["ok"] and len(out["left"]) == 2 == len(_contents(hub))
    assert tools.usage("demo")["total"] == {}  # they are kept, and tried again: nothing failed


def test_settling_twice_is_as_once_and_an_id_is_printed_plainly(hub, capsys):
    queue = uploads.folder_queue(hub / "state" / "demo" / "uploads")
    entry, _ = uploads.accept(PDF, name="menu.pdf", who="ada\x1b[2J", queue=queue)
    assert "\x1b" not in _run(capsys, "uploads", "demo")
    uploads.settle(entry, queue=queue)
    uploads.settle(entry, queue=queue)
    assert uploads.uploads_of(entry["who"], queue=queue)[0]["state"] == "taken"


def test_a_job_that_is_cut_short_loses_and_repeats_nothing(hub, monkeypatch):
    _send(_client())
    with monkeypatch.context() as m:
        m.setattr(uploads, "settle", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            tools.take_uploads("demo")
    assert len(tools.uploads("demo")["uploads"]) == 1
    out = tools.take_uploads("demo")
    assert out["ok"] and "0 upload(s) filed, 1 filed already" in out["summary"] and not _contents(hub)
    assert len(list(record.iter_records(store=record.folder_store(hub / "comms")))) == 1


def test_two_jobs_at_once(hub):
    client = _client()
    for n in range(6):
        _send(client, PDF + b"%d" % n)
    with ThreadPoolExecutor(3) as pool:
        outs = list(pool.map(lambda _: tools.take_uploads("demo"), range(3)))
    assert all(out["ok"] for out in outs) and not _contents(hub)
    assert len(tools.pending("demo")["records"]) == 6 == sum(r["_created"] for o in outs for r in o["records"])


def test_a_queue_that_does_not_let_go_stops_nothing(hub):
    class Stuck(dict):
        def __delitem__(self, key):
            raise PermissionError(key)

    queue = Stuck()
    client = _client(queue=queue)
    _send(client)
    _send(client, PNG, "oven.png")
    out = tools.take_uploads("demo", queue=queue)
    assert len(out["records"]) == 2 == len(out["left"]) and "filed, but still" in out["left"][0]["why"]
    out = tools.take_uploads("demo", queue=dict(queue))
    assert out["ok"] and not sum(r["_created"] for r in out["records"])


def test_one_that_cannot_be_filed_does_not_hold_up_the_others(hub, monkeypatch):
    client = _client()
    _send(client)
    _send(client, PNG, "oven.png")
    file_item = record.file_item

    def failing(item, **kw):
        if "upload.pdf" in item.parts:
            raise OSError("no room")
        return file_item(item, **kw)

    monkeypatch.setattr(record, "file_item", failing)
    out = tools.take_uploads("demo")
    assert [r["title"] for r in out["records"]] == ["oven"]
    assert [(u["name"], u["why"]) for u in out["left"]] == [("menu.pdf", "OSError: no room")]
    assert tools.usage("demo")["total"] == {"received": 1, "failed": 1, "bytes": len(PNG)}


def test_the_place_is_checked_and_read_once_for_all(hub, monkeypatch):
    client, checked = _client(), []
    for n in range(4):
        _send(client, PDF + b"%d" % n)
    (hub / "demo.toml").write_text(PROFILE + "commit = true\n", encoding="utf-8")
    monkeypatch.setattr(guard, "check_commit_place", checked.append)
    assert len(tools.take_uploads("demo")["records"]) == 4 and len(checked) == 1


def test_content_that_was_damaged_is_not_filed_until_it_is_sent_again(hub):
    client = _client()
    _send(client)
    _contents(hub)[0].write_bytes(b"%PDF- something else")
    out = tools.take_uploads("demo")
    assert not out["ok"] and "not what was sent" in out["left"][0]["why"] and not out["records"]
    assert _send(client).status_code == 200
    assert tools.take_uploads("demo")["ok"] and not _contents(hub)


def test_a_content_that_is_taken_out_meanwhile_is_no_trouble():
    class Taken(dict):
        def __contains__(self, key):  # there when it is asked, and gone when it is read
            return True

    queue = Taken()
    uploads.accept(PDF, name="menu.pdf", who="ada", queue=queue)
    (content,) = [k for k in queue if k.startswith("content/")]
    del queue[content]
    assert not uploads.accept(PDF, name="menu.pdf", who="ada", queue=queue)[1]


@pytest.mark.parametrize("damage", [b"", b"[]", b"not json", b'{"%s": {"who": "ada"}}'])
def test_a_damaged_list_is_one_persons_trouble(hub, damage):
    client = _client()
    _send(client)
    _send(client, PNG, "oven.png", user="bob")
    queue = uploads.folder_queue(hub / "state" / "demo" / "uploads")
    (ada,) = [k for k in queue if k.startswith("people/") and b"ada" in queue[k]]
    queue[ada] = damage.replace(b"%s", hashlib.sha256(PDF).hexdigest().encode())
    assert _mine(client) == [] and len(_mine(client, "bob")) == 1
    assert len(tools.uploads("demo")["unknown"]) == 1
    out = tools.take_uploads("demo")
    assert len(out["records"]) == 1 and "it is there once it is sent again" in out["text"]
    assert _send(client).status_code == 201
    assert len(tools.take_uploads("demo")["records"]) == 1 and not _contents(hub)


@pytest.mark.parametrize("step", [0, 1, 2])
def test_an_upload_that_is_cut_short_is_not_there_until_it_is_sent_again(step):
    class Cut(dict):
        left = step

        def __setitem__(self, key, value):
            if not self.left:
                raise OSError("no room")
            self.left -= 1
            super().__setitem__(key, value)

    queue = Cut()
    with pytest.raises(OSError):
        uploads.accept(PDF, name="menu.pdf", who="ada", queue=queue)
    assert uploads.uploads_of("ada", queue=queue) == [] == uploads.waiting(queue)[0]
    queue.left = 3
    assert uploads.accept(PDF, name="menu.pdf", who="ada", queue=queue)[1]
    assert len(uploads.waiting(queue)[0]) == 1


def test_what_is_taken_out_is_deleted_and_not_put_in_a_trash(hub, monkeypatch):
    from dol import trash

    monkeypatch.setattr(trash, "default_delete_func", lambda *a, **k: pytest.fail("sent to the trash"))
    unlinked, unlink = [], os.unlink
    monkeypatch.setattr(os, "unlink", lambda p, **k: (unlinked.append(str(p)), unlink(p, **k)))
    _send(_client())
    (content,) = _contents(hub)
    assert tools.take_uploads("demo")["ok"] and str(content) in unlinked


@pytest.mark.skipif(os.name == "nt", reason="no modes")
def test_the_queue_is_its_owners_alone(hub):
    _client()
    assert stat.S_IMODE((hub / "state" / "demo" / "uploads").stat().st_mode) == 0o700


def test_a_request_reads_a_few_keys_however_many_there_are():
    class Counted(dict):
        def __iter__(self):
            raise AssertionError("the whole queue was listed")

    queue = Counted()
    for n in range(30):
        uploads.accept(PDF + b"%d" % n, name="a.pdf", who=f"p{n % 3}", queue=queue)
    assert len(uploads.uploads_of("p1", queue=queue)) == 10
    every = uploads.uploads_of("p1", queue=queue)
    assert uploads.uploads_of("p1", queue=queue, last=4) == every[-4:]


def test_each_upload_is_noted_with_who_sent_it(hub):
    client = _client()
    for user, n in (("ada", 1), ("bob", 2), ("cleo", 3), ("ada", 4)):
        _send(client, PDF * n, user=user)
    tools.take_uploads("demo")
    size = len(PDF)
    came = {who: (row["received"], row["bytes"]) for who, row in tools.usage("demo")["by_who"].items()}
    assert came == {"ada": (2, 5 * size), "bob": (1, 2 * size), "cleo": (1, 3 * size)}


@pytest.mark.parametrize("pattern", ["transcript*", "upload.*"])
def test_the_name_its_sender_gave_it_can_keep_an_upload_out_of_git(hub, monkeypatch, pattern):
    monkeypatch.setattr(guard, "check_commit_place", lambda root: None)
    (hub / "demo.toml").write_text(PROFILE + f'commit = true\nnever_commit = ["{pattern}"]\n', encoding="utf-8")
    _send(_client(), b"what bob said", "transcript of bob.txt")
    (rec,) = tools.take_uploads("demo")["records"]
    folder = hub / "comms" / rec["id"]
    assert (folder / ".gitignore").read_text(encoding="utf-8") == "/upload.txt\n"
    assert "bob" not in rec["id"] and "bob" not in (folder / "record.yaml").read_text(encoding="utf-8")


def test_a_queue_that_is_not_there_is_not_an_empty_one(hub):
    nowhere = hub / "no" / "such"
    for tool in (tools.uploads, tools.take_uploads):
        assert tool("demo", queue=str(nowhere))["error_kind"] == "unreadable"
    assert not nowhere.exists()
    assert tools.take_uploads("demo")["ok"]  # the profile's own, before anything came


def test_two_people_who_send_the_same_file_make_one_record(hub):
    client = _client()
    _send(client)
    _send(client, user="bob")
    assert tools.take_uploads("demo")["ok"] and len(tools.pending("demo")["records"]) == 1
    assert not _contents(hub)


@pytest.mark.parametrize("pattern", ["*.TXT", ".notes*", "*bob[?]*"])
def test_the_name_as_it_was_sent_is_matched_too(hub, monkeypatch, pattern):
    monkeypatch.setattr(guard, "check_commit_place", lambda root: None)
    (hub / "demo.toml").write_text(PROFILE + f'commit = true\nnever_commit = ["{pattern}"]\n', encoding="utf-8")
    _send(_client(), b"what bob said", ".notes of bob?.TXT")
    (rec,) = tools.take_uploads("demo")["records"]
    folder = hub / "comms" / rec["id"]
    assert (folder / ".gitignore").read_text(encoding="utf-8") == "/upload.txt\n"


ADA_PDF = hashlib.sha256(PDF).hexdigest()


@pytest.mark.parametrize(
    "entry",
    [
        {"at": None},
        {"at": 3},
        {"bytes": "12"},
        {"bytes": True},
        {"name": ["menu.pdf"]},
        {"who": None},
        {"sha256": "0" * 64},  # not the key it is under
    ],
)
def test_an_entry_with_values_of_the_wrong_kind_is_passed_over(hub, entry):
    client = _client()
    _send(client)
    _send(client, PNG, "oven.png", user="bob")
    queue = uploads.folder_queue(hub / "state" / "demo" / "uploads")
    (ada,) = [k for k in queue if k.startswith("people/") and b"ada" in queue[k]]
    held = json.loads(queue[ada])
    held[ADA_PDF] = {**held[ADA_PDF], **entry}
    queue[ada] = json.dumps(held).encode()
    assert _mine(client) == [] and len(_mine(client, "bob")) == 1
    assert len(tools.uploads("demo")["unknown"]) == 1
    out = tools.take_uploads("demo")
    assert len(out["records"]) == 1 and "it is there once it is sent again" in out["text"]


@pytest.mark.parametrize("day", [b'[1, "x", null]', b'[{"at": null, "who": 3, "bytes": "1"}]', b'{"a": 1}'])
def test_a_damaged_day_does_not_stop_the_uploads_of_that_day(hub, day):
    client = _client()
    _send(client)
    queue = uploads.folder_queue(hub / "state" / "demo" / "uploads")
    (today,) = [k for k in queue if k.startswith("days/")]
    queue[today] = day
    assert _send(client, PNG, "oven.png").status_code == 201


def test_a_folder_of_the_queue_that_cannot_be_read_is_named(hub, monkeypatch):
    client = _client()
    _send(client)
    _send(client, PNG, "oven.png", user="bob")
    folder = hub / "state" / "demo" / "uploads"
    (bob,) = [p for p in (folder / "content").iterdir() if (p / hashlib.sha256(PNG).hexdigest()).exists()]
    for name in ("listdir", "scandir"):  # as for another user's folder (the tests may run as root)
        monkeypatch.setattr(os, name, _refusing(getattr(os, name), bob))
    out = tools.take_uploads("demo")
    assert len(out["records"]) == 1 and not out["ok"] and out["error_kind"] == "unreadable"
    assert out["unreadable"] == [f"content/{bob.name}"] and f"content/{bob.name}" in out["text"]
    assert tools.uploads("demo")["unreadable"] == [f"content/{bob.name}"]


def _refusing(read, folder):
    def strict(path="."):
        if os.fspath(path).rstrip("/\\") == str(folder):
            raise PermissionError(13, "Permission denied", str(path))
        return read(path)

    return strict


def test_a_size_written_as_a_float_is_still_an_entry(hub):
    client = _client()
    _send(client)
    queue = uploads.folder_queue(hub / "state" / "demo" / "uploads")
    (ada,) = [k for k in queue if k.startswith("people/")]
    held = json.loads(queue[ada])
    held[ADA_PDF]["bytes"] = float(held[ADA_PDF]["bytes"])
    queue[ada] = json.dumps(held).encode()
    assert len(_mine(client)) == 1 and len(tools.take_uploads("demo")["records"]) == 1
