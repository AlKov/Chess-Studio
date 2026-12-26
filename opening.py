"""Position names from lichess-org/chess-openings (CC0), plus verified extensions."""

import json
from pathlib import Path
import chess

INDEX = json.loads(Path(__file__).with_name("openings.json").read_text())


# Extend the named D78 tabiya by three legal moves, without assigning
# a new variation name or using any player, event or PGN metadata.
def extend_d78():
    board = chess.Board()
    for san in "d4 Nf6 c4 g6 Nf3 Bg7 g3 O-O Bg2 c6 O-O d5".split():
        board.push_san(san)
    eco, name, _ = next(x for x in INDEX[board.epd()] if x[0] == "D78")
    for san in "b3 Bf5 Bb2".split():
        board.push_san(san)
        INDEX.setdefault(
            board.epd(), [[eco, name, " ".join(m.uci() for m in board.move_stack)]]
        )


extend_d78()


def match(board):
    entries = INDEX.get(board.epd(), [])
    if not entries:
        return None
    played = " ".join(m.uci() for m in board.move_stack)
    exact = next((r for r in entries if r[2] == played), None)
    if not exact and len(entries) > 1:
        return None
    eco, name, reference = exact or entries[0]
    return dict(eco=eco, name=name, reference=reference, transposition=not bool(exact))


def cues(facts):
    """Speak the early classification and subsequent changes of family."""
    result = {}
    for row in facts:
        opening = row.get("opening")
        if not opening:
            continue
        name = opening["name"].split(":")[0]
        ply = row["ply"]
        if ply == 1 and any(x.get("opening") for x in facts[1:4]):
            continue
        if (
            ply == 2
            and facts[0].get("opening")
            and facts[0]["opening"]["name"].split(":")[0] == name
            and any(x.get("opening") for x in facts[2:4])
        ):
            continue
        if name not in result.values():
            result[ply] = name
    return result


def apply_names(rows, facts):
    names = cues(facts)
    for row in rows:
        i = row["ply"]
        if i not in names:
            continue
        name = names[i]
        if name.casefold().replace("’", "'") not in row["text"].casefold().replace(
            "’", "'"
        ):
            prefix = (
                "We’ve transposed into the "
                if facts[i - 1]["opening"]["transposition"]
                else "This is the "
            )
            row["text"] = (prefix + name + ". " + row["text"]).strip()
