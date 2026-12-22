# Chess Studio

A local PGN library and board editor. Import UTF-8 PGNs, follow annotated variations, manage players and download original PGN, a JSON move tree or a mainline CSV. Select a game to start a narration project and preview its timeline.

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

Keep this development server on loopback. Use trusted local files. The request limit is 16 MiB. Games and portraits persist in studio.sqlite (override with STUDIO_DB). The library cursor lives in browser local storage. Project scripts live in SQLite. Projects share the catalog. Back up the database with the server stopped. Identical game chunks are deduplicated after trimming whitespace and normalizing CRLF. Different annotations can create separate entries. The PGN parser may ignore unrecognized tokens. Check the Source tab before relying on an import.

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

## Narration workspace · 0.2

Choose the cog on the dashboard. Set one global commentary prompt, narrator (DeepSeek or Gemini), model and temperature. Use the exact model name available to your account. Some provider models may ignore temperature. Test connection requests the provider's model list without a game or generation request. On the Text to speech tab choose an installed Mac voice and rate or OpenAI speech with separate voice instructions. Keys are kept in server memory only until quit. The settings, projects and WAV clips live in SQLite. Keep secrets out of the prompt.

Select a game and click **Start video production**. Resume returns to the most recent project for that game. **New project** creates a separate version. Open saved versions from the dashboard selector. Old browser bookmarks from 0.1 are not video projects.

The initial timeline combines a template introduction, PGN notes and quiet holds. Create narration sends your global brief, selected game metadata, positions, facts, comments and branch evidence to the selected provider. Only use content you have permission to share. Check the draft before applying it. The server checks cue order and completeness, not the factual accuracy of prose. No engine scores are generated. Generation can incur charges. On a long game, if a model truncates its JSON output, generate individual cues instead.

Create audio uses the current script, including unedited PGN comments if present. The Mac option uses local speech. The OpenAI option sends spoken text and voice instructions to OpenAI and may cost money. Cached audio is reused for unchanged text and voice settings. Play and scrub use clip durations where available, estimated timing otherwise. Script downloads include move IDs and timing sources. There is no word alignment, Stockfish integration or MP4 export in this release. Do not run this single-user service on a public interface.
