"""Download the pinned Leela Chess Zero (lc0) release and the Maia networks into engines/, checking SHA-256.

    python tools/fetch_maia.py [--dest engines]

The Drill uses them to find the best move a human would play (see src/blunderprint/human.py). lc0 runs the Maia
networks at one node, as a separate program like Stockfish. Both are GPLv3: lc0's license is saved as
engines/lc0/COPYING, and engines/maia/NOTICE.txt says where the networks come from.

lc0 publishes Windows builds only. On macOS and Linux this script fetches the networks, and lc0 comes from your
package manager (e.g. `brew install lc0`) or https://github.com/LeelaChessZero/lc0; the app finds it on your PATH.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import platform
import sys
import urllib.request
import zipfile
from pathlib import Path

LC0_VERSION = "v0.32.1"
LC0_URL = "https://github.com/LeelaChessZero/lc0/releases/download/{v}/lc0-{v}-windows-cpu-openblas.zip"
LC0_SHA256 = "b2caa8443f0e0cb15cf76c335c53985f2973cd6438e77d3e2366cd21d2effa38"  # the release page's asset digest
# lc0.exe and the DLLs it loads. The archive's default network (a large Leela net) isn't needed.
LC0_FILES = {"lc0.exe", "libopenblas.dll", "mimalloc-override.dll", "mimalloc-redirect.dll", "COPYING",
             "mimalloc-LICENSE"}

MAIA_COMMIT = "1303068186418e38e2e1f93f058e8efd9efccefd"  # CSSLab/maia-chess, maia_weights/ as of January 2021
MAIA_URL = "https://raw.githubusercontent.com/CSSLab/maia-chess/{commit}/maia_weights/maia-{level}.pb.gz"
MAIA_SHA256 = {
    1100: "e1cf1cd0c96b8a4fa6a275f4b9fd54ed1ffebf9fe44641b9fceded310e9619c4",
    1200: "ead4ba953f233ae732999ebc1e2b675378148527ebcfad2f0acbc5e4c224d98e",
    1300: "36195f87bf4761834baa0bf87472b18509a7261a9d7d6f1a8443261369a733f2",
    1400: "d5353ea6766356dad2d28920c6692f37a5f30963767f1a3105d33b4d0af011e8",
    1500: "35ab6f20421d59e1df3b17c5a5016947af4c6761368ef84044a9a9c7619a9a00",
    1600: "d2c9e5948581acf4b9fc0b1e720c5dc0fe64ce80cfc4a239d3f8a42e1176c876",
    1700: "d277eacd792d340a30abb464dc65127254e65cac57abca17facc469889b96478",
    1800: "0031ad7c4256b1fd09fbebd28418d644d68b26cd2a45df4967ccf5c7ec9c4965",
    1900: "e2f565f42d7cd9f122557e6dc4eb84e5bbaedceda1d404dc485d3611c7c97a12",
}
MAIA_NOTICE = f"""Maia chess networks (maia-1100 ... maia-1900), by the Computational Social Science Lab, University of
Toronto: https://maiachess.com and https://github.com/CSSLab/maia-chess (commit {MAIA_COMMIT}).

McIlroy-Young, Sen, Kleinberg, Anderson: "Aligning Superhuman AI with Human Behavior: Chess as a Model
System", KDD 2020.

The networks are licensed under the GNU General Public License v3.0 (the license text is in ../lc0/COPYING).
Blunderprint runs them unmodified in Leela Chess Zero (lc0), a separate program.
"""
ROOT = Path(__file__).resolve().parent.parent


def download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "blunderprint-build"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return resp.read()


def checked(url: str, sha256: str) -> bytes:
    print(f"downloading {url}")
    data = download(url)
    digest = hashlib.sha256(data).hexdigest()
    if digest != sha256:
        raise SystemExit(f"SHA-256 mismatch for {url}: got {digest}, expected {sha256}")
    return data


def fetch_lc0(dest: Path) -> None:
    folder = dest / "lc0"
    version = folder / "VERSION"
    if (folder / "lc0.exe").is_file() and version.is_file() and version.read_text().strip() == LC0_VERSION:
        print(f"{folder / 'lc0.exe'} is already {LC0_VERSION}")
        return
    data = checked(LC0_URL.format(v=LC0_VERSION), LC0_SHA256)
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = {Path(n).name: n for n in z.namelist() if not n.endswith("/")}
        missing = LC0_FILES - names.keys()
        if missing:
            raise SystemExit(f"not in the lc0 archive: {', '.join(sorted(missing))}")
        for name in sorted(LC0_FILES):
            (folder / name).write_bytes(z.read(names[name]))
    version.write_text(f"{LC0_VERSION}\n")
    print(f"wrote {folder}")


def fetch_maia(dest: Path) -> None:
    folder = dest / "maia"
    folder.mkdir(parents=True, exist_ok=True)
    for level, sha in MAIA_SHA256.items():
        target = folder / f"maia-{level}.pb.gz"
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
            continue
        target.write_bytes(checked(MAIA_URL.format(commit=MAIA_COMMIT, level=level), sha))
    (folder / "NOTICE.txt").write_text(MAIA_NOTICE, encoding="utf-8")
    print(f"Maia networks in {folder}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", type=Path, default=ROOT / "engines")
    args = ap.parse_args()
    if sys.platform == "win32" and platform.machine().lower() in {"amd64", "x86_64"}:
        fetch_lc0(args.dest)
    else:
        print("lc0 has no download for this platform: install it with your package manager (e.g. brew install lc0) "
              "or build it from https://github.com/LeelaChessZero/lc0. The app finds it on your PATH.")
    fetch_maia(args.dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
