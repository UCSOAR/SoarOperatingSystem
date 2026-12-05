#!/usr/bin/env python3
"""Build a SOAR board's CubeIDE project headlessly and report the result.

Usage (from the board repo root; use `python` instead of `python3` on Windows):

    python3 <skill>/scripts/build.py                  # clean build of Debug
    python3 <skill>/scripts/build.py --config Release
    python3 <skill>/scripts/build.py --incremental    # faster, reuses existing objects
    python3 <skill>/scripts/build.py --cubeide PATH   # if CubeIDE isn't found
    python3 <skill>/scripts/build.py --staged         # build exactly what is staged

--staged copies the staged version of every tracked file (git checkout-index) plus the
current contents of each submodule into a temporary folder and builds that, so the
result matches what `git commit` will record. Unstaged edits and untracked files are
left out, and the user's working tree is never touched.

Runs STM32CubeIDE's headless builder in a throwaway workspace, so it works while the
IDE is open and regenerates makefiles from .cproject (new files and include paths are
picked up). Build output goes to the project's usual Debug/ or Release/ folder.

Prints a summary, every compiler/linker error and warning (file:line: message), and
the full log path. Exit code: 0 = build passed, 1 = build failed, 2 = could not run.
Standard library only, Python 3.8+.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ENV_VAR = "SOAR_CUBEIDE"  # Optional override: full path to the CubeIDE executable
HEADLESS_APP = "org.eclipse.cdt.managedbuilder.core.headlessbuild"
SUMMARY_RE = re.compile(r"Build (Finished|Failed)\. (\d+) errors?, (\d+) warnings?")
DIAG_RE = re.compile(r"^(?P<loc>(?:[A-Za-z]:)?[^\s:][^:]*:\d+(?::\d+)?): (?P<kind>fatal error|error|warning): (?P<msg>.*)$")
LINKER_ERR_RE = re.compile(r"(undefined reference to|multiple definition of|region `.*' overflowed|ld returned)")
MAX_LISTED = 40  # Diagnostics printed per kind; the full log has the rest

# Where CubeIDE is usually installed. Windows needs the console build (stm32cubeidec.exe)
# or output and the exit code are lost.
CANDIDATE_GLOBS = {
    "darwin": ["/Applications/STM32CubeIDE*.app/Contents/MacOS/STM32CubeIDE"],
    "win32": [
        r"C:\ST\STM32CubeIDE*\STM32CubeIDE\stm32cubeidec.exe",
        r"C:\Program Files\STMicroelectronics\STM32CubeIDE*\STM32CubeIDE\stm32cubeidec.exe",
    ],
    "linux": ["/opt/st/stm32cubeide*/stm32cubeide", os.path.expanduser("~/st/stm32cubeide*/stm32cubeide")],
}


def version_key(path: str) -> list[int]:
    """Sort key so STM32CubeIDE_1.19.0 counts as newer than STM32CubeIDE_1.9.0."""
    return [int(n) for n in re.findall(r"\d+", path)]


def console_variant(path: Path) -> Path:
    """On Windows, use stm32cubeidec.exe (console build) when given the GUI stm32cubeide.exe.

    The GUI executable detaches from the console, so build output and the exit code are lost.
    """
    console = path.with_name("stm32cubeidec.exe")
    if sys.platform.startswith("win") and path.name.lower() == "stm32cubeide.exe" and console.is_file():
        return console
    return path


def find_cubeide(explicit: str | None) -> Path | None:
    for candidate in (explicit, os.environ.get(ENV_VAR)):
        if candidate:
            return console_variant(Path(candidate)) if Path(candidate).is_file() else None
    for name in ("stm32cubeidec", "stm32cubeide", "STM32CubeIDE"):
        found = shutil.which(name)
        if found:
            return console_variant(Path(found))
    platform = "win32" if sys.platform.startswith("win") else "darwin" if sys.platform == "darwin" else "linux"
    matches = sorted((m for pattern in CANDIDATE_GLOBS[platform] for m in glob.glob(pattern)), key=version_key)
    return Path(matches[-1]) if matches else None  # Newest version sorts last


def project_name(repo: Path) -> str | None:
    project_file = repo / ".project"
    if not project_file.is_file():
        return None
    match = re.search(r"<name>([^<]+)</name>", project_file.read_text(encoding="utf-8", errors="replace"))
    return match.group(1).strip() if match else None


def export_staged(repo: Path, dest: Path) -> None:
    """Write the index (staged state) of `repo` to `dest`, plus each submodule's working copy."""
    dest.mkdir(parents=True)
    subprocess.run(["git", "checkout-index", "-a", "-f", f"--prefix={dest.as_posix()}/"], cwd=repo, check=True)
    staged = subprocess.run(["git", "ls-files", "-s"], cwd=repo, check=True, capture_output=True, text=True)
    for line in staged.stdout.splitlines():
        mode, _sha, _stage, path = line.split(maxsplit=3)
        if mode == "160000":  # Submodule: not exported by checkout-index, so copy its files
            src = repo / path
            if src.is_dir():
                shutil.rmtree(dest / path, ignore_errors=True)
                shutil.copytree(
                    src, dest / path, symlinks=True, ignore=shutil.ignore_patterns(".git", "Debug", "Release")
                )


def cubeide_version(exe: Path) -> str:
    """CubeIDE version from its .ini file (-Declipse.buildId=Version X.Y.Z), or 'unknown'.

    The .ini sits next to the executable on Windows and Linux, and in Contents/Eclipse/ on macOS.
    """
    for folder in (exe.parent, exe.parent.parent / "Eclipse"):
        for ini in folder.glob("*.ini"):
            match = re.search(r"eclipse\.buildId=Version\s*([\d.]+)", ini.read_text(errors="replace"))
            if match:
                return match.group(1)
    match = re.search(r"stm32cubeide[_-]?(\d+\.\d+(?:\.\d+)?)", str(exe), re.IGNORECASE)
    return match.group(1) if match else "unknown"


def fresh_elf(build_dir: Path, since: float) -> bool:
    """True if the build wrote an .elf after `since`: proof it compiled and linked."""
    return any(elf.stat().st_mtime >= since for elf in build_dir.glob("*.elf"))


def main() -> int:
    # GCC prints curly quotes; don't crash on consoles that can't show them (Windows cp1252)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=".", help="Board repo root containing .project / .cproject")
    parser.add_argument("--config", default="Debug", help="Build configuration (default: Debug)")
    parser.add_argument("--incremental", action="store_true", help="Build without cleaning first")
    parser.add_argument("--cubeide", help=f"Path to the CubeIDE executable (or set {ENV_VAR})")
    parser.add_argument("--staged", action="store_true", help="Build only what is staged, in a temporary copy")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    name = project_name(repo)
    if not name or not (repo / ".cproject").is_file():
        print(f"error: {repo} has no CubeIDE project (.project and .cproject). Run from the board repo root.")
        return 2

    cubeide = find_cubeide(args.cubeide)
    if not cubeide:
        print("error: STM32CubeIDE not found. Pass --cubeide PATH or set SOAR_CUBEIDE. Usual locations:")
        print("  macOS:   /Applications/STM32CubeIDE.app/Contents/MacOS/STM32CubeIDE")
        print(r"  Windows: C:\ST\STM32CubeIDE_<ver>\STM32CubeIDE\stm32cubeidec.exe")
        print("  Linux:   /opt/st/stm32cubeide_<ver>/stm32cubeide")
        return 2

    log_dir = Path(tempfile.mkdtemp(prefix="soar-build-"))
    workspace = log_dir / "workspace"
    log_path = log_dir / "build.log"
    source = repo
    if args.staged:
        source = log_dir / "staged" / repo.name
        try:
            export_staged(repo, source)
        except (subprocess.CalledProcessError, OSError) as exc:
            print(f"error: could not export the staged files: {exc}")
            return 2
    build_flag = "-build" if args.incremental and not args.staged else "-cleanBuild"
    cmd = [
        str(cubeide), "--launcher.suppressErrors", "-nosplash",
        "-application", HEADLESS_APP,
        "-data", str(workspace),
        "-import", str(source),
        build_flag, f"{name}/{args.config}",
    ]  # fmt: skip

    what = "staged files" if args.staged else "working tree"
    print(f"Building {name}/{args.config} ({what}, {build_flag.lstrip('-')})")
    print(f"CubeIDE {cubeide_version(cubeide)}: {cubeide}")
    started = time.time() - 2  # Slack for filesystem timestamp resolution
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=source)
    elf_built = fresh_elf(source / args.config, started)
    shutil.rmtree(workspace, ignore_errors=True)
    if args.staged:
        shutil.rmtree(log_dir / "staged", ignore_errors=True)

    text = log_path.read_text(encoding="utf-8", errors="replace")
    summaries = SUMMARY_RE.findall(text)
    errors: list[str] = []
    warnings: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        match = DIAG_RE.match(line)
        if match:
            loc = re.sub(r"^\.\.[/\\]", "", match["loc"])  # make runs in Debug/, so paths start with ../
            entry = f"{loc}: {match['kind']}: {match['msg']}"
            target = warnings if match["kind"] == "warning" else errors
            if entry not in target:
                target.append(entry)
        elif LINKER_ERR_RE.search(line) and line not in errors:
            errors.append(line)

    # The summary line and exit code have changed between CubeIDE versions, so a fresh
    # .elf (compiled and linked in this run) is used as the fallback signal.
    if summaries:
        status, n_err, n_warn = summaries[-1]
        passed = status == "Finished" and n_err == "0" and not errors
        print(f"Result: Build {status}. {n_err} errors, {n_warn} warnings.")
    else:
        passed = result.returncode == 0 and elf_built and not errors
        print(f"Result: no build summary line (exit code {result.returncode}, .elf built: {elf_built}).")
        if not passed and not errors:
            print("CubeIDE may have failed to start or to import the project. Check the log.")
    if passed and args.incremental is False and not elf_built:
        passed = False
        print("No .elf was produced by this clean build, so it can't have linked. Check the log.")

    for label, items in (("Errors", errors), ("Warnings", warnings)):
        if items:
            print(f"\n{label} ({len(items)}):")
            for item in items[:MAX_LISTED]:
                print(f"  {item}")
            if len(items) > MAX_LISTED:
                print(f"  ... {len(items) - MAX_LISTED} more in the log")

    print(f"\nFull log: {log_path}")
    print("PASSED" if passed else "FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
