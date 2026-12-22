import csv
import json
import os
from pathlib import Path

import chess
import chess.pgn
import pytest

FIX = Path(__file__).parent / "fixtures"


def games(path):
    with path.open(encoding="utf-8-sig") as stream:
        while game := chess.pgn.read_game(stream):
            yield game


def demo():
    path = Path(os.getenv("DEMO", FIX.parent.parent / "demo.pgn"))
    if "DEMO" not in os.environ and not path.exists():
        pytest.skip("Pgndemo4.pgn missing")
    return list(games(path))


def walk(parent):
    for child in parent.variations:
        yield child
        yield from walk(child)


def test_fixture_reference():
    a, b = games(FIX / "multi.pgn")
    (c,) = games(FIX / "second.pgn")
    assert not any(g.errors for g in (a, b, c))
    assert [n.move.uci() for n in a.mainline()] == ["g1f3", "d7d5", "g2g3", "g7g6"]
    assert a.variations[1].variations[1].comment == "Nested"
    assert b.next().clock() == 598
    assert b.end().board().piece_at(chess.F1) == chess.Piece.from_symbol("R")
    assert c.end().board().piece_at(chess.A8) == chess.Piece.from_symbol("N")
    bad, good = games(FIX / "mixed.pgn")
    assert bad.errors and bad.end().ply() == 2
    assert not good.errors and good.end().board().is_checkmate()


def test_demo_reference():
    data = demo()
    assert len(data) == 10
    rounds = {int(g.headers["Round"].split(".")[0]): g for g in data}
    assert set(rounds) == set(range(1, 11))
    for g in data:
        assert not g.errors and g.headers["Date"].startswith("2013.")
        names = [g.headers[k].lower() for k in ("White", "Black")]
        assert all(any(p in name for name in names) for p in ("carlsen", "anand"))
        assert all(n.clock() is None for n in walk(g))
    first = rounds[1]
    assert first.headers["Result"] == "1/2-1/2"
    assert first.end().ply() == 32
    assert [n.san() for n in first.mainline()][:4] == ["Nf3", "d5", "g3", "g6"]
    assert any(n.comment for n in walk(first))
    assert sum(n.starts_variation() for n in walk(first)) == 6
    assert sum(bool(n.comment) for n in walk(first)) == 8
    assert rounds[7].headers["Result"] == "*"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="Section 11.1 expects nested alternatives in round 1, but the source has only single-level alternatives",
)
def test_round_one_specification():
    first = next(g for g in demo() if g.headers["Round"] == "1")
    assert any(n.starts_variation() and not n.parent.is_mainline() for n in walk(first))


@pytest.mark.parametrize(
    "number,expected_depth", list(enumerate([1, 2, 2, 2, 2, 3, 1, 2, 2, 3], 1))
)
def test_demo_replay(number, expected_depth):
    game = next(g for g in demo() if g.headers["Round"] == str(number))
    board = game.board()

    def visit(parent, depth):
        before = board.fen()
        deepest = depth
        for i, child in enumerate(parent.variations):
            assert child.move in board.legal_moves
            board.push(child.move)
            assert board.fen() == child.board().fen()
            deepest = max(deepest, visit(child, depth + int(i > 0)))
            assert board.pop() == child.move
            assert board.fen() == before
        return deepest

    assert visit(game, 0) == expected_depth
    for move in game.mainline_moves():
        board.push(move)
    assert board.ply() == int(game.headers["PlyCount"])
    assert board.fen() == game.end().board().fen()


def geometry(board, move):
    start, end = move.from_square, move.to_square
    capture = end if board.is_capture(move) else None
    if board.is_en_passant(move):
        capture = end + (-8 if board.turn else 8)
    rook = None
    if board.is_castling(move):
        rook = [end + 1, end - 1] if end > start else [end - 2, end + 1]
    return dict(
        piece=chess.piece_name(board.piece_type_at(start)),
        color="white" if board.turn else "black",
        origin=chess.square_name(start),
        destination=chess.square_name(end),
        capture=None if capture is None else chess.square_name(capture),
        promotion=chess.piece_name(move.promotion) if move.promotion else None,
        rook=list(map(chess.square_name, rook)) if rook else None,
    )


def check(game, data, rows):
    assert not game.errors
    assert data["game_id"] and data["headers"] == dict(game.headers)
    assert chess.Board(data["initial_fen"]).fen() == game.board().fen()
    nodes = data["nodes"]
    indexed = {(n["parent_id"], n["uci"]): n for n in nodes}
    assert len(indexed) == len(nodes) == len(set(n["node_id"] for n in nodes))
    assert len(nodes) == len(list(walk(game)))
    ids = {game: None}
    main = []
    for child in walk(game):
        node = indexed[ids[child.parent], child.move.uci()]
        ids[child] = node["node_id"]
        assert ids[child] and node["mainline"] is child.is_mainline()
        assert node["san"] == child.san() and node["ply"] == child.ply() - game.ply()
        board = child.parent.board()
        assert chess.Board(node["before_fen"]).fen() == board.fen()
        assert node["geometry"] == geometry(board, child.move)
        board.push(child.move)
        assert chess.Board(node["after_fen"]).fen() == board.fen()
        assert node["comment"] == child.comment and sorted(node["nags"]) == sorted(
            child.nags
        )
        assert node.get("clock") == child.clock()
        assert all(
            node.get(k) is None for k in ("analysis", "start_seconds", "end_seconds")
        )
        if child.is_mainline():
            main.append(node)
    assert len(rows) == len(main)
    for row, node in zip(rows, main):
        assert row["game_id"] == str(data["game_id"])
        for key in ("node_id", "ply", "san", "uci", "comment"):
            assert row[key] == str(node[key])


def check_studio_exports(source):
    if "EXPORTS" not in os.environ:
        pytest.skip("Set EXPORTS to the normalized Studio export directory")
    root = Path(os.environ["EXPORTS"])
    data = demo() if source == "demo" else list(games(FIX / (source + ".pgn")))
    seen = set()
    for i, game in enumerate(data, 1):
        base = root / f"{source}-{i}"
        record = json.loads(base.with_suffix(".json").read_text())
        if source == "mixed" and i == 1:
            assert record["error"] and record["ply"] == 3 and record["game_index"] == 1
            continue
        assert record["game_id"] not in seen
        seen.add(record["game_id"])
        with base.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as stream:
            check(game, record, list(csv.DictReader(stream)))


@pytest.mark.parametrize(
    "field", ["parent_id", "after_fen", "geometry", "start_seconds", "comment", "csv"]
)
def test_checker_rejects_corruption(field):
    (game,) = games(FIX / "second.pgn")
    node = dict(
        node_id="m1",
        parent_id=None,
        mainline=True,
        ply=1,
        san="a8=N",
        uci="a7a8n",
        comment="",
        nags=[],
        before_fen=game.headers["FEN"],
        after_fen="N6k/8/8/8/8/8/8/4K3 b - - 0 40",
        geometry=dict(
            piece="pawn",
            color="white",
            origin="a7",
            destination="a8",
            capture=None,
            promotion="knight",
            rook=None,
        ),
    )
    data = dict(
        game_id="G",
        headers=dict(game.headers),
        initial_fen=node["before_fen"],
        nodes=[node],
    )
    row = dict(game_id="G", node_id="m1", ply="1", san="a8=N", uci="a7a8n", comment="")
    check(game, data, [row])
    if field == "csv":
        row["node_id"] = "other"
    else:
        node[field] = game.headers["FEN"] if field == "after_fen" else "wrong"
    with pytest.raises((AssertionError, KeyError)):
        check(game, data, [row])


def test_reference_geometry():
    _, game = games(FIX / "multi.pgn")
    nodes = list(game.mainline())
    assert geometry(nodes[4].parent.board(), nodes[4].move)["capture"] == "d5"
    assert geometry(nodes[5].parent.board(), nodes[5].move)["capture"] == "d6"
    assert geometry(nodes[-1].parent.board(), nodes[-1].move)["rook"] == ["h1", "f1"]
