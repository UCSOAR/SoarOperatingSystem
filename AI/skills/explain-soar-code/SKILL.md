---
name: explain-soar-code
description: Explain how SOAR firmware works using the board's own code, either as a guided tour (boot, tasks, Commands, DataBroker, ISRs) or by tracing one specific path such as "how does IMU data reach the logger?". Use when the user asks how something in a SOAR board repo or SoarOS works, where something happens, what calls what, or wants an overview of the firmware.
---

# Explain SOAR code

The users are university students who know C/C++ but are often new to RTOS
firmware and to SOAR. Explain using this repository's real code with `file:line`
references, never generic or invented examples. Explain *why* each piece exists,
not just what it does.

This skill explains. Don't edit code unless the user asks for that separately.

## Pick a mode

- **Trace:** the user asks something specific ("where is the barometer read?",
  "how does a radio command reach the flight task?", "what happens when the queue
  is full?"). Answer only that question.
- **Tour:** the question is general ("explain this codebase", "I'm new, how does
  this work?", "how do tasks talk to each other?"). Give the guided tour.

If you can't tell, do a trace if the question names any task, sensor, peripheral,
command or file. Otherwise give the tour.

## Before explaining

1. Read `BOARD.md` if it exists, for the board's purpose, peripherals and tasks.
2. Find the entry points: `run_main()` (usually `Components/main_avionics.cpp`),
   `Components/SystemDefines.hpp` and `Components/Core/RunInterface.cpp`.
3. Read the code you're about to explain. Every claim must come from code you read.
   If something depends on hardware or configuration you can't see (the `.ioc`,
   a datasheet), say so.

## Trace mode

1. Find where the path starts: an ISR or HAL callback, a timer, a task's `Run()`
   loop, or a received radio or debug command.
2. Follow it hop by hop until the data or action reaches its destination. At each
   hop, say:
   - where: `file:line` and the function
   - which context it runs in: ISR, which task (and its priority from
     `SystemDefines.hpp`), or before the kernel starts
   - how it gets to the next hop: direct call, `SendCommand` to which queue,
     `DataBroker::Publish`, `SendFromISR`, shared buffer and mutex
   - who owns the data at this point (and where `cm.Reset()` frees it)
3. Finish with a short diagram of the path:

   ```
   USART2 IRQ ─SendFromISR→ RadioTask (prio 3) ─SendCommand(FLIGHT_CMD)→ FlightTask (prio 4)
   RunInterface.cpp:41      RadioTask.cpp:118                              FlightTask.cpp:203
   ```

4. Mention anything surprising or risky you saw along the way (a missing
   `Reset()`, a `SOAR_PRINT` in an ISR) in one line each. Don't turn it into a
   review.

Keep it as short as the question. One path, not the whole system.

## Tour mode

Walk through these in order, each with this board's real code and `file:line`
references. Keep each step to a short paragraph plus a snippet or diagram. After
each of the first few steps, check whether the user wants more detail or to move
on.

1. **What the board does:** from `BOARD.md` and the task list.
2. **Boot:** `main.c` → `run_interface()` → `run_main()` → each
   `InitTask()` → `osKernelStart()`. Why application code stays out of `main.c`
   (CubeMX regenerates it).
3. **Tasks:** what a FreeRTOS task is, and the SoarOS task pattern using one real
   task: singleton, `InitTask()`, `Run()` blocking on its queue, `HandleCommand()`.
   Show the board's tasks and priorities from `SystemDefines.hpp`, and what
   priority means for which task runs.
4. **Commands:** how tasks communicate. `Command`, `GetCommand()` /
   `GetTaskCommand()`, attaching data, and why every received command must be
   `Reset()` (the allocation counter). Use a real send and receive pair.
5. **DataBroker:** publish and subscribe for shared sensor data, using a real
   publisher and subscriber if the board has them.
6. **Interrupts:** how hardware data enters the system, using a real ISR or HAL
   callback and the `SendFromISR` handoff. Why ISRs must not block, print or
   allocate.
7. **Where to go next:** suggest two or three files to read, and point to the
   rules in `AGENTS.md`.

End with a one-screen diagram of the board's tasks and how data flows between
them.

## Style

- Define RTOS terms the first time you use them (task, queue, ISR, priority,
  blocking, tick), in one sentence.
- Prefer short real snippets over paraphrase, and always give `file:line`.
- Don't claim anything you didn't see in the code. Say "I couldn't find..." when
  that's the case.
