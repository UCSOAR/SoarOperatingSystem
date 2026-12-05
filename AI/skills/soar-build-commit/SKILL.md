---
name: soar-build-commit
description: Build a SOAR board's firmware with STM32CubeIDE's headless builder and, if it compiles, commit the user's changes. Use when the user asks to build, compile, check that it builds, or commit their changes in a SOAR board repo. Never pushes.
---

# SOAR build and commit

Build the board's CubeIDE project from the command line. If it builds, commit the
user's changes straight away without asking. If it doesn't, commit nothing and
report the errors.

If the user only asked to build or check that it compiles, stop after step 3 and
report. Commit only when they asked for a commit (or for "build and commit",
"verify and commit", and so on).

Run every command from the **board repo root**: the folder containing `.project`,
`.cproject` and the `.ioc`. Use `python` instead of `python3` on Windows.

## 1. Check the repo

```sh
git rev-parse --abbrev-ref HEAD
git status --porcelain=v1
git submodule status
```

- **On `master` or `main`:** stop and ask the user for a branch name (the team uses
  `Name/Topic`, e.g. `Jad/AIRules`), then `git switch -c <branch>`. Never commit to
  `master` / `main`.
- **Nothing changed:** say so and stop.
- **In the middle of a merge, rebase or cherry-pick** (`.git/MERGE_HEAD`,
  `.git/rebase-merge`, ...): stop and tell the user to finish it first.

## 2. Decide what goes in the commit

**If the user has already staged files** (`git diff --cached --name-only` is not
empty), commit exactly what is staged and nothing else. Don't add more.

**Otherwise**, stage the user's changes:

- Tracked files that changed or were deleted: `git add -u`, then unstage the
  exclusions below.
- New untracked files: `git add` them individually, excluding the list below.
  Don't use `git add -A` or `git add .`.

Always exclude:

| Exclude                                                    | Why                                                                                      |
| ---------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| `Debug/`, `Release/`, `*.o`, `*.elf`, `*.bin`, `*.hex`, `*.map`, `*.list` | Build output                                                              |
| `.settings/`                                               | CubeIDE rewrites these on its own. Include only if the user says they changed a setting  |
| Submodule pointer changes (`m` / `M` on a submodule path)  | Bumping `SoarOS` or another submodule must be deliberate. Include only if the user asks  |
| Files that look like secrets or personal files (`.env`, logs, `*.CoolTermSettings`, PDFs, images) | Not source                                       |

Changes to `.ioc`, `.cproject` or linker scripts are included, since the user made
them, but list them separately in the report so they get a second look.

## 3. Build

### 3a. AI files (only if `SoarOS/AI/sync.py` exists)

```sh
python3 SoarOS/AI/sync.py --check
```

If it reports files out of date, run `python3 SoarOS/AI/sync.py` and stage the files
it updated (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.claude/skills/`,
`.agents/skills/`). If it refuses because of a hand-written file, don't pass
`--force`: report it and carry on without it.

### 3b. Build

When committing, build **only what is staged**:

```sh
python3 <this skill's folder>/scripts/build.py --staged
```

The build otherwise compiles whatever is in the folder, including files that won't
be committed. It could pass only because of an uncommitted file, or fail only
because of one (for example an untracked folder CubeMX generated). `--staged` copies
the staged files plus the submodules into a temporary folder and builds that, so the
result matches the commit exactly. The user's working tree isn't touched.

When the user only asked to build (no commit), build the working tree as it is:

```sh
python3 <this skill's folder>/scripts/build.py
```

The script lives in this skill's folder (`.claude/skills/soar-build-commit/` or
`.agents/skills/soar-build-commit/`). It finds STM32CubeIDE, does a clean build
of `Debug` in a throwaway workspace, and prints the result, every error and warning
with `file:line`, and the full log path. It takes 1–3 minutes, so use a timeout of at
least 10 minutes. Exit codes: `0` passed, `1` failed, `2` couldn't run (CubeIDE not
found, not a CubeIDE project).

- **Exit 2, CubeIDE not found:** ask the user where it's installed and rerun with
  `--cubeide PATH`. Suggest they set the `SOAR_CUBEIDE` environment variable so
  it's found next time.
- **Linux, CubeIDE fails to start with a display or GTK error** (common over SSH or
  in CI): rerun the same command under `xvfb-run -a python3 ...`.
- **Windows, "No such file" errors for files that exist under deep paths:** the
  path is probably over 260 characters. Ask the user to enable long paths
  (`git config --global core.longpaths true` and Windows' LongPathsEnabled setting)
  or to clone the repo nearer the drive root (e.g. `C:\soar\FCB`).
- **CubeIDE version matters.** SOAR projects use the GCC bundled with whichever
  CubeIDE is installed (1.19 bundles GCC 13.3, older versions bundle older GCC), so
  the same code can build on one version and fail on another. The script prints the
  version it used. Always include it in the report. The team uses the latest
  CubeIDE release. If errors appear in files this change didn't touch, or the user
  says teammates don't see them, suggest updating CubeIDE as a possible fix.
- **The build passes if there are 0 errors.** Warnings don't block the commit, but
  list warnings in files the commit changes.
- If the user asks for a Release build too, run with `--config Release` as well. Both
  must pass.

## 4. If the build failed

Don't commit. Report:

- Every error, as `file:line: message`, grouped by file. Point out which errors are
  in files this change touches and which are elsewhere. An error in an untouched
  file can mean a broken branch or a missing submodule update, not the user's fault.
- For each error, one line on the likely cause, from reading the code at that line.
- The full log path.

Don't fix the code unless the user asks. They're students, so explain the error
rather than silently fixing it. Leave what you staged in place so the next run
picks it up. Mention that `git restore --staged .` unstages it all.

## 5. If the build passed: commit

1. Look at the repo's style: `git log --oneline -10`.
2. Write the message from the staged diff (`git diff --cached`):
   - Subject: imperative, at most 72 characters, says what changed and in which part
     (e.g. `Add MS5607 barometer task and publish pressure via DataBroker`).
   - Body (only if the change isn't trivial): a few short lines or bullets on what
     changed and why.
   - Follow any commit-message or attribution rules from the user's own
     instructions.
3. Commit:

   ```sh
   git commit -F <message file>
   ```

   Never pass `--no-verify`. If the repo uses pre-commit hooks (see below), they run
   now:
   - **A hook reformatted files and the commit failed:** `git add` exactly the files
     the hook changed and commit again once. Formatting doesn't change the build, so
     don't rebuild.
   - **A hook failed for any other reason, or the retry fails:** report the hook's
     output and leave everything staged.
4. Never push. Tell the user the branch is ready to push when they want.

### Pre-commit hooks

SOAR repos have a `.pre-commit-config.yaml`. It does nothing unless someone runs
`pre-commit install` once in that clone. After that, every `git commit` runs:
clang-format (Google style, 120 columns) on `.cpp` / `.hpp`, prettier on
Markdown / JSON / YAML, ruff on Python, and trailing-whitespace / end-of-file fixes.
When a hook changes a file, the commit is cancelled so the change can be reviewed.
That's what the retry in step 3 handles.

## 6. Report

Keep it short:

```
Build: FCB/Debug passed with CubeIDE 1.19.0 (0 errors, 32 warnings; 2 in changed files)
  Components/Sensors/BaroTask.cpp:88: warning: unused variable 'raw'

Committed a1b2c3d on Jad/Baro: "Add MS5607 barometer task and publish pressure via DataBroker"
  6 files: Components/Sensors/BaroTask.cpp, ... (+ list)
  Needs a second look: STM32H743VITX.ioc changed
  Left out: .settings/language.settings.xml, SoarOS submodule bump
  Not staged, so not built or committed: notes.txt

Not pushed. Build verified only. Nothing was run on hardware.
```
