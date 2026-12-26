from pathlib import Path
import chess.pgn
import production, app, editorial, voices, json
from .test_catalog import client, upload
from .test_production import post


def test_lesson():
    file = Path(__file__).resolve().parents[1] / "demo.pgn"
    if not file.exists():
        import pytest

        pytest.skip("local game library unavailable")
    with file.open(encoding="latin1") as stream:
        for _ in range(8):
            g = chess.pgn.read_game(stream)
    game = app.parse(g, "g")
    facts = production.evidence(game)
    for i in (40, 44, 46, 47, 63):
        assert facts[i - 1]["focus"] == []
    assert {x["target"] for x in facts[52]["focus"]} == {"king", "queen"}
    lesson = editorial.lesson(facts)
    frames = lesson["frames"]
    assert frames[-1]["fen"] == facts[47]["position"] == frames[0]["fen"]
    assert chess.Board(frames[-2]["fen"]).is_checkmate()
    assert facts[-1]["locked_white_pawns"] == ["b4", "d4", "f4", "h4"]
    rows = [dict(ply=i, text="") for i in range(len(facts) + 1)]
    assert facts[23]["uncommon_note"]
    assert not facts[48].get("motif")
    anonymous = dict(
        game,
        headers={},
        nodes=[dict(n, comment="", nags=[]) for n in game["nodes"] if n["mainline"]],
    )
    assert editorial.lesson(production.evidence(anonymous)) == lesson
    speech = voices.speech_rows(
        dict(document=json.dumps(dict(lesson=lesson, segments=rows)))
    )
    assert speech[67]["ply"] == 67 and speech[68]["text"] == ""


def test_avoided_error():
    board = chess.Board()
    board.push_san("e4")
    start = board.fen()
    facts = [
        dict(ply=1, position=start),
        dict(
            ply=2,
            side="black",
            engine=dict(
                options=[
                    dict(uci="e7e5", cp=12),
                    dict(uci="f7f6", cp=200, line="1...f6 2. d4"),
                ],
                played=dict(uci="e7e5"),
                pivot=False,
            ),
        ),
    ]
    track = editorial.lesson(facts)
    assert track["anchor"] == 1
    assert track["frames"][2]["title"] == "1…f6"
    assert track["frames"][-1]["fen"] == start


def position_rows(fen, *san):
    game = chess.pgn.Game()
    b = chess.Board(fen)
    game.setup(b)
    node = game
    for s in san:
        m = b.parse_san(s)
        node = node.add_variation(m)
        b.push(m)
    return production.evidence(app.parse(game, "test"))


def test_tempo_and_values():
    x = position_rows("4k3/8/8/3r4/8/8/8/1N2K3 w - - 0 1", "Nc3", "Rd6")[0]
    assert (
        x["tempo"]
        and x["arithmetic"]["value"] == 3
        and x["arithmetic"]["target_value"] == 5
    )
    x = position_rows("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "Bb5", "Kd7")[0]
    assert not x.get("tempo") and "new absolute pin on c6" in x["signals"]
    x = position_rows("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "O-O", "Kd7")[0]
    assert not x.get("tempo") and "rooks connected" in x["signals"]


def test_exchange_response():
    fen = "2q3k1/3r4/8/8/8/8/R7/2Q3K1 w - - 0 1"
    for move, result in [("Rxd2", "accepted"), ("Re7", "declined")]:
        x = position_rows(fen, "Rd2", move)[0]
        assert x["offer"]["response"] == result


def test_saved_track_and_provider(client, monkeypatch):
    file = Path(__file__).resolve().parents[1] / "demo.pgn"
    if not file.exists():
        import pytest

        pytest.skip("private demo library")
    upload(client, file)
    game = next(
        g for g in client.get("/catalog").json["games"] if g["h"]["Round"] == "8"
    )
    url = "/productions/" + str(
        post(client, "/productions", game=game["id"], title="test").json["id"]
    )
    doc = client.get(url).json["document"]
    settings = voices.DEFAULTS | dict(provider="DeepSeek")
    post(client, "/preferences", settings=settings, keys={"DeepSeek": "synthetic"})

    def respond(name, model, key, message, temp):
        p = json.loads(message)
        assert p["analysis_frames"][0]["kind"] == "question"
        assert p["moves"][23]["departure"]
        return [
            dict(ply=i, label="test", text="Provider output") for i in p["requested"]
        ]

    monkeypatch.setattr(production, "read_provider", respond)
    draft = post(client, url + "/generate", settings=settings).json
    assert len(draft["segments"]) == 67
    assert draft["lesson"]["frames"][0]["text"] == "Provider output"
    assert draft["lesson"]["frames"][1]["text"] == ""
    doc.update(draft)
    assert post(client, url, document=doc, version=1).status_code == 200
    assert client.get(url).json["document"]["lesson"] == doc["lesson"]
    doc["lesson"]["frames"][2]["fen"] = "changed"
    assert post(client, url, document=doc, version=2).status_code == 400
    post(client, "/preferences", settings=settings, keys={"DeepSeek": ""})
