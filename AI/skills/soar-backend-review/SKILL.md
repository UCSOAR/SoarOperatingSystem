---
name: soar-backend-review
description: Review SOAR firmware changes against SoarOS paradigms and forbidden practices (Command leaks, ISR misuse, edits to CubeMX-generated code, HAL_Delay in tasks, printf, malloc, and so on). Use when the user asks to review, check or audit their changes, branch, diff or PR in a SOAR board repo or in SoarOS.
---

# SOAR backend review

Review a change for violations of the SOAR firmware rules, and report each one with
its location, the rule broken and the fix. The rules are in the repo's `AGENTS.md`.
The details are in:

- `references/forbidden.md`: banned practices, with why and the fix.
- `references/paradigms.md`: the patterns code is expected to follow.

Read both before reviewing.

## 1. Decide what to review

- **Default (no target given):** the current branch's changes since it split from
  `master`:

  ```sh
  git merge-base HEAD master          # if master is missing, try origin/master, then main
  git diff <merge-base>...HEAD
  git diff HEAD                        # also include uncommitted changes, and say you did
  ```

- If the user names a commit range, branch, file or PR, review that instead.
- Ignore build output and generated files (`Debug/`, `Release/`, the generated
  `AGENTS.md` / `CLAUDE.md` / `GEMINI.md`, `.claude/skills/`, `.agents/skills/`).
- If the diff is empty, say so and stop.

## 2. Review

For every changed hunk:

1. Read enough of the surrounding file to understand it: the whole function at
   least, and for task code the task's `Run()` / `HandleCommand()`. Many rules
   (for example `cm.Reset()` on every path, or "is this an ISR?") can't be judged
   from the changed lines alone.
2. Check it against every rule in `references/forbidden.md`, then against the
   patterns in `references/paradigms.md`.
3. Only report problems in **changed lines**, or problems the change causes
   elsewhere (for example a new `TaskCommand` that the receiver's `HandleCommand`
   doesn't handle). If you notice an older violation in unchanged code, list it
   separately under "Existing issues (not from this change)".
4. Before reporting a finding, confirm it from the code. If you can't tell (for
   example whether a function is ever called from an ISR), report it as a
   question, not a violation.

Don't comment on things the rules don't cover unless they are clear bugs (null
dereference, buffer overrun, wrong buffer size, integer overflow on a sensor
value). Don't suggest refactors.

## 3. Severity

- **Must fix:** breaks a hard rule or will cause a crash, leak, deadlock or lost
  change on flight hardware. Covers everything in `forbidden.md` marked Must fix,
  plus clear bugs.
- **Should fix:** risky but not a hard rule. Covers `forbidden.md` items marked
  Should fix, and deviations from `paradigms.md` that make code harder to
  maintain.
- **Nit:** style and documentation (`AGENTS.md` §8).

## 4. Output

Use this format. Omit empty sections.

```
## SOAR review: <branch> vs master (<N> files, <M> commits)

### Must fix
1. `Components/Sensors/ImuTask.cpp:142`: `cm.Reset()` missing on the `default:` path
   Rule: Every received Command must be Reset() on every path (AGENTS.md §4)
   Why: leaks the command's data. After MAX_NUMBER_OF_COMMAND_ALLOCATIONS leaks the board asserts.
   Fix: call `cm.Reset();` after the SOAR_PRINT in `default:`, or once at the end of HandleCommand.

### Should fix
...

### Nit
...

### Questions
- `Components/Radio/RadioDriver.cpp:88`: is `OnRxComplete()` called from the UART IRQ? If so, the `SOAR_PRINT` on line 91 must go.

### Existing issues (not from this change)
...

**Summary:** <one or two sentences: is this safe to merge, and what's the most important fix?>
```

Then add: "This review is static. Nothing was built or run on hardware."

The users are university students. Keep each "Why" to one line, but make it
explain the actual failure (what crashes, leaks or deadlocks), not just "the rules
say so".

## 5. After reviewing

Don't edit code unless the user asks. If they ask you to apply the fixes, fix only
Must fix and Should fix items unless they say otherwise, and follow `AGENTS.md`
(never edit generated code outside `USER CODE` blocks, submodules or third-party
libraries).
