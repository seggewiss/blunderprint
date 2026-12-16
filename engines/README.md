Stockfish goes here, but isn't committed. Download the pinned, checksum-verified release with:

    python tools/fetch_stockfish.py

Any other UCI engine works too: choose it in Settings, or put it on your PATH as `stockfish`.

The Drill's human moves come from Leela Chess Zero (`lc0/`) and the Maia networks (`maia/`), also pinned and
checksum-verified:

    python tools/fetch_maia.py

lc0 publishes Windows builds only; on macOS and Linux install it with your package manager and the app finds it
on your PATH. Without lc0 and Maia, a drill card's solution is Stockfish's first choice.
