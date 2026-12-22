"""Read every book page photo in a folder and write a report to look through: Phase 0's books test.

    python tools/read_pages.py PHOTOS [--model models/diagrams.npz] [--out PHOTOS/report]

For each photo (JPEG or PNG) the report shows the page with its diagrams numbered in reading order and, per
diagram, the straightened board, what the reader made of it, and the squares it wants you to check (orange).

With a truth.txt in the folder, the report also counts how many squares were read right, and how many wrong ones
weren't among those shown to check (red). One line per diagram, the side to move (w or b) optional:

    # photo        diagram  position (piece placement as in FEN, White at the bottom)   to move
    page-1.jpg     1        6k1/5ppp/8/8/8/8/1q3PPP/3R2K1                                b

readings.txt in the report folder has the same format with what was read: copy it to truth.txt and correct the
wrong lines. tools/train_diagrams.py --pages PHOTOS then learns your book's pieces from it.
"""
from __future__ import annotations

import argparse
import html
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.svg
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from blunderprint import diagrams

PHOTO_TYPES = {".jpg", ".jpeg", ".png"}
UNSURE, WRONG = "#fbb315aa", "#dc3c3dcc"   # the design system's warn and critical


def photos(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in PHOTO_TYPES)


@dataclass(frozen=True)
class Truth:
    placement: str
    black_to_move: bool | None = None   # None: the line doesn't say


def read_truth(folder: Path) -> dict[tuple[str, int], Truth]:
    """truth.txt as {(photo name, diagram number): what the diagram shows}."""
    path = folder / "truth.txt"
    truth: dict[tuple[str, int], Truth] = {}
    if not path.is_file():
        return truth
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) not in (3, 4) or (len(parts) == 4 and parts[3] not in ("w", "b")):
            raise SystemExit(f"truth.txt line {number}: write the photo, the diagram number, the position and, "
                             f"if you like, who is to move (w or b).")
        try:
            chess.BaseBoard(parts[2])
        except ValueError:
            raise SystemExit(f"truth.txt line {number}: {parts[2]} isn't a piece placement.") from None
        truth[(parts[0], int(parts[1]))] = Truth(parts[2], parts[3] == "b" if len(parts) == 4 else None)
    return truth


def placement_symbols(board_fen: str) -> list[str]:
    """A piece placement as 64 symbols, a8, b8 ... h1, in the reader's numbering."""
    board = chess.BaseBoard(board_fen)
    return [(p.symbol() if (p := board.piece_at(diagrams.square_at(i))) else ".") for i in range(64)]


@dataclass
class Result:
    photo: Path
    seconds: float
    readings: list[diagrams.Diagram]
    boards: list[np.ndarray]


def read_all(folder: Path, model: diagrams.SquareModel) -> list[Result]:
    results = []
    for path in photos(folder):
        image = diagrams.load_image(path)
        started = time.monotonic()
        readings = diagrams.read_page(image, model)
        seconds = time.monotonic() - started
        boards = [diagrams.board_image(image, d.outline) for d in readings]
        results.append(Result(path, seconds, readings, boards))
        print(f"{path.name}: {len(readings)} diagrams in {seconds:.1f} s")
    return results


def write_report(results: list[Result], truth: dict[tuple[str, int], Truth], out: Path) -> str:
    out.mkdir(parents=True, exist_ok=True)
    squares = shown = right = wrong = hidden = checked = turns = turns_right = 0
    sections = []
    lines = ["# photo  diagram  position  to move (what the reader saw: correct the wrong lines, save as truth.txt)"]
    for result in results:
        page = diagrams.load_image(result.photo)
        overview = page.copy()
        thickness = max(2, page.shape[1] // 400)
        cards = []
        for number, (reading, board) in enumerate(zip(result.readings, result.boards, strict=True), 1):
            cv2.polylines(overview, [diagrams.polygon(reading.outline).astype(np.int32)], True, (80, 200, 80), thickness)
            top_left = diagrams.corners(reading.outline)[0]
            cv2.putText(overview, str(number), tuple(int(v) for v in top_left + [8, 8 + 30 * thickness // 2]),
                        cv2.FONT_HERSHEY_SIMPLEX, thickness * 0.8, (40, 40, 220), thickness * 2)
            board_name = f"{result.photo.stem}-{number}.png"
            cv2.imwrite(str(out / board_name), board)
            to_move = "b" if reading.black_to_move else "w"
            lines.append(f"{result.photo.name}  {number}  {reading.board_fen()}  {to_move}")
            squares += 64
            shown += len(reading.unsure)
            fill = {diagrams.square_at(i): UNSURE for i in reading.unsure}
            verdict = ""
            expected = truth.get((result.photo.name, number))
            if expected is not None and expected.black_to_move is not None:
                turns += 1
                if expected.black_to_move == reading.black_to_move:
                    turns_right += 1
                else:
                    verdict += f"<p class=bad>{'Black' if expected.black_to_move else 'White'} is to move.</p>"
            if expected is not None:
                checked += 1
                actual = placement_symbols(expected.placement)
                mistakes = [i for i in range(64) if actual[i] != reading.pieces[i]]
                missed = [i for i in mistakes if i not in reading.unsure]
                right += 64 - len(mistakes)
                wrong += len(mistakes)
                hidden += len(missed)
                fill.update({diagrams.square_at(i): WRONG for i in missed})
                verdict = ("<p class=ok>All 64 squares right.</p>" if not mistakes else
                           f"<p class=bad>{len(mistakes)} wrong, {len(missed)} of them not shown to check: "
                           + ", ".join(f"{chess.square_name(diagrams.square_at(i))} is {actual[i]}, read "
                                       f"{reading.pieces[i]}" for i in mistakes) + "</p>") + verdict
            svg = chess.svg.board(chess.Board(f"{reading.board_fen()} {to_move} - - 0 1"), size=260, fill=fill,
                                  coordinates=True)
            problems = "".join(f"<p class=bad>{html.escape(p)}</p>" for p in reading.problems)
            mover = "Black" if reading.black_to_move else "White"
            cards.append(f"""<div class=card><h3>Diagram {number}</h3>
<div class=pair><img src="{board_name}" width=260 alt="Diagram {number} as photographed">{svg}</div>
<p class=fen>{reading.board_fen()}</p><p>{mover} to move. {len(reading.unsure)} squares to check.</p>
{problems}{verdict}</div>""")
        scale = min(1.0, 1400 / overview.shape[1])
        overview = cv2.resize(overview, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        overview_name = f"{result.photo.stem}-page.jpg"
        cv2.imwrite(str(out / overview_name), overview, [cv2.IMWRITE_JPEG_QUALITY, 85])
        sections.append(f"""<section><h2>{html.escape(result.photo.name)}</h2>
<p>{len(result.readings)} diagrams found, read in {result.seconds:.1f} s.</p>
<img class=page src="{overview_name}" alt="The page with its diagrams numbered">
<div class=grid>{''.join(cards)}</div></section>""")
    (out / "readings.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    diagrams_found = sum(len(r.readings) for r in results)
    summary = (f"{_count(len(results), 'photo')}, {_count(diagrams_found, 'diagram')}, {squares} squares; "
               f"{shown} shown to check ({100 * shown / max(squares, 1):.1f} %).")
    if checked:
        summary += (f" Against truth.txt ({checked} diagrams): {100 * right / max(right + wrong, 1):.2f} % of squares "
                    f"right, {wrong} wrong, {hidden} wrong but not shown to check.")
    if turns:
        summary += f" Side to move right in {turns_right} of {turns}."
    (out / "index.html").write_text(f"""<!DOCTYPE html>
<html lang=en><head><meta charset=utf-8><title>Book pages read</title><style>
body{{margin:0;background:#0f0f0f;color:#efefef;font:15px/1.5 system-ui,'Segoe UI',sans-serif}}
main{{max-width:1400px;margin:0 auto;padding:40px 24px}} h1{{font-size:32px;margin:0 0 8px}}
h2{{font-size:22px;margin:40px 0 8px}} h3{{font-size:17px;margin:0}} p{{margin:0;color:#a8a8a8}}
.page{{max-width:100%;border-radius:8px;margin:12px 0}} .grid{{display:grid;gap:16px;
grid-template-columns:repeat(auto-fill,minmax(560px,1fr))}} .card{{background:#191919;border:1px solid #2c2c2c;
border-radius:12px;padding:16px;display:flex;flex-direction:column;gap:8px}} .pair{{display:flex;gap:12px}}
.pair img{{border-radius:4px;background:#fff}} .fen{{font-family:Consolas,monospace;color:#efefef}}
.ok{{color:#53c556}} .bad{{color:#ff8d8d}}
</style></head><body><main><h1>Book pages read</h1><p>{summary}</p>{''.join(sections)}</main></body></html>
""", encoding="utf-8")
    return summary


def _count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("photos", type=Path)
    parser.add_argument("--model", type=Path, default=Path("models/diagrams.npz"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not args.model.is_file():
        print(f"No model at {args.model}. Train one first: python tools/train_diagrams.py")
        return 1
    if not args.photos.is_dir() or not photos(args.photos):
        print(f"No JPEG or PNG photos in {args.photos}.")
        return 1
    out = args.out or args.photos / "report"
    results = read_all(args.photos, diagrams.SquareModel.load(args.model))
    print(write_report(results, read_truth(args.photos), out))
    print(f"Report: {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
