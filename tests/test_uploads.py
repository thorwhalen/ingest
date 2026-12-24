# SPDX-License-Identifier: MIT
"""Uploads: what an app's users send is checked, stored once, and waits for a job that a person starts."""

import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import anyio
import pytest
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.testclient import TestClient

from ingest import __main__ as cli
from ingest import record, tools, uploads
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
    return sorted((hub / "state" / "demo" / "uploads").rglob("content"))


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
    with pytest.raises(SystemExit) as done:
        cli.main(["take-uploads", "demo"])
    assert not done.value.code and "1 upload(s) filed" in capsys.readouterr().out

    (pending,) = tools.pending("demo")["records"]
    assert (hub / "comms" / pending["id"] / "menu.pdf").read_bytes() == PDF
    assert tools.usage("demo")["by_who"] == {"ada": {"received": 1, "bytes": len(PDF)}}
    assert [u["state"] for u in _mine(client)] == ["filed"] and not _contents(hub)
    # filed is not forgotten: it does not come in, or wait, a second time
    assert _send(client).status_code == 200 and not _contents(hub)
    assert tools.take_uploads("demo")["records"] == [] and len(tools.pending("demo")["records"]) == 1


def test_a_queue_of_the_apps_own(hub):
    queue = {}
    client = _client(queue=queue)
    assert _send(client).status_code == 201 and len(queue) == 2
    assert tools.uploads("demo")["uploads"] == []
    assert len(tools.take_uploads("demo", queue=queue)["records"]) == 1
    assert [k.rsplit("/")[-1] for k in queue] == ["upload.json"]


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
    assert _send(client, b"a: 2", "other.yaml").status_code == 201
    out = tools.take_uploads("demo")  # one that cannot be filed does not hold up the other
    assert not out["ok"] and len(out["records"]) == 1 and [u["name"] for u in out["left"]] == ["record.yaml"]


def _raw(messages, *, user="ada", headers=()):
    """Send the messages of a server to the route, one by one: the status, the answer, how many it took."""
    route, taken, sent = upload_route("/uploads", "demo", who=_signed_in), [], []

    async def receive():
        taken.append(1)
        return messages[len(taken) - 1]

    async def send(message):
        sent.append(message)

    named = [(b"x-file-name", b"menu.pdf"), *([(b"x-test-user", user.encode())] if user else []), *headers]
    scope = {"type": "http", "method": "POST", "path": "/uploads", "headers": named, "query_string": b""}
    anyio.run(Starlette(routes=[route]), scope, receive, send)
    return sent[0]["status"], json.loads(sent[1]["body"])["error"], len(taken)


def test_a_file_over_the_cap_is_not_read_to_its_end(hub):
    _limits(hub, "item_bytes = 100\n")
    body = [{"type": "http.request", "body": PDF.ljust(40), "more_body": True}] * 1000
    assert _raw(body) == (413, "too_large", 3)
    assert _raw(body, headers=[(b"content-length", b"40000")]) == (413, "too_large", 0)
    assert _raw(body, user=None) == (401, "signed_out", 0)
    assert not _contents(hub)
    client = _client()
    assert _send(client, PDF.ljust(101)).json()["item_bytes"] == 100
    assert _send(client, PDF.ljust(100)).status_code == 201


def test_a_file_that_is_cut_short_is_not_kept(hub):
    body = [{"type": "http.request", "body": PDF, "more_body": True}, {"type": "http.disconnect"}]
    assert _raw(body)[:2] == (400, "cut_short")
    assert not _contents(hub)


@pytest.mark.parametrize(
    "sent, kept",
    [
        ("../../../etc/menu.pdf", "menu.pdf"),
        ("C:\\menus\\menu.pdf", "menu.pdf"),
        ("..pdf", "upload.pdf"),
        ("a\nb|[c](d)\u202e.pdf", "a_b__c_(d)_.pdf"),
        ("CON.pdf", "_CON.pdf"),
        ("été.PDF", "été.pdf"),
        ("मेन्यू.pdf", "मेन्यू.pdf"),
        ("é" * 400 + ".pdf", "é" * 58 + ".pdf"),
    ],
)
def test_a_name_never_leaves_its_folder(hub, sent, kept):
    assert _send(_client(), name=sent).json()["name"] == kept
    (rec,) = tools.take_uploads("demo")["records"]
    assert (hub / "comms" / rec["id"] / kept).read_bytes() == PDF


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
    assert sent.count(True) == 3 == len(uploads.waiting(queue))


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


def test_a_job_that_is_cut_short_loses_and_repeats_nothing(hub, monkeypatch):
    _send(_client())
    with monkeypatch.context() as m:
        m.setattr(uploads, "settle", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            tools.take_uploads("demo")
    assert len(tools.uploads("demo")["uploads"]) == 1
    assert tools.take_uploads("demo")["ok"] and not _contents(hub)
    assert len(list(record.iter_records(store=record.folder_store(hub / "comms")))) == 1


def test_content_that_changed_in_the_queue_is_not_filed(hub):
    _send(_client())
    _contents(hub)[0].write_bytes(b"%PDF- something else")
    out = tools.take_uploads("demo")
    assert not out["ok"] and "not what was sent" in out["left"][0]["why"] and not out["records"]


def test_two_people_who_send_the_same_file_make_one_record(hub):
    client = _client()
    _send(client)
    _send(client, user="bob")
    assert tools.take_uploads("demo")["ok"] and len(tools.pending("demo")["records"]) == 1
    assert not _contents(hub)
