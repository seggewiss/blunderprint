# Third-party notices

Blunderprint itself is MIT licensed (see [LICENSE](LICENSE)). The Windows release bundles the components
below. Each keeps its own license; the license texts ship inside the release folder where noted.

| Component | License | Where in the release | Source |
|---|---|---|---|
| [Stockfish](https://stockfishchess.org) 19 | GPL-3.0-or-later | `engines/stockfish.exe`, license in `engines/Stockfish-LICENSE.txt` | https://github.com/official-stockfish/Stockfish |
| [CPython](https://www.python.org) 3.12 | PSF License 2.0 | `runtime/`, license in `runtime/LICENSE.txt` | https://github.com/python/cpython |
| [Qt for Python (PySide6)](https://www.qt.io/qt-for-python) and Qt 6 | LGPL-3.0 | `runtime/Lib/site-packages/PySide6`, `shiboken6` | https://code.qt.io/cgit/pyside/pyside-setup.git |
| [python-chess](https://github.com/niklasf/python-chess) | GPL-3.0-or-later | `runtime/Lib/site-packages/chess` | https://github.com/niklasf/python-chess |
| [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python) and its dependencies | MIT, Apache-2.0, BSD | `runtime/Lib/site-packages` | https://github.com/anthropics/anthropic-sdk-python |
| [Bleak](https://github.com/hbldh/bleak) and the `winrt` packages | MIT | `runtime/Lib/site-packages` | https://github.com/hbldh/bleak |

## How these fit together

- **Stockfish** runs as a separate program that Blunderprint talks to over the UCI protocol. It is not linked
  into Blunderprint.
- **Qt / PySide6** are used as unmodified shared libraries under the LGPL. You may replace them with your own
  build: the files in `runtime/Lib/site-packages/PySide6` and `shiboken6` are ordinary Python packages and DLLs.
- **python-chess** is GPL-3.0-or-later and Blunderprint imports it. The binary Windows release, which bundles
  python-chess, is therefore distributed under the terms of the GPL-3.0-or-later as a whole; the complete
  corresponding source is this repository plus the sources linked above. Blunderprint's own source code remains
  available under the MIT license, which is GPL-compatible.

## Online services

Blunderprint uses public APIs of [Lichess](https://lichess.org) (puzzles, games, tablebase) and
[chess.com](https://www.chess.com) (published game archives). It is not affiliated with or endorsed by either.
DGT and Pegasus are trademarks of Digital Game Technology; Blunderprint isn't affiliated with or endorsed by DGT.
