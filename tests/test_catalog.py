import io, json
from pathlib import Path
import pytest
import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(app.app.config, "DATABASE", str(tmp_path / "catalog.sqlite"))
    app.init()
    return app.app.test_client()


def upload(client, path):
    return client.post(
        "/import",
        headers={"X-Studio": "1"},
        data={"files": (io.BytesIO(path.read_bytes()), path.name)},
    ).get_json()


def test_library(client, tmp_path):
    for file in (Path(__file__).parent / "fixtures").glob("*.pgn"):
        upload(client, file)
        assert any("Duplicate" in x for x in upload(client, file))
    app.init()
    games = client.get("/catalog").json["games"]
    assert len(games) == 5
    assert sum(bool(x["error"]) for x in games) == 1
    assert any(x["count"] == 4 and x["h"]["Result"] == "0-1" for x in games)
    assert client.post("/import").status_code == 403


def test_source(client):
    raw = b'[Event "Cafe"]\r\n[Result "*"]\r\n\r\n1. e4 {a\r\nb} *\r\n'
    client.post(
        "/import", headers={"X-Studio": "1"}, data={"files": (io.BytesIO(raw), "a.pgn")}
    )
    gid = client.get("/catalog").json["games"][0]["id"]
    assert client.get("/game/" + gid + ".pgn").data == raw
    assert client.get("/game/" + gid + ".json").json["nodes"][0]["comment"] == "a\nb"


def test_alias_and_exports(client):
    upload(client, Path(__file__).parent / "fixtures" / "multi.pgn")
    library = client.get("/catalog").json
    pid = library["games"][1]["black"]
    gid = library["games"][0]["id"]
    original = client.get("/game/" + gid + ".json").json
    assert original["nodes"][0]["uci"] == "g1f3"
    assert any(n["comment"] == "Nested" for n in original["nodes"])
    client.post(
        "/profile",
        headers={"X-Studio": "1"},
        json=dict(id=pid, name="Alex North", aliases="A. North"),
    )
    assert client.get("/catalog").json["games"][0]["white"] == pid
    assert client.get("/game/" + gid + ".json").json == original
    assert len(client.get("/game/" + gid + ".csv").data.splitlines()) == 5
