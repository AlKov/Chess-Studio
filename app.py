import csv, io, json, hashlib, sqlite3, os
from pathlib import Path
from contextlib import closing
import chess.pgn, chess.svg
from flask import Flask, request, abort, Response

app = Flask(__name__)
app.config.update(
    TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"],
    MAX_CONTENT_LENGTH=16 * 1024**2,
    DATABASE=os.getenv("STUDIO_DB", "studio.sqlite"),
)


def db():
    c = sqlite3.connect(app.config["DATABASE"])
    c.row_factory = sqlite3.Row
    c.execute("pragma foreign_keys=on")
    return c


def init():
    with closing(db()) as c, c:
        c.executescript("""
  create table if not exists players(id integer primary key,name text,profile text default '{}');
  create table if not exists games(id text primary key,white integer references players,black integer references players,summary text,data text);
  create table if not exists sources(game text references games,name text,raw blob,primary key(game,name,raw));
  create table if not exists productions(id integer primary key,game text not null references games,title text not null,document text not null,version integer default 1);
  create table if not exists preferences(id integer primary key, body text);
  create table if not exists speech(hash text primary key, duration real, wav blob);
  pragma user_version=3;
  """)
        if (
            Path("demo.pgn").exists()
            and not c.execute("select 1 from games").fetchone()
        ):
            ingest(c, "Pgndemo4.pgn", Path("demo.pgn").read_bytes())


def resolve(c, name):
    if name in ("", "?"):
        return None
    aliases = [
        p["id"]
        for p in c.execute("select * from players")
        if name.casefold()
        in [
            n.strip().casefold()
            for n in json.loads(p["profile"]).get("aliases", "").split(";")
        ]
    ]
    if aliases:
        return aliases[0] if len(aliases) == 1 else None
    matches = [
        p["id"]
        for p in c.execute("select * from players")
        if name.casefold()
        in [
            n.strip().casefold()
            for n in [
                p["name"],
                *json.loads(p["profile"]).get("aliases", "").split(";"),
            ]
        ]
    ]
    if matches:
        return matches[0] if len(matches) == 1 else None
    return c.execute("insert into players(name) values(?)", (name,)).lastrowid


def parse(game, gid):
    nodes = []
    board = game.board()

    def visit(parent, pid, main, depth):
        for i, n in enumerate(parent.variations):
            m = n.move
            a, b = m.from_square, m.to_square
            square = chess.square_name
            cap = b if board.is_capture(m) else None
            if board.is_en_passant(m):
                cap = b - 8 if board.turn else b + 8
            rook = None
            if board.is_castling(m):
                rook = (
                    [square(a + 3), square(a + 1)]
                    if b > a
                    else [square(a - 4), square(a - 1)]
                )
            geom = dict(
                origin=square(a),
                destination=square(b),
                piece=chess.piece_name(board.piece_type_at(a)),
                color="white" if board.turn else "black",
                capture=square(cap) if cap is not None else None,
                rook=rook,
                promotion=chess.piece_name(m.promotion) if m.promotion else None,
            )
            node = dict(
                node_id=f"{gid}-{len(nodes)+1}",
                parent_id=pid,
                ply=depth,
                number=board.fullmove_number,
                mainline=main and i == 0,
                san=board.san(m),
                uci=m.uci(),
                before_fen=board.fen(),
                geometry=geom,
                nags=sorted(n.nags),
                comment=n.comment,
                starting_comment=n.starting_comment,
                clock=n.clock(),
            )
            board.push(m)
            node["after_fen"] = board.fen()
            nodes.append(node)
            visit(n, node["node_id"], node["mainline"], depth + 1)
            board.pop()

    visit(game, None, True, 1)
    return dict(
        game_id=gid,
        headers=dict(game.headers),
        initial_fen=board.fen(),
        comment=game.comment,
        nodes=nodes,
    )


def ingest(c, name, raw):
    stream = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline=None)
    report = []
    while True:
        start = stream.tell()
        g = chess.pgn.read_game(stream)
        if g is None:
            break
        chunk = raw[start : stream.tell()]
        gid = hashlib.sha256(chunk.strip().replace(b"\r\n", b"\n")).hexdigest()
        h = dict(g.headers)
        error = ""
        try:
            if g.errors:
                raise ValueError(str(g.errors[0]))
            if not g.board().is_valid() or not g.variations:
                raise ValueError("Invalid starting position or no moves")
            data = parse(g, gid)
            outcome = g.end().board().outcome()
            if outcome and h["Result"] != "*" and outcome.result() != h["Result"]:
                raise ValueError("Result conflicts with final position")
        except (ValueError, RecursionError) as e:
            error = str(e) or "Invalid game"
            data = dict(
                game_id=gid,
                headers=h,
                error=error,
                ply=g.end().ply() - g.ply() + 1,
                game_index=len(report) + 1,
                nodes=[],
            )
        ids = [resolve(c, h[k]) for k in ("White", "Black")]
        summary = dict(
            id=gid,
            h=h,
            source=name,
            error=error,
            count=sum(n["mainline"] for n in data["nodes"]),
        )
        added = c.execute(
            "insert or ignore into games values(?,?,?,?,?)",
            (gid, *ids, json.dumps(summary), json.dumps(data)),
        ).rowcount
        c.execute("insert or ignore into sources values(?,?,?)", (gid, name, chunk))
        report.append(
            f"{name} · {len(report)+1} · "
            + (error or ("Parsed" if added else "Duplicate"))
            + (" · unresolved player" if None in ids else "")
        )
    return report or [name + " · No games found"]


@app.before_request
def protect():
    if request.method == "POST" and request.headers.get("X-Studio") != "1":
        abort(403)


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/pieces/<symbol>")
def piece(symbol):
    if symbol not in list("KQRBNPkqrbnp"):
        abort(404)
    return Response(
        chess.svg.piece(chess.Piece.from_symbol(symbol)), mimetype="image/svg+xml"
    )


@app.get("/catalog")
def catalog():
    with closing(db()) as c:
        return dict(
            games=[
                dict(json.loads(r["summary"]), white=r["white"], black=r["black"])
                for r in c.execute(
                    "select summary,white,black from games order by rowid"
                )
            ],
            players=[
                dict(id=p["id"], name=p["name"], **json.loads(p["profile"]))
                for p in c.execute("select * from players")
            ],
        )


@app.post("/import")
def upload():
    report = []
    with closing(db()) as c, c:
        for f in request.files.getlist("files"):
            try:
                if f.filename.lower().endswith(".csv"):
                    for row in csv.DictReader(
                        io.StringIO(f.read().decode("utf-8-sig"))
                    ):
                        save(c, row)
                    report.append(f.filename + " · Players imported")
                else:
                    report.extend(ingest(c, f.filename, f.read()))
            except (UnicodeError, ValueError, KeyError) as e:
                report.append(f.filename + " · " + str(e))
    return report


def save(c, p):
    name = p["name"].strip()
    if not name:
        raise ValueError("Name required")
    pid = p.get("id") or resolve(c, name)
    if not pid:
        raise ValueError("Ambiguous player")
    profile = {
        k: p.get(k) or ""
        for k in ("title", "aliases", "bio", "style", "openings", "portrait")
    }
    old = c.execute("select name from players where id=?", (pid,)).fetchone()
    if old and name != old[0]:
        profile["aliases"] = ";".join(filter(None, [profile["aliases"], old[0]]))
    c.execute(
        "update players set name=?,profile=? where id=?",
        (name, json.dumps(profile), pid),
    )
    for r in c.execute("select id,summary from games").fetchall():
        h = json.loads(r["summary"])["h"]
        c.execute(
            "update games set white=?,black=? where id=?",
            (resolve(c, h["White"]), resolve(c, h["Black"]), r["id"]),
        )


@app.post("/profile")
def profile():
    with closing(db()) as c, c:
        save(c, request.json)
    return {}


@app.get("/game/<gid>.<fmt>")
def game(gid, fmt):
    with closing(db()) as c:
        r = c.execute("select data from games where id=?", (gid,)).fetchone()
        if not r:
            abort(404)
        if fmt == "pgn":
            return Response(
                c.execute(
                    "select raw from sources where game=? order by rowid", (gid,)
                ).fetchone()[0],
                mimetype="text/plain",
            )
        data = json.loads(r[0])
        if fmt == "json":
            return data
        if fmt != "csv":
            abort(404)
        buf = io.StringIO()
        writer = csv.DictWriter(
            buf,
            [
                "game_id",
                "node_id",
                "ply",
                "san",
                "uci",
                "comment",
                "before_fen",
                "after_fen",
            ],
            extrasaction="ignore",
        )
        writer.writeheader()
        for n in data["nodes"]:
            if n["mainline"]:
                writer.writerow(dict(n, game_id=gid))
        return Response(buf.getvalue(), mimetype="text/csv")


from production import register

register(app, db)

if __name__ == "__main__":
    init()
    app.run(port=5050)
