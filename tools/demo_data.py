"""Create a data folder with sample games, for screenshots, demos and trying the app without an account.

    python tools/demo_data.py <folder>
    set BLUNDERPRINT_DATA=<folder>   (PowerShell: $env:BLUNDERPRINT_DATA = "<folder>")
    blunderprint

The games are famous 19th-century games (public domain) and a few short traps. "DemoPlayer" always plays the
losing side, so the analysis has mistakes to find. Dates and ratings are spread over the last weeks.
"""
from __future__ import annotations

import datetime as dt
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

ME = "DemoPlayer"

# (white, black, result, time control, moves); ME replaces the losing side's name
GAMES = [
    ("Opponent A", ME, "1-0", "900+10",
     "1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 "
     "10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 "
     "17. Rd8#"),
    ("Opponent B", ME, "1-0", "600+0",
     "1. e4 e5 2. Nf3 d6 3. Bc4 Bg4 4. Nc3 g6 5. Nxe5 Bxd1 6. Bxf7+ Ke7 7. Nd5#"),
    (ME, "Opponent C", "0-1", "600+5",
     "1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 5. Nfd2 dxc4 6. bxc4 O-O 7. a3 Be7 8. d5 exd5 9. cxd5 Qxd5 "
     "10. e4 Qd4 11. Ra2 Bc5 12. Rc2 Qxf2#"),
    ("Opponent D", ME, "1-0", "1800+30",
     "1. e4 e5 2. f4 exf4 3. Bc4 Qh4+ 4. Kf1 b5 5. Bxb5 Nf6 6. Nf3 Qh6 7. d3 Nh5 8. Nh4 Qg5 9. Nf5 c6 "
     "10. g4 Nf6 11. Rg1 cxb5 12. h4 Qg6 13. h5 Qg5 14. Qf3 Ng8 15. Bxf4 Qf6 16. Nc3 Bc5 17. Nd5 Qxb2 "
     "18. Bd6 Bxg1 19. e5 Qxa1+ 20. Ke2 Na6 21. Nxg7+ Kd8 22. Qf6+ Nxf6 23. Be7#"),
    ("Opponent E", ME, "1-0", "900+10",
     "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4 5. c3 Ba5 6. d4 exd4 7. O-O d3 8. Qb3 Qf6 9. e5 Qg6 "
     "10. Re1 Nge7 11. Ba3 b5 12. Qxb5 Rb8 13. Qa4 Bb6 14. Nbd2 Bb7 15. Ne4 Qf5 16. Bxd3 Qh5 17. Nf6+ gxf6 "
     "18. exf6 Rg8 19. Rad1 Qxf3 20. Rxe7+ Nxe7 21. Qxd7+ Kxd7 22. Bf5+ Ke8 23. Bd7+ Kf8 24. Bxe7#"),
    ("Opponent F", ME, "1-0", "600+0",
     "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7#"),
    (ME, "Opponent G", "0-1", "600+0",
     "1. f3 e5 2. g4 Qh4#"),
]


def pgn(i: int, white: str, black: str, result: str, tc: str, moves: str, day: dt.date) -> str:
    rating = 1180 + 12 * i
    welo, belo = (rating, rating + 40) if white == ME else (rating + 40, rating)
    return (f'[Event "Demo game {i + 1}"]\n[Site "Demo"]\n[Date "{day:%Y.%m.%d}"]\n'
            f'[White "{white}"]\n[Black "{black}"]\n[Result "{result}"]\n[TimeControl "{tc}"]\n'
            f'[WhiteElo "{welo}"]\n[BlackElo "{belo}"]\n\n{moves} {result}\n\n')


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1]).resolve()
    if (folder / "trainer.db").exists():
        print(f"{folder} already has a database; choose an empty folder")
        return 1
    os.environ["BLUNDERPRINT_DATA"] = str(folder)

    from blunderprint import db, pgnio

    today = dt.date.today()
    text = "".join(pgn(i, w, b, r, tc, m, today - dt.timedelta(days=3 * (len(GAMES) - i)))
                   for i, (w, b, r, tc, m) in enumerate(GAMES))
    for g in pgnio.read_games(text):  # every move must be legal, or the game would be cut short
        assert not g.errors and g.end().board().is_checkmate(), g.headers["Event"]
    con = db.db()
    db.put("usernames", ME)
    new, dupes, unmatched = pgnio.import_text(con, text, [ME])
    print(f"{folder}: {len(new)} games imported ({dupes} already there, {unmatched} unmatched)")
    print("Start the app with BLUNDERPRINT_DATA pointing there; it analyses the games in the background.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
