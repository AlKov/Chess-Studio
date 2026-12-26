"""Local evidence. Material scores describe capture sequences on one square only."""

import chess
from collections import Counter
import re
import json
from contextlib import closing

V = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 100}
sq = chess.square_name
name = chess.piece_name


def gain(b, m, depth=6):
    target = m.to_square
    amount = 1 if b.is_en_passant(m) else V[b.piece_type_at(target)]
    if m.promotion:
        amount += V[m.promotion] - 1
    if not depth:
        return amount
    b.push(m)
    try:
        responses = b.generate_legal_captures(to_mask=chess.BB_SQUARES[target])
        return amount - max(
            [0] + [gain(b, x, depth - 1) for x in responses if x.to_square == target]
        )
    finally:
        b.pop()


def perspective(b, color):
    x = b.copy(stack=False)
    if x.turn != color:
        x.turn = color
        x.ep_square = None
    return x


def material(b):
    return sum(V[p.piece_type] * (1 if p.color else -1) for p in b.piece_map().values())


def features(board):
    result = {}
    for c in [True, False]:
        b = perspective(board, c)
        moves = list(b.legal_moves)
        pawns = b.pieces(chess.PAWN, c)
        enemy = b.pieces(chess.PAWN, not c)
        files = Counter(chess.square_file(s) for s in pawns)
        weak = []
        passed = []
        locked = []
        for s in pawns:
            f = s % 8
            tags = []
            if not (files[f - 1] or files[f + 1]):
                tags.append("isolated")
            if files[f] > 1:
                tags.append("doubled")
            if not b.attackers(c, s):
                tags.append("undefended")
            if s + (8 if c else -8) in enemy:
                locked.append(sq(s))
            if not any(abs(q % 8 - f) <= 1 and (q > s if c else q < s) for q in enemy):
                passed.append(sq(s))
            if tags:
                weak.append(sq(s) + " " + " ".join(tags))
        limited = []
        if not b.is_check() and not b.was_into_check():
            for s, p in b.piece_map().items():
                if p.color != c or p.piece_type in (1, 6):
                    continue
                options = [
                    m
                    for m in moves
                    if m.from_square == s and not b.is_attacked_by(not c, m.to_square)
                ]
                if len(options) <= 2:
                    limited.append(p.symbol().upper() + sq(s) + " " + str(len(options)))
        sole = Counter()
        attacked = []
        for q, p in b.piece_map().items():
            if p.color != c or p.piece_type == 6 or not b.is_attacked_by(not c, q):
                continue
            defenders = list(b.attackers(c, q))
            if len(defenders) == 1:
                sole[defenders[0]] += 1
            if not defenders:
                attacked.append(sq(q))
        king = b.king(c)
        routes = (
            [
                b.san(m)
                for m in moves
                if m.from_square == king
                and chess.square_distance(m.to_square, chess.E4)
                < chess.square_distance(king, chess.E4)
            ]
            if not b.was_into_check()
            else []
        )
        result["White" if c else "Black"] = dict(
            multiple_defensive_duties=[sq(s) for s, n in sole.items() if n > 1],
            attacked_without_geometric_defender=attacked,
            legal_king_steps_toward_e4=routes,
            pawn_break_candidates=(
                [
                    b.san(m)
                    for m in moves
                    if b.piece_type_at(m.from_square) == 1
                    and not b.is_capture(m)
                    and chess.BB_PAWN_ATTACKS[c][m.to_square] & int(enemy)
                ][:4]
                if not b.was_into_check()
                else []
            ),
            king=sq(b.king(c)),
            passed=passed,
            locked=locked,
            pawn_features=weak,
            limited_unattacked_destinations=limited,
        )
    return result


def phase(b, ply):
    if not b.occupied & ~(b.pawns | b.kings):
        return "Pawn ending"
    pieces = sum(
        V[p.piece_type] for p in b.piece_map().values() if p.piece_type not in (1, 6)
    )
    if pieces <= 20 or (not b.queens and pieces <= 26):
        return (
            " and ".join(
                name(t) for t in [5, 4, 3, 2] if b.pieces(t, True) or b.pieces(t, False)
            )
            + " ending"
        )
    if ply >= 32 or (
        ply >= 16
        and not b.castling_rights
        and sum(
            bool(b.piece_at(s) and b.piece_type_at(s) in (2, 3))
            for s in (1, 2, 5, 6, 57, 58, 61, 62)
        )
        <= 2
    ):
        return "Middlegame"
    return "Opening"


def connected(b, c):
    rooks = list(b.pieces(4, c))
    return any(y in b.attacks(x) for x in rooks for y in rooks if y != x)


def evaluate(f, reply):
    before = chess.Board(f["before"])
    b = chess.Board(f["position"])
    m = chess.Move.from_uci(f["uci"])
    src, dst = m.from_square, m.to_square
    c = before.turn
    moving = before.piece_type_at(src)
    after = perspective(b, c)
    signals = []
    if before.is_capture(m):
        f["capture_value"] = (
            1 if before.is_en_passant(m) else V[before.piece_type_at(dst)]
        )
        f["local_capture_balance"] = gain(before, m)
        if f["local_capture_balance"] < 0:
            signals.append(
                "material investment on " + sq(dst) + " · verify compensation"
            )
    f.update(signals=signals, material_white=material(b), phase=phase(b, f["ply"]))
    if moving in (2, 3) and src // 8 == (0 if c else 7) and dst // 8 != src // 8:
        signals.append("minor piece leaves back rank")
    if not connected(before, c) and connected(b, c):
        signals.append("rooks connected")
    if moving == 4 and any(s != dst and s % 8 == dst % 8 for s in b.pieces(4, c)):
        signals.append("doubled rooks")
    if (
        moving in (2, 3, 5)
        and chess.square_distance(dst, chess.D4) < chess.square_distance(src, chess.D4)
        and dst in (27, 28, 35, 36)
    ):
        signals.append("centralization")
    for s, p in b.piece_map().items():
        if (
            p.color != c
            and s != b.king(not c)
            and b.is_pinned(not c, s)
            and not before.is_pinned(not c, s)
        ):
            signals.append("new absolute pin on " + sq(s))
    if b.is_check() and len(b.checkers()) > 1:
        signals.append("double check")
    if not b.is_check() and not before.is_check():
        # A threat after a hypothetical pass is distinct from a forced win.
        for x in after.generate_legal_moves():
            if not after.gives_check(x):
                continue
            after.push(x)
            mate = after.is_checkmate()
            after.pop()
            if mate:
                signals.append("mate threat " + after.san(x))
                f["mate_threat"] = x.uci()
                break
    if moving in (3, 4, 5):
        for q in b.attacks(dst):
            p = b.piece_at(q)
            if not p or p.color == c:
                continue
            delta = (
                (q % 8 > dst % 8)
                - (q % 8 < dst % 8)
                + 8 * ((q // 8 > dst // 8) - (q // 8 < dst // 8))
            )
            rear = q + delta
            while 0 <= rear < 64 and chess.square_distance(rear, rear - delta) == 1:
                other = b.piece_at(rear)
                if other:
                    if (
                        other.color != c
                        and other.piece_type != 6
                        and other.piece_type != p.piece_type
                    ):
                        pattern = (
                            "relative pin"
                            if V[p.piece_type] < V[other.piece_type]
                            else "skewer"
                        )
                        signals.append(
                            "possible "
                            + pattern
                            + " along "
                            + sq(dst)
                            + "–"
                            + sq(q)
                            + "–"
                            + sq(rear)
                        )
                    break
                rear += delta
    targets = []
    defenses = []
    for x in f["changes"]:
        a = chess.parse_square(x["origin"])
        q = chess.parse_square(x["square"])
        victim = b.piece_type_at(q)
        attacker = b.piece_type_at(a)
        if x["kind"] == "defends":
            if (
                not x["pinned"]
                and len(b.attackers(c, q)) == 1
                and victim != 6
                and any(
                    y.to_square == q
                    and gain(b, y) <= 0
                    and V[b.piece_type_at(y.from_square)] >= V[victim]
                    for y in b.generate_legal_captures(to_mask=1 << q)
                )
            ):
                if victim != 1 and a == dst:
                    defenses.append(x)
            continue
        if victim == 6:
            targets.append(x)
            if a != dst and not before.is_castling(m):
                signals.append("discovered check")
            continue
        take = chess.Move(
            a, q, promotion=5 if attacker == 1 and q // 8 in (0, 7) else None
        )
        if not after.is_legal(take):
            continue
        net = gain(after, take)
        if victim != 1 and V[victim] == V[attacker] and a == dst and net == 0:
            cap = chess.Move(q, a)
            if b.is_legal(cap) and gain(b, cap) == 0:
                f["offer"] = dict(
                    piece=name(attacker),
                    target=name(victim),
                    square=sq(q),
                    response="unresolved",
                )
                if reply:
                    r = chess.Move.from_uci(reply["uci"])
                    f["offer"]["response"] = (
                        "accepted"
                        if r == cap
                        else (
                            "declined"
                            if r.from_square == q
                            else "not taken immediately"
                        )
                    )
                signals.append("balanced exchange available")
        if net <= 0:
            continue
        if victim == 1 and b.attackers(not c, q):
            continue
        targets.append(dict(x, net_on_square=net))
        if a != dst and not before.is_castling(m):
            signals.append("discovered attack on " + sq(q))
        if victim == 4 and attacker in (2, 3) and net >= 2:
            f["arithmetic"] = dict(
                attacker=name(attacker),
                value=3,
                target="rook",
                target_value=5,
                net_on_square=net,
                conditional=True,
            )
    targets.sort(
        key=lambda x: V[b.piece_type_at(chess.parse_square(x["square"]))], reverse=True
    )
    same = [x for x in targets if x["origin"] == sq(dst) and x["target"] != "pawn"]
    f["focus"] = targets[:1] or defenses[:1]
    if len(same) >= 2 and not any(
        y.to_square == dst and gain(b, y) > 0
        for y in b.generate_legal_captures(to_mask=1 << dst)
    ):
        f["focus"] = same[:2]
        f["motif"] = (
            name(moving).capitalize()
            + " fork · "
            + same[0]["target"]
            + " and "
            + same[1]["target"]
        )
        signals.append(f["motif"])
    if reply and not before.is_capture(m) and moving != 1 and not before.is_castling(m):
        r = chess.Move.from_uci(reply["uci"])
        if (
            any(
                x["origin"] == sq(dst)
                and x["square"] == sq(r.from_square)
                and x["target"] not in ("pawn", "king")
                for x in targets
            )
            and r.to_square != dst
            and not b.is_capture(r)
        ):
            f["tempo"] = "Threatened piece retreated in the game"
        elif f.get("mate_threat") and not before.is_check():
            f["tempo"] = "Immediate mate threat"
    x = next(iter(f["focus"]), None)
    f["caption"] = (
        "Checkmate"
        if b.is_checkmate()
        else f.get("motif")
        or (
            "Check"
            if b.is_check()
            else (
                f"{x['piece']} {x['kind']} {x['target']} on {x['square']}"
                if x
                else "Exchange offered" if f.get("offer") else ""
            )
        )
    )
    if re.search(
        r"less common|unusual|rare\b|not the most common|seldom|novelty|offbeat|not.*popular",
        f["note"],
        re.I,
    ):
        f["uncommon_note"] = True
    if f["phase"] == "Pawn ending":
        f["locked_white_pawns"] = features(b)["White"]["locked"]


def history(db, game, facts):
    date = game["headers"].get("Date", "")
    if not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", date):
        return
    keys = {chess.Board(f["before"]).epd(): Counter() for f in facts[:36]}
    with closing(db()) as con:
        for row in con.execute(
            "select data from games where json_extract(data,'$.headers.Date') < ?",
            (date,),
        ):
            old = json.loads(row[0])
            if not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", old["headers"].get("Date", "")):
                continue
            seen = set()
            for n in old["nodes"]:
                if not n["mainline"]:
                    continue
                if n["ply"] > 50:
                    break
                key = " ".join(n["before_fen"].split()[:4])
                if key in keys and key not in seen:
                    keys[key][n["san"]] += 1
                    seen.add(key)
    for f in facts[:36]:
        counts = keys[chess.Board(f["before"]).epd()]
        total = sum(counts.values())
        f["history"] = dict(
            earlier_local_games=total,
            played=counts[f["san"]],
            common=counts.most_common(3),
        )
        if total >= 20 and counts[f["san"]] / total <= 0.05:
            f["rare_local"] = True
