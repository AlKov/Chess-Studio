"""Local UCI search, deterministic interpretation and per-library job cache."""

import os, shutil, threading, hashlib, json
from contextlib import closing
from pathlib import Path
import chess, chess.engine


def binary():
    return next(
        (
            p
            for p in (
                os.getenv("STOCKFISH_PATH"),
                str(
                    Path(__file__).resolve().parent
                    / "stockfish"
                    / "stockfish-macos-universal"
                ),
                "/opt/homebrew/bin/stockfish",
                "/usr/local/bin/stockfish",
                "/usr/games/stockfish",
                shutil.which("stockfish"),
            )
            if p and os.path.isfile(p) and os.access(p, os.X_OK)
        ),
        None,
    )


def relations(board, move):
    """Compare links by piece identity, including discovered attacks."""
    side = board.turn
    ids = {s: s for s in board.piece_map()}

    def links():
        out = {}
        for s, p in board.piece_map().items():
            if p.color != side:
                continue
            for q in board.attacks(s):
                target = board.piece_at(q)
                if target:
                    out[(ids[s], ids[q], p.piece_type)] = dict(
                        piece=chess.piece_name(p.piece_type),
                        origin=chess.square_name(s),
                        target=chess.piece_name(target.piece_type),
                        square=chess.square_name(q),
                        kind="defends" if target.color == side else "attacks",
                        pinned=board.is_pinned(side, s),
                    )
        return out

    old = links()
    ids[move.to_square] = ids.pop(move.from_square)
    if board.is_castling(move):
        rank = chess.square_rank(move.from_square)
        right = board.is_kingside_castling(move)
        ids[chess.square(5 if right else 3, rank)] = ids.pop(
            chess.square(7 if right else 0, rank)
        )
    board.push(move)
    try:
        new = links()
        return [v for k, v in new.items() if k not in old]
    finally:
        board.pop()


def search(engine, board, played, depth, cancel, width=3):
    def run(roots=None):
        with engine.analysis(
            board,
            chess.engine.Limit(depth=depth),
            multipv=width if roots is None else 1,
            root_moves=roots,
        ) as stream:
            for info in stream:
                if cancel.is_set():
                    raise InterruptedError
            return stream.multipv

    def pack(info):
        score = info["score"].white()
        pv = info["pv"][: 14 if played is None else 6]
        return dict(
            cp=score.score(),
            mate=score.mate(),
            uci=pv[0].uci(),
            line=board.variation_san(pv),
            depth=info["depth"],
        )

    rows = run()
    if played is None:
        return list(map(pack, rows))
    rank = next((i for i, r in enumerate(rows, 1) if r["pv"][0] == played), None)
    actual = rows[rank - 1] if rank else run([played])[0]
    return dict(options=list(map(pack, rows)), played=pack(actual), rank=rank)


def interpret(raw, side):
    top = raw["options"][0]
    played = raw["played"]

    def value(s):
        return (
            chess.engine.Cp(s["cp"])
            if s["cp"] is not None
            else chess.engine.Mate(s["mate"])
        )

    def expectation(s):
        v = value(s)
        return (v if side else -v).wdl(model="sf16").expectation()

    loss = max(0, round((expectation(top) - expectation(played)) * 100, 1))
    cp = played["cp"]
    edge = (
        "Forced mate for " + ("White" if played["mate"] > 0 else "Black")
        if cp is None
        else (
            "Roughly equal"
            if abs(cp) < 35
            else ("White" if cp > 0 else "Black") + " favored"
        )
    )
    return dict(expected_points_lost_pct=loss, assessment=edge, pivot=loss >= 10)


def analyse(engine, board, m, cancel):
    def gap(r):
        choices = r["options"]
        if len(choices) < 2:
            return None

        def relative(x):
            v = x["cp"] if x["cp"] is not None else (10000 if x["mate"] > 0 else -10000)
            return v if board.turn else -v

        return relative(choices[0]) - relative(choices[1])

    raw = search(engine, board, m, 11, cancel)
    close = interpret(raw, board.turn)["pivot"] or (gap(raw) or 0) >= 85
    extend = raw["rank"] is None and board.fullmove_number <= 18
    if close or extend:
        raw = search(engine, board, m, 15 if close else 12, cancel, 5 if extend else 3)
    return dict(**raw, **interpret(raw, board.turn), gap_cp=gap(raw), rechecked=close)


def register(app, db, fetch):
    lock = threading.Lock()
    task = {}

    def key(data, path):
        stat = os.stat(path)
        return hashlib.sha256(
            f"v4:11:15:5:{path}:{stat.st_size}:{stat.st_mtime_ns}:{data}".encode()
        ).hexdigest()

    def cached(data):
        path = binary()
        if not path:
            return None
        with closing(db()) as c:
            c.execute(
                "create table if not exists engine_cache (id text primary key, result text)"
            )
            row = c.execute(
                "select result from engine_cache where id=?", (key(data, path),)
            ).fetchone()
            return json.loads(row[0]) if row else None

    def worker(data, path, event):
        try:
            ident = key(data, path)
            game = json.loads(data)
            b = chess.Board(game["initial_fen"])
            results = []
            with chess.engine.SimpleEngine.popen_uci(path, timeout=20) as engine:
                name = engine.id["name"]
                for node in game["nodes"]:
                    if not node["mainline"]:
                        continue
                    if event.is_set():
                        raise InterruptedError
                    m = b.parse_uci(node["uci"])
                    results.append(analyse(engine, b, m, event))
                    b.push(m)
                    task["done"] = len(results)
                if (
                    results
                    and not b.is_game_over()
                    and game["headers"].get("Result") in ("1/2-1/2", "1-0", "0-1")
                ):
                    results[-1]["continuations"] = search(engine, b, None, 16, event, 2)
            if event.is_set():
                raise InterruptedError
            with closing(db()) as c, c:
                c.execute(
                    "insert or replace into engine_cache values (?,?)",
                    (ident, json.dumps(dict(name=name, rows=results))),
                )
            task["state"] = "ready"
        except InterruptedError:
            task["state"] = "cancelled"
        except Exception:
            app.logger.exception("Stockfish failure")
            task["state"] = "failed"

    @app.route("/productions/<int:pid>/analysis", methods=["GET", "POST"])
    def api(pid):
        from flask import request

        data = fetch(pid)["data"]
        path = binary()
        if not path:
            return dict(state="missing")
        with lock:
            if task.get("state") == "running":
                if task["pid"] != pid:
                    return dict(state="busy")
                if request.method == "POST" and request.json.get("cancel"):
                    task["event"].set()
                return dict(state="running", done=task["done"])
            result = cached(data)
            if result:
                return dict(state="ready", name=result["name"])
            if request.method == "POST" and not request.json.get("cancel"):
                event = threading.Event()
                task.update(pid=pid, event=event, state="running", done=0)
                threading.Thread(
                    target=worker, args=(data, path, event), daemon=True
                ).start()
                return dict(state="running", done=0)
            return dict(
                state=(
                    task["state"]
                    if task.get("pid") == pid
                    and task["state"] in ("failed", "cancelled")
                    else "idle"
                )
            )

    def enrich(data, facts):
        result = cached(data)
        if result:
            for row, analysis in zip(facts, result["rows"]):
                row["engine"] = analysis
        return facts

    return enrich
