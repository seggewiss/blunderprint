"""Download the pinned Stockfish release into engines/ and check its SHA-256.

    python tools/fetch_stockfish.py [--dest engines] [--platform windows-x86-64]

The app finds it there when run from a source checkout, and tools/make_portable.py bundles it. The phone app's build
fetches the android-arm64-universal one (android/app/build.gradle.kts) and ships it as libstockfish.so.
Stockfish is GPLv3 (https://stockfishchess.org); its license is saved next to the binary.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "sf_19"
URL = "https://github.com/official-stockfish/Stockfish/releases/download/{version}/stockfish-{platform}.{ext}"
# From the release page's asset digests. Update VERSION and these together.
SHA256 = {
    "windows-x86-64-universal": "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7",
    "windows-arm64-universal": "8372ad3f0d7276deb2c70f801f541ec7db463219fc6d9c7592864e542aa4f401",
    "linux-x86-64-universal": "9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f",
    "linux-arm64-universal": "fe26cfd1d9db4c8af3d21e24d9ff34cacb31c1f940085a7583da11796f2bac01",
    "macos-universal": "a1f0e3bcc5a6927a11fe6fc8e54a779754645f3c2bae2cf13420fd1957adaa77",
    "android-arm64-universal": "ebb24051aa4a222b4daaf049b882ecf1163d370c128fe02316602643f4d5e426",
}
ROOT = Path(__file__).resolve().parent.parent


def this_platform() -> str:
    machine = platform.machine().lower()
    arm = machine in {"arm64", "aarch64"}
    if sys.platform == "win32":
        return "windows-arm64-universal" if arm else "windows-x86-64-universal"
    if sys.platform == "darwin":
        return "macos-universal"
    return "linux-arm64-universal" if arm else "linux-x86-64-universal"


def download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "blunderprint-build"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return resp.read()


def extract(data: bytes, ext: str, into: Path) -> None:
    if ext == "zip":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(into)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            t.extractall(into, filter="data")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", type=Path, default=ROOT / "engines")
    ap.add_argument("--platform", choices=sorted(SHA256), default=this_platform())
    args = ap.parse_args()

    ext = "zip" if args.platform.startswith("windows") else "tar.gz"
    exe_name = "stockfish.exe" if args.platform.startswith("windows") else "stockfish"
    target = args.dest / exe_name
    if target.is_file() and (args.dest / "VERSION").is_file() \
            and (args.dest / "VERSION").read_text().strip() == f"{VERSION} {args.platform}":
        print(f"{target} is already {VERSION}")
        return 0

    url = URL.format(version=VERSION, platform=args.platform, ext=ext)
    print(f"downloading {url}")
    data = download(url)
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256[args.platform]:
        print(f"SHA-256 mismatch: got {digest}, expected {SHA256[args.platform]}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        extract(data, ext, Path(tmp))
        files = [p for p in Path(tmp).rglob("*") if p.is_file()]
        binaries = [p for p in files if p.name.startswith("stockfish") and p.suffix in {"", ".exe"}]
        if not binaries:
            print("no Stockfish binary in the archive", file=sys.stderr)
            return 1
        binary = max(binaries, key=lambda p: p.stat().st_size)
        args.dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(binary, target)
        target.chmod(0o755)
        license_file = next((p for p in files if p.name.lower() in {"copying.txt", "copying", "license"}), None)
        if license_file:
            shutil.copyfile(license_file, args.dest / "Stockfish-LICENSE.txt")
    (args.dest / "VERSION").write_text(f"{VERSION} {args.platform}\n")
    print(f"wrote {target} ({target.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
