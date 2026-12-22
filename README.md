# Chess Studio

A local PGN library and board editor. Import UTF-8 PGNs, follow annotated variations, manage players and download original PGN, a JSON move tree or a mainline CSV. The first release focuses on inspection. Stockfish, voice, timeline editing and video production are future work.

## Start

Use Python 3.11 or 3.12. Run these commands in the project directory.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

On Windows PowerShell activate with `.venv\Scripts\Activate.ps1`. Open http://127.0.0.1:5050 and choose **Import PGN**. Use the left and right arrows to step, **Branches** to explore alternatives and the return arrow to restore the main line. A local demo.pgn in the project directory seeds an empty database on startup. No provider account or engine is required.

## Data

Keep this development server on loopback. Use trusted local files. The request limit is 16 MiB. Games and portraits persist in studio.sqlite (override with STUDIO_DB). Project names and selected game and move live in browser local storage. Projects share the catalog. Back up the database with the server stopped. Identical game chunks are deduplicated after trimming whitespace and normalizing CRLF. Different annotations can create separate entries. The PGN parser may ignore unrecognized tokens. Check the Source tab before relying on an import.

Import player CSV using **Import PGN**. Use the header below and separate aliases with semicolons. Editing a player updates links without rewriting game headers.

```csv
name,title,aliases,bio,style,openings
Alex North,IM,A. North;North A.,,Positional,English
```

## Tests

```sh
python -m pip install pytest
python -m pytest -q -rsx
```

Tests use temporary SQLite databases and exercise the Flask routes, filters on exported mainline data, duplicate handling, aliases, annotations and move geometry. Optional reference tests expect the ten-game 2013 match file saved as demo.pgn. Its first round has six single-level alternatives. The stricter nested-round-one assertion is tracked as an expected failure. No user files or credentials are required for synthetic tests.

Chess rules and SVG pieces are provided by [python-chess](https://python-chess.readthedocs.io/), GPL-3.0-or-later. The SVG piece artwork is by Cburnett.
