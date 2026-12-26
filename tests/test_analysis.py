import time
import chess
import pytest
import analysis_engine as engine
import production
from .test_catalog import client
from .test_production import project, post


def test_new_target():
    b = chess.Board("4r1k1/8/8/5Q2/4P3/8/8/6K1 b - - 0 1")
    original = b.fen()
    changes = engine.relations(b, b.parse_san("Re5"))
    assert b.fen() == original
    assert [(x["target"], x["square"]) for x in changes] == [("queen", "f5")]
    f = dict(ply=62, changes=changes, facts=[])
    production.verify_claims("The rook attacks the queen on f5.", f)
    for bad in [
        "The rook attacks the pawn.",
        "The rook attacks the rook.",
        "He offers a rook trade.",
        "Stockfish prefers this.",
    ]:
        with pytest.raises(ValueError):
            production.verify_claims(bad, f)


def test_discovered():
    b = chess.Board("4k3/8/8/8/8/8/4B3/4R1K1 w - - 0 1")
    assert any(
        x["target"] == "king" and x["piece"] == "rook"
        for x in engine.relations(b, b.parse_san("Bd3+"))
    )


def test_black_perspective():
    f = engine.interpret(dict(options=[dict(cp=-300)], played=dict(cp=10)), False)
    assert f["pivot"] and f["expected_points_lost_pct"] > 20


def test_missing(client, project, monkeypatch):
    monkeypatch.setattr(engine, "binary", lambda: None)
    assert post(client, project + "/analysis").json["state"] == "missing"
    assert "engine" not in client.get(project).json["facts"][0]


@pytest.mark.skipif(not engine.binary(), reason="requires local Stockfish")
def test_local_search(client, project):
    url = project + "/analysis"
    assert post(client, url).json["state"] == "running"
    for _ in range(200):
        state = client.get(url).json["state"]
        if state != "running":
            break
        time.sleep(0.1)
    assert state == "ready"
    f = client.get(project).json["facts"][0]
    assert f["engine"]["played"]["uci"] == "g1f3"
    assert len(f["engine"]["options"]) == 3
    assert post(client, url).json["state"] == "ready"


@pytest.mark.parametrize("provider", ["Gemini", "DeepSeek"])
def test_narrator_receives_analysis(client, project, provider, monkeypatch):
    import voices

    settings = voices.DEFAULTS | dict(provider=provider)
    post(client, "/preferences", settings=settings, keys={provider: "synthetic"})

    def respond(name, model, key, message, temp):
        import json

        payload = json.loads(message)
        assert payload["moves"][0]["engine"]["rank"] == 2
        assert "changes" in payload["moves"][0]
        return [dict(ply=1, label="Development", text="The knight develops.")]

    monkeypatch.setattr(production, "read_provider", respond)
    old = production.evidence

    def evidence(game):
        rows = old(game)
        rows[0]["engine"] = dict(rank=2, pivot=True)
        return rows

    monkeypatch.setattr(production, "evidence", evidence)
    assert (
        post(client, project + "/generate", settings=settings, ply=1).status_code == 200
    )
