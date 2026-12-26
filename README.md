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

Create audio uses the current script, including unedited PGN comments if present. The Mac option uses local speech. The OpenAI option sends spoken text and voice instructions to OpenAI and may cost money. Cached audio is reused for unchanged text and voice settings. Play and scrub use clip durations where available, estimated timing otherwise. Script downloads include move IDs and timing sources. There is no word alignment or MP4 export in this release. Do not run this single-user service on a public interface.

## Opening evidence · 0.2.1

The local index contains 3,865 named lines from [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0, files a.tsv through e.tsv). Each key is the final EPD of a line and each entry stores its ECO, name and UCI move order. The additional D78 continuation 7.b3 Bf5 8.Bb2 is a local extension of the indexed Classical Variation, Original Defense position. Name changes are checked against board positions. An opening name does not establish popularity, novelty or the end of theory.

New projects keep PGN comments in the evidence panel, separate from speech. Existing scripts and custom prompts remain unchanged. Generate a fresh draft to replace an old script. The original factory prompt is upgraded when still unmodified.

### 0.3 analysis preview

Start a production and select Analyze game. The local UCI engine runs one job at a time, on demand. Set STOCKFISH_PATH to an executable or install Stockfish on PATH. The Mac test package includes the universal Stockfish 19 distribution, license, source and build scripts. Results are cached in the library using game data, executable identity and search settings. Reopen a production to reuse them. Cancel discards incomplete results.

Scores use White's perspective in pawns and signed mate distances. Depth 11 MultiPV compares up to three choices before a move. A separate restricted search scores other played moves. Estimated expected-score drops of at least 10 percentage points from the mover's perspective trigger a depth 15 repeat. Only drops still above threshold receive pivot markers. This heuristic uses python-chess's sf16 WDL model and is not calibrated to Stockfish 19. Rankings at finite depth are provisional. No unique-move or brilliance certification.

Select a cue and click a variation to pause history, see the recommendation and play up to six hypothetical half-moves. Return to game restores the same cue. Variations are interactive previews, not voiced segments. Green and red show newly connected friendly and enemy pieces, excluding pinned sources in the display. These geometric relationships do not ensure a legal or sound capture.

Create narration includes available analysis and PGN notes with the global prompt. Before analysis it uses board evidence alone. Review before speech. Text checks cover selected English phrases and do not prove every claim. Intro holds for at least ten seconds.

### 0.4.0 commentary intelligence test build

Analyze a game, navigate Highlights and inspect individual decisions in Analyzer inspector. Include, skip, arrow and variation choices affect the next draft. Preview analysis attaches a silent preview. Remove lesson disables automatic analysis until re-enabled. The speed control applies only to silent opening cues. Analysis tracks use separate cue IDs after the game IDs, anchored to the preceding board. The narrator supplies speech for both tracks. No round-specific scripts are used.

Opening frequency uses only earlier, fully dated games available in the local library. Named position matches and historical frequencies are independent. Missing data cannot establish novelty. Opening moves outside the first three may be searched with five candidates. Large first-to-second gaps trigger deeper verification. The numeric priority and position tags are editorial heuristics. Exchange calculations consider recaptures on one square up to six replies and can miss intermediate tactics. The engine can propose two post-game continuations for a playable draw. These illustrate possibilities and do not establish the players' reasons for ending play.

For a local test, set STOCKFISH_PATH to a UCI executable and run python -m pytest -q. Online service tests use simulated responses. Source bundles exclude the private demo game and the standalone engine.

The public checkout uses initials and a plain move panel when custom artwork is absent. Player portraits can be added locally. Optional private sidebar art belongs at `static/motion/rail.png` (288 × 1080).
