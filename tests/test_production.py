import json, io, wave
from pathlib import Path
import pytest
import production, voices, app
from .test_catalog import client, upload


def post(client, path, **body):
    return client.post(path, headers={"X-Studio": "1"}, json=body)


@pytest.fixture
def project(client):
    upload(client, Path(__file__).parent / "fixtures" / "multi.pgn")
    gid = client.get("/catalog").json["games"][0]["id"]
    pid = post(client, "/productions", game=gid, title="Review").json["id"]
    yield f"/productions/{pid}"
    post(
        client,
        "/preferences",
        settings=voices.DEFAULTS,
        keys={"DeepSeek": "", "Gemini": ""},
    )


def test_separate_projects(client, project):
    r = client.get(project).json
    other = post(client, "/productions", game=r["game"], title="Second").json["id"]
    d = r["document"]
    assert all("Original note" not in row["text"] for row in d["segments"])
    d["segments"][1]["text"] = "My edit"
    assert post(client, project, document=d, version=1).status_code == 200
    assert post(client, project, document=d, version=1).status_code == 409
    app.init()
    assert client.get(project).json["document"] == d
    assert client.get("/productions/" + str(other)).json["document"] != d
    d["segments"].reverse()
    assert post(client, project, document=d, version=2).status_code == 400


@pytest.mark.parametrize("provider", ["Gemini", "DeepSeek"])
def test_narration(client, project, monkeypatch, provider):
    settings = voices.DEFAULTS | dict(
        provider=provider, brief="Unique global brief", temperature=0.4
    )
    secret = "synthetic-test-key"
    assert (
        secret.encode()
        not in post(
            client, "/preferences", settings=settings, keys={provider: secret}
        ).data
    )
    assert secret.encode() not in Path(app.app.config["DATABASE"]).read_bytes()

    def respond(name, model, key, message, temp):
        info = json.loads(message)
        assert key == secret and temp == 0.4 and name == provider
        assert info["brief"] == settings["brief"]
        assert info["moves"][0]["note"] == "Original note"
        assert "annotator" not in info and "Tester" not in message
        assert any(n["comment"] == "Nested" for n in info["annotations"])
        return [dict(ply=i, text="Test", label="Label") for i in info["requested"]]

    monkeypatch.setattr(production, "read_provider", respond)
    assert (
        len(post(client, project + "/generate", settings=settings).json["segments"])
        == 5
    )
    assert (
        post(client, project + "/generate", settings=settings, ply=2).json["segments"][
            0
        ]["ply"]
        == 2
    )
    monkeypatch.setattr(
        production,
        "read_provider",
        lambda *a: [dict(ply=8, text="wrong", label="Label")],
    )
    assert (
        post(client, project + "/generate", settings=settings, ply=2).status_code == 422
    )
    assert client.get(project).json["version"] == 1


def test_cache(client, project, monkeypatch):
    calls = []

    def synth(p, text, key):
        calls.append(text)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", ""))
            w.writeframes(b"\x01\x00" * 8000)
        return buf.getvalue()

    monkeypatch.setattr(voices, "synth", synth)
    for i in (0, 3, 3):
        a = post(
            client, project + "/audio/" + str(i), settings=voices.DEFAULTS, version=1
        ).json
        assert a["duration"] == 1
        assert client.get("/speech/" + a["hash"]).data.startswith(b"RIFF")
    assert len(calls) == 2
    d = client.get(project).json["document"]
    d["segments"][3]["text"] = "Edit"
    post(client, project, document=d, version=1)
    assert list(client.get(project + "/audio").json) == ["0"]
    post(client, "/preferences", settings=voices.DEFAULTS | dict(rate=200))
    assert client.get(project + "/audio").json == {}
    assert (
        post(
            client, project + "/audio/3", version=1, settings=voices.DEFAULTS
        ).status_code
        == 409
    )


def test_credentials_required(client, project):
    assert (
        post(client, project + "/generate", settings=voices.DEFAULTS).status_code == 400
    )
    assert (
        client.get("/preferences", headers={"Host": "example.org"}).status_code == 400
    )


@pytest.mark.parametrize("provider", ["DeepSeek", "Gemini"])
def test_provider_request(monkeypatch, provider):
    requests = []

    class Connection:
        def __init__(self, host, **kw):
            assert host == production.HOSTS[provider]

        def request(self, method, path, data, headers):
            requests.append((path, json.loads(data), headers))

        def getresponse(self):
            return self

        status = 200

        def read(self, n):
            text = json.dumps(
                {"segments": [{"ply": 0, "text": "Intro", "label": "Intro"}]}
            )
            return json.dumps(
                {
                    "choices": [{"message": {"content": text}}],
                    "candidates": [{"content": {"parts": [{"text": text}]}}],
                }
            ).encode()

        def close(self):
            pass

    monkeypatch.setattr(production.http.client, "HTTPSConnection", Connection)
    assert (
        production.read_provider(provider, "example", "fake-credential", "game", 0.4)[
            0
        ]["ply"]
        == 0
    )
    path, body, headers = requests[0]
    assert "fake-credential" not in path + json.dumps(body)
    assert "fake-credential" in str(headers)
    assert body.get("generationConfig", body)["temperature"] == 0.4


def test_opening_evidence():
    import chess.pgn, io, opening

    moves = (
        "1. Nf3 d5 2. g3 g6 3. Bg2 Bg7 4. d4 c6 5. O-O Nf6 6. b3 O-O 7. Bb2 Bf5 8. c4 *"
    )
    game = chess.pgn.read_game(io.StringIO(moves))
    facts = production.evidence(app.parse(game, "g"))
    assert facts[2]["opening"]["eco"] == "A07"
    assert facts[3]["opening"]["name"].endswith("Double Fianchetto")
    assert opening.cues(facts) == {
        3: "King's Indian Attack",
        15: "Neo-Grünfeld Defense",
    }
    assert facts[-1]["opening"]["transposition"]
    assert facts[-1]["opening"]["eco"] == "D78"
    b = chess.Board()
    for move in facts[-1]["opening"]["reference"].split():
        b.push_uci(move)
    assert b.epd() == game.end().board().epd()
    b = chess.Board()
    b.push_san("e4")
    b.push_san("c5")
    assert opening.match(b)["name"].startswith("Sicilian Defense")
