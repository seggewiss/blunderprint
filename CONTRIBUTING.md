# Development notes

Blunderprint is a personal project (see the [README](README.md#a-personal-project)): I don't take feature
requests, and issues and pull requests may be closed without a reply. This file holds the setup, checks and
conventions I work with.

## Setup

You need Python 3.12 or newer.

```powershell
git clone https://github.com/seggewiss/blunderprint
cd blunderprint
python -m venv .venv
.venv\Scripts\activate                 # macOS/Linux: source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e . --group dev           # the app, both optional extras and the dev tools
python tools/fetch_stockfish.py        # pinned Stockfish into engines/
pre-commit install
```

Run the app with `blunderprint` (or `python -m blunderprint`). To try it with sample games instead of your own
data, run `python tools/demo_data.py demo-data` and set `BLUNDERPRINT_DATA=demo-data`.

## Checks

CI runs these on Linux (Python 3.12 and 3.13) for every pull request and push to `main`. Run them before pushing:

```powershell
ruff check src tests tools
basedpyright
python -m pytest -m "not network"
```

- **Tests** live in `tests/`. Domain logic gets plain unit tests; UI changes get at least a smoke test with
  `pytest-qt`. Each test runs on a fresh data folder (see `tests/conftest.py`), and the Lichess client points at a
  closed port, so tests never touch your own data or lichess.org.
- Tests marked `network` talk to public Lichess endpoints. CI skips them; run `python -m pytest -m network`
  locally when you change tablebase or API code.
- Tests marked `engine` need Stockfish and are skipped without it.
- **Types**: basedpyright checks against a baseline (`.basedpyright/baseline.json`) of findings in code written
  before the type check existed. New code must be clean. If you fix baseline findings, run
  `basedpyright --writebaseline` and commit the smaller baseline.

## Conventions

- Domain modules (outside `src/blunderprint/ui/`) don't import Qt. See [docs/architecture.md](docs/architecture.md).
- Database changes need a migration in `db._migrate` that leaves the player's own edits alone.
- UI text is plain and specific: say what happens and what to do, without jargon. The same goes for errors.
- Keep the optional packages (`anthropic`, `bleak`) behind lazy imports.
- Add a line to the `Unreleased` section of [CHANGELOG.md](CHANGELOG.md) for anything a user would notice.

## Releases

1. Move the `Unreleased` entries in `CHANGELOG.md` under a new version heading with the date.
2. Set `__version__` in `src/blunderprint/__init__.py`.
3. Commit, then tag and push: `git tag v1.2.3 && git push origin v1.2.3`.

Nothing is built on GitHub. Build the portable Windows app locally with `python tools/make_portable.py` (add
`--zip` for an archive) and check it with `--selftest` on demo data (see [docs/architecture.md](docs/architecture.md#diagnostics)).
`python tools/release_notes.py 1.2.3` prints that version's changelog section.

## Electronic boards

Pegasus support is experimental and tested on one board. `eboard.py` has the protocol and the move tracker as
pure logic, so most fixes can come with a unit test in `tests/test_eboard.py`.
