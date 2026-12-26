"""Choose teaching moments from positions and legal continuations, independent of player names."""

import chess, re, position
from collections import Counter
from functools import lru_cache
import opening


@lru_cache(maxsize=1)
def theory():
    refs = set()
    for entries in opening.INDEX.values():
        for _, _, path in entries:
            tokens = path.split()
            for i in range(1, len(tokens) + 1):
                refs.add(" ".join(tokens[:i]))
    return refs


def prepare(facts):
    last = None
    path = []
    previous = {}
    captures = []
    for i, f in enumerate(facts):
        position.evaluate(f, facts[i + 1] if i + 1 < len(facts) else None)
        b = chess.Board(f["position"])
        path.append(f["uci"])
        f["reference"] = bool(
            f["opening"]
            or (
                i < 50
                and facts[0]["before"] == chess.STARTING_FEN
                and " ".join(path) in theory()
            )
        )
        # Avoid declaring distinct endgames inside a forced sequence of trades.
        if (
            last
            and f["phase"].endswith("ending")
            and any(
                position.phase(chess.Board(n["position"]), n["ply"]) != f["phase"]
                for n in facts[i + 1 : i + 4]
            )
        ):
            f["phase"] = last
        if f["phase"] != last:
            f["phase_change"] = f["phase"]
            last = f["phase"]
        if "Capture" in f["facts"]:
            captures.append(i)
        if len(captures) >= 3 and captures[-3] >= i - 4 and captures[-1] == i:
            f["signals"].append("simplification · three or more recent captures")
        if (
            i >= 2
            and "Capture" in facts[i - 2]["facts"]
            and f["uci"][2:4] == facts[i - 2]["uci"][2:4]
            and "Capture" in f["facts"]
            and "Check" in facts[i - 1]["facts"]
        ):
            f["signals"].append(
                "check between captures · inspect for intermediate move"
            )
        if f.get("motif"):
            for j in range(max(0, i - 6), i):
                if (
                    "Capture" in facts[j]["facts"]
                    and facts[j]["side"] == f["side"]
                    and "x" in facts[j]["san"]
                    and facts[j]["san"][0] in "QR"
                ):
                    facts[j]["combination_to"] = f["ply"]
        for q in f["focus"]:
            if q["square"] in previous:
                f["signals"].append("pressure returns to " + q["square"])
            previous[q["square"]] = f["ply"]
    named = [f for f in facts[:36] if f["opening"] and ":" in f["opening"]["name"]]
    if named:
        named[-1]["variation_name"] = named[-1]["opening"]["name"]
    return facts


def plan(facts, choices=None):
    choices = choices or {}
    first = True
    streak = Counter()
    book = True
    for i, f in enumerate(facts):
        e = f.get("engine") or {}
        score = 0
        reasons = []

        def mark(n, why):
            nonlocal score
            score = max(n, score)
            reasons.append(why)

        if e.get("played") and "cp" in e["played"] and e["played"]["cp"] is not None:
            v = e["played"]["cp"]
            f["balance"] = (
                "equal range"
                if abs(v) <= 25
                else ("White" if v > 0 else "Black")
                + " · "
                + next(
                    label
                    for threshold, label in [
                        (60, "slight"),
                        (120, "noticeable"),
                        (200, "clear"),
                        (400, "substantial"),
                        (float("inf"), "potentially decisive"),
                    ]
                    if abs(v) <= threshold
                )
            )
            if i >= 6:
                scores = [
                    r.get("engine", {}).get("played", {}).get("cp")
                    for r in facts[i - 6 : i + 1]
                ]
                if None not in scores and abs(v - scores[0]) >= 65:
                    f["trend_last_seven_plies_cp"] = v - scores[0]
        if e.get("rank") == 1:
            streak[f["side"]] += 1
        else:
            streak[f["side"]] = 0
        if streak[f["side"]] >= 5:
            f["first_choice_streak"] = streak[f["side"]]
        if e.get("pivot"):
            mark(91, "expected score dropped")
        if e.get("rechecked") and (e.get("gap_cp") or 0) >= 120:
            mark(86, "large gap to second choice")
            opts = e["options"]
            if (
                opts[0]["cp"] is not None
                and abs(opts[0]["cp"]) <= 35
                and (opts[1]["cp"] is None or abs(opts[1]["cp"]) >= 150)
            ):
                f["precision"] = "One searched option holds the balance at this depth"
        if f.get("motif"):
            mark(97, f["motif"])
        if f.get("mate_threat"):
            mark(80, "mate threat")
        if f.get("combination_to"):
            mark(77, "exchange sequence leads to a fork")
        if f.get("local_capture_balance", 0) < 0 and f.get("combination_to"):
            mark(89, "temporary material sacrifice")
        if f.get("arithmetic"):
            mark(68, "possible material gain")
        if f.get("offer"):
            recent = sum(
                1
                for n in facts[max(0, i - 12) : i + 1]
                if n["side"] == f["side"] and n.get("offer")
            )
            if recent >= 2:
                f["signals"].append(
                    "repeated exchange offers · possible simplification"
                )
            mark(42, "exchange " + f["offer"]["response"])
        if f.get("tempo"):
            mark(50, f["tempo"])
        if f.get("phase_change") and i:
            mark(60, f["phase"])
        if f.get("uncommon_note"):
            mark(70, "annotation flags an unusual choice")
        if f.get("rare_local"):
            mark(73, "rare in dated library")
        history = f.get("history", {})
        if (
            i < 36
            and first
            and (
                f.get("uncommon_note")
                or f.get("rare_local")
                or (
                    e.get("options")
                    and (e["rank"] or 99) > 3
                    and e["expected_points_lost_pct"] >= 3
                )
            )
        ):
            f["departure"] = "Investigate · historical novelty unconfirmed"
            mark(88, "first opening comparison")
            first = False
        if not (f["reference"] or history.get("played", 0) >= 5) or score >= 68:
            book = False
        f["book"] = book
        f.update(
            priority=score, reasons=reasons, choice=choices.get(str(i + 1), "auto")
        )
    selected = []
    for f in sorted(facts, key=lambda x: -x["priority"]):
        if f["choice"] == "skip":
            continue
        if f["choice"] == "include" or (
            len(selected) < 5
            and f["priority"] >= 50
            and all(abs(f["ply"] - n) >= 4 for n in selected)
        ):
            selected.append(f["ply"])
    for f in facts:
        f["highlight"] = f["ply"] in selected
        f["treatment"] = (
            "skip"
            if f["choice"] == "skip"
            else (
                "explain"
                if f["highlight"]
                else "compress" if f["book"] else "quiet unless instructive"
            )
        )
        if f["highlight"] or f.get("phase_change") or f is facts[-1]:
            f["strategy"] = position.features(chess.Board(f["position"]))
    if facts:
        for f in facts:
            if f.get("offer") and f["ply"] < len(facts):
                facts[f["ply"]]["exchange_reply"] = f["offer"]["response"]
        final = chess.Board(facts[-1]["position"])
        outcome = final.outcome()
        facts[-1]["termination"] = (
            outcome.termination.name
            if outcome
            else "Use recorded result only. Termination mechanism unverified."
        )
    return facts


def early_fork(facts):
    # Try the same check earlier. Does taking back after losing the forking
    # piece allow immediate mate? This is one possible line, never forced.
    for i, f in enumerate(facts):
        if not f.get("motif") or "king" not in f["motif"]:
            continue
        m = chess.Move.from_uci(f["uci"])
        for j in range(i - 2, max(0, i - 9), -2):
            a = facts[j - 1]
            if a.get("choice") == "skip" or facts[j].get("choice") in ("skip", "arrow"):
                continue
            b = chess.Board(a["position"])
            if (
                not b.is_legal(m)
                or b.piece_type_at(m.from_square) != 2
                or not b.gives_check(m)
            ):
                continue
            b.push(m)
            for cap in list(b.generate_legal_captures(to_mask=1 << m.to_square)):
                taken = b.copy(stack=False)
                taken.push(cap)
                for reply in list(
                    taken.generate_legal_captures(to_mask=1 << m.to_square)
                ):
                    end = taken.copy(stack=False)
                    end.push(reply)
                    for finish in list(end.legal_moves):
                        if not end.gives_check(finish):
                            continue
                        end.push(finish)
                        if end.is_checkmate():
                            return a, [m, cap, reply, finish]
                        end.pop()
    return None


def pv(b, option, length):
    moves = []
    for s in option["line"].split():
        san = s.split(".")[-1]
        if san:
            m = b.parse_san(san)
            moves.append(m)
            b.push(m)
        if len(moves) >= length:
            break
    return moves


def lesson(facts, overrides=None, result=None):
    overrides = overrides or {}
    frames = []

    def add(a, title, kind, **kw):
        frames.append(
            dict(
                anchor=a["ply"],
                title=title,
                kind=kind,
                text="",
                fen=a["position"],
                last=[],
                **kw
            )
        )

    def branch(a, moves, reason, quiz=False):
        if not moves:
            return
        if quiz:
            add(a, "Your move", "question", reason=reason)
            add(a, "Think", "pause")
        b = chess.Board(a["position"])
        for m in moves:
            title = str(b.fullmove_number) + (". " if b.turn else "…") + b.san(m)
            b.push(m)
            frames.append(
                dict(
                    anchor=a["ply"],
                    title=title,
                    kind="variation",
                    reason=reason,
                    text="",
                    fen=b.fen(),
                    last=[
                        chess.square_name(m.from_square),
                        chess.square_name(m.to_square),
                    ],
                )
            )
        add(a, "Game", "restore", reason=reason)

    manual = next(
        (
            i
            for i, f in enumerate(facts)
            if i and f.get("choice") == "line" and f.get("engine", {}).get("options")
        ),
        None,
    )
    pair = early_fork(facts)
    if manual is not None:
        opts = facts[manual]["engine"]["options"]
        opt = next((o for o in opts if o["uci"] != facts[manual]["uci"]), opts[0])
        anchor = facts[manual - 1]
        branch(
            anchor,
            pv(chess.Board(anchor["position"]), opt, 6),
            "Selected engine line",
            True,
        )
    elif pair:
        branch(
            *pair,
            "Premature check. If both captures follow, show why the last move mates. Contrast with the later fork.",
            True
        )
    else:
        candidates = []
        for i, f in enumerate(facts):
            e = f.get("engine") or {}
            if not i or not e.get("options") or f.get("choice") in ("skip", "arrow"):
                continue
            best = e["options"][0]
            avoided = best["uci"] == e["played"]["uci"]
            if avoided:
                if len(e["options"]) < 2:
                    continue
                second = e["options"][1]
                if best["cp"] is None or abs(best["cp"]) > 45:
                    continue
                if (
                    second["cp"] is not None
                    and (best["cp"] - second["cp"])
                    * (1 if f["side"] == "white" else -1)
                    < 150
                ):
                    continue
                best = second
            elif not e.get("pivot"):
                continue
            candidates.append((f.get("priority", 0), i, best, avoided))
        if candidates:
            _, i, opt, avoided = max(candidates, key=lambda x: x[0])
            a = facts[i - 1]
            branch(
                a,
                pv(chess.Board(a["position"]), opt, 6),
                (
                    "Inferior alternative avoided in the game"
                    if avoided
                    else "Engine improvement over the game"
                ),
                True,
            )
    used = {x["anchor"] for x in frames}
    for i, f in enumerate(facts):
        if not i or i in used or f.get("choice") == "skip":
            continue
        if f.get("choice") != "arrow" and not (
            f.get("highlight")
            and (f.get("departure") or f.get("engine", {}).get("pivot"))
        ):
            continue
        e = f.get("engine", {})
        opts = [o for o in e.get("options", []) if o["uci"] != f["uci"]]
        for o in opts[: 2 if f.get("choice") == "arrow" else 1]:
            add(
                facts[i - 1],
                chess.Board(f["before"]).san(chess.Move.from_uci(o["uci"])),
                "arrow",
                arrow={"from": o["uci"][:2], "to": o["uci"][2:4]},
                rank=e["options"].index(o) + 1,
                played_rank=e.get("rank"),
            )
    if facts and result == "1/2-1/2" and facts[-1].get("choice") != "skip":
        a = facts[-1]
        for k, opt in enumerate(a.get("engine", {}).get("continuations", [])):
            branch(
                a,
                pv(chess.Board(a["position"]), opt, 8 if k else 14),
                "After the recorded draw · possible continuation "
                + str(k + 1)
                + ". Explain barriers, avoid claiming proof.",
            )
    if not frames:
        return None
    frames.sort(key=lambda s: s["anchor"])
    return dict(anchor=frames[0]["anchor"], frames=frames)


def brief(facts):
    return dict(
        first_choices={
            side: dict(
                Counter(
                    str(f["engine"]["rank"])
                    for f in facts
                    if f.get("engine") and f["side"] == side
                )
            )
            for side in ("black", "white")
        },
        highlights=[f["ply"] for f in facts if f["highlight"]],
        instruction="Local history excludes undated and later games. Frequency is distinct from strength. Never infer novelty. Count exact matches only. Explain phase changes for both sides, simplification and why the result makes sense. Avoid motives and unverified draw agreements.",
    )


def trim(rows, facts):
    required = opening.cues(facts)
    for row, f in zip(rows[1:], facts):
        if f.get("choice") == "skip" or (
            f is not facts[-1]
            and f.get("book")
            and f["ply"] > 2
            and not f.get("variation_name")
            and f["ply"] not in required
            and not f.get("highlight")
            and not f.get("phase_change")
        ):
            row["text"] = ""
