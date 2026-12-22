"""Build the phone app (android/) on this PC, and optionally put it on a phone connected over USB.

    python tools/build_android.py                 a debug build, with the app's unit tests and Android lint
    python tools/build_android.py --install       ...then adb install -r on the connected phone
    python tools/build_android.py --release       a release build, signed when the blunderprint* Gradle properties
                                                  are set (android/README.md)

The build runs in a copy of android/, src/ and tools/ in a work folder outside the repo (default ~/Android/blunderprint):
Windows' Controlled Folder Access stops Gradle (java.exe) writing inside Documents. Chaquopy copies the core from
the copy's src/ into the app, so the layout of the two folders stays the repo's.

Tools: JAVA_HOME, ANDROID_HOME and Gradle are taken from the environment and PATH; where they aren't set, from the
layout under ~/Android that Phase 0 used (android-studio/jbr, Sdk, gradle-*/). Gradle needs the network the first
time, for the Android libraries.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = Path.home() / "Android"
SKIP = {".gradle", "build", ".kotlin", "__pycache__", "local.properties"}
EXE = ".bat" if os.name == "nt" else ""


def mirror(src: Path, dst: Path) -> int:
    """Make dst a copy of src (without build output): copy what changed, delete what src no longer has."""
    changed = 0
    wanted: set[Path] = set()
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        if any(part in SKIP for part in rel.parts) or path.is_dir():
            continue
        wanted.add(rel)
        out = dst / rel
        if not out.exists() or out.read_bytes() != path.read_bytes():
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, out)
            changed += 1
    if dst.exists():
        for path in sorted(dst.rglob("*"), reverse=True):
            rel = path.relative_to(dst)
            if any(part in SKIP for part in rel.parts):
                continue
            if path.is_file() and rel not in wanted:
                path.unlink()
                changed += 1
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
    return changed


def copy_model(work: Path) -> None:
    """Copy the trained diagram model (models/, never committed) into the work copy's app assets, for the scan."""
    models = ROOT / "models"
    source = next((p for p in (models / "diagrams-stappen.npz", models / "diagrams.npz") if p.is_file()), None)
    if source is None:
        print("Warning: no models/diagrams-stappen.npz or models/diagrams.npz: the app's scan won't find diagrams.")
        return
    out = work / "android" / "app" / "src" / "main" / "assets" / "diagrams.npz"
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, out)
    print(f"Model: {source.name}")


def java_home() -> Path:
    for candidate in (os.environ.get("JAVA_HOME"), TOOLS / "android-studio" / "jbr"):
        if candidate and (Path(candidate) / "bin").exists():
            return Path(candidate)
    sys.exit("No Java runtime: set JAVA_HOME (Android Studio's jbr folder works).")


def android_home() -> Path:
    for candidate in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), TOOLS / "Sdk"):
        if candidate and (Path(candidate) / "platforms").exists():
            return Path(candidate)
    sys.exit("No Android SDK: set ANDROID_HOME.")


def gradle() -> str:
    found = shutil.which("gradle")
    if found:
        return found
    for folder in sorted(TOOLS.glob("gradle-*"), reverse=True):
        exe = folder / "bin" / f"gradle{EXE}"
        if exe.exists():
            return str(exe)
    sys.exit("No Gradle: put it on PATH, or unpack it to ~/Android/gradle-<version>.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the phone app (android/) and optionally install it over USB.")
    ap.add_argument("--into", type=Path, default=TOOLS / "blunderprint", help="the work folder (default %(default)s)")
    ap.add_argument("--release", action="store_true", help="a release build instead of a debug one")
    ap.add_argument("--install", action="store_true", help="install the build on the phone connected over USB")
    ap.add_argument("--no-checks", action="store_true", help="skip the unit tests and lint")
    args = ap.parse_args()

    work: Path = args.into.expanduser().resolve()
    if work == ROOT or ROOT in work.parents:
        sys.exit("The work folder must be outside the repo.")
    # tools/ too: the app's build runs tools/fetch_stockfish.py.
    changed = sum(mirror(ROOT / part, work / part) for part in ("android", "src", "tools"))
    print(f"Work copy: {work} ({changed} file(s) changed)")
    # After the mirror, which would delete the model it doesn't know.
    copy_model(work)

    sdk = android_home()
    # A .properties file escapes ':' (C\:/Users/...), and its one line ends in \n alone, as lint wants.
    sdk_dir = sdk.as_posix().replace(":", "\\:")
    (work / "android" / "local.properties").write_bytes(f"sdk.dir={sdk_dir}\n".encode())
    env = {**os.environ, "JAVA_HOME": str(java_home()), "ANDROID_HOME": str(sdk)}
    variant = "Release" if args.release else "Debug"
    tasks = [f"assemble{variant}"] + ([] if args.no_checks else [f"test{variant}UnitTest", f"lint{variant}"])
    command = [gradle(), *tasks, "--console=plain", f"-PbuildPython={Path(sys.executable).as_posix()}"]
    print("Running:", " ".join(command))
    code = subprocess.call(command, cwd=work / "android", env=env)
    if code:
        print(f"Gradle failed (exit code {code}).")
        return code

    kind = variant.lower()
    apks = sorted((work / "android" / "app" / "build" / "outputs" / "apk" / kind).glob("*.apk"))
    if not apks:
        print("Gradle finished, but there's no APK.")
        return 1
    print(f"Built {apks[0]}")
    if args.install:
        adb = sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
        return subprocess.call([str(adb), "install", "-r", str(apks[0])])
    return 0


if __name__ == "__main__":
    sys.exit(main())
