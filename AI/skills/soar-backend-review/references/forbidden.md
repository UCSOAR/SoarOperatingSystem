# Forbidden practices

Each entry: what to look for, severity, why it's banned, and the fix. Section
numbers refer to the repo's `AGENTS.md`.

## Generated code, project files and shared code (§1)

### Edits to CubeMX-generated code outside `USER CODE` blocks (Must fix)

- **Look for:** changed lines in `Core/`, `Drivers/`, `Middlewares/` or `FATFS/`
  that are not between `/* USER CODE BEGIN ... */` and `/* USER CODE END ... */`.
- **Why:** CubeMX regenerates these files and silently deletes anything outside the
  blocks.
- **Fix:** move the code into a `USER CODE` block, or into `Components/` and call it
  from a block.

### Edits to `.ioc`, `*.ld`, `.cproject`, `.project`, `.mxproject`, `*.launch` (Must fix)

- **Why:** pin, clock, peripheral and build configuration is owned by a human
  working in CubeMX / CubeIDE. Hand edits are easy to get wrong and get
  overwritten.
- **Fix:** revert the change and describe what needs to change in CubeMX. If a
  human made the change intentionally in CubeMX, say that it needs a hardware
  lead's review rather than flagging it as a violation.

### Edits inside a submodule from a board repo (Must fix)

- **Look for:** changes under `SoarOS/`, `PeripheralDriversSubmodule/`,
  `SoarDrivers/`, `SoarPeripherals/`, `SoarCommunications/`, `SoarProtocols/` or
  any path listed in `.gitmodules`.
- **Why:** the change is lost or conflicts on the next submodule update, and other
  boards never get it.
- **Fix:** open a PR in the submodule's own repository, then bump the submodule.

### Edits to third-party libraries (Must fix)

- **Look for:** changes under `SoarOS/Libraries/` (for example
  `embedded-template-library/`) or other vendored libraries.
- **Fix:** wrap or extend the library in project code instead.

### Invented hardware details (Must fix)

- **Look for:** new peripheral handles (`hspiN`, `huartN`, `UARTn`), pins,
  register addresses or timings that don't appear in the `.ioc`, `BOARD.md`,
  `main.h` or existing code.
- **Fix:** ask the author where the value came from. Report as a Question if you
  can't tell.

### Build output committed (Must fix)

- **Look for:** `Debug/`, `Release/`, `*.elf`, `*.bin`, `*.hex`, `*.map`, `*.o`.
- **Fix:** remove them from the commit and add them to `.gitignore`.

## Commands (§4)

### Received `Command` not `Reset()` on every path (Must fix)

- **Look for:** a `HandleCommand` / `Run` loop where some path (a `case`,
  `default:`, early `return` or `break`) skips `cm.Reset()` on a command taken
  from a queue.
- **Why:** `Reset()` frees the command's data. Each miss leaks heap memory and
  increments the shared allocation counter until it hits
  `MAX_NUMBER_OF_COMMAND_ALLOCATIONS` and the board asserts, usually mid-flight
  after a long run.
- **Fix:** call `cm.Reset()` once at the end of `HandleCommand`, after the switch,
  and make sure early returns also reset.

### `Reset()` after `Send` (Must fix)

- **Look for:** `cm.Reset()` (or reuse of `cm`'s data) after `Queue::Send`,
  `Task::SendCommand` or `Task::SendCommandReference`, whatever the return value.
- **Why:** on success the receiver now owns the data, so resetting frees it while
  the receiver still uses it (use-after-free, double free). On failure
  `Queue::Send` has already called `Reset()`.
- **Fix:** delete the `Reset()`. Check the return value of `Send` if the failure
  matters.

### Static external buffer shared without synchronization (Should fix)

- **Look for:** `SetCommandToStaticExternalBuffer()` on a buffer that the sender
  keeps writing to while the receiver may still be reading it.
- **Fix:** guard the buffer with a `Mutex` or double-buffer it, or use
  `CopyDataToCommand()` instead.

### Mutable globals shared between tasks without a `Mutex` (Must fix)

- **Why:** data races between tasks cause corrupt values that are hard to
  reproduce.
- **Fix:** send the data in a `Command`, publish it through `DataBroker`, or
  protect it with a `Mutex`.

## Interrupts (§5)

These apply to ISRs, HAL callbacks (`HAL_*_RxCpltCallback`, `HAL_GPIO_EXTI_Callback`,
...), IRQ handlers in `RunInterface.cpp`, and any function they call.

### Blocking or allocating calls from an ISR (Must fix)

- **Look for:** `SOAR_PRINT`, `SOAR_ASSERT`, `osDelay`, `vTaskDelay`,
  `Queue::Send`, `Queue::SendToFront`, `Task::SendCommand`, `Mutex::Lock`,
  `new`, `soar_malloc`, `CopyDataToCommand`, `AllocateData`, `DataBroker::Publish`.
- **Why:** these block, take a mutex or allocate heap memory. From an interrupt
  that hard-faults or deadlocks the board. `SOAR_PRINT` does all three, and
  `Queue::Send` itself calls `SOAR_PRINT` when the queue is full.
- **Fix:** use `Queue::SendFromISR`, `Mutex::LockFromISR` / `UnlockFromISR`, and
  hand data to a task as `DebugTask::InterruptRxData` does.

### Long ISRs (Should fix)

- **Look for:** loops, parsing, floating-point maths or sensor conversions inside
  an ISR.
- **Fix:** capture the raw data, signal a task, return. Do the work in the task.

## Output, errors and timing (§6)

### `printf` / `puts` / `std::cout` (Must fix)

- **Why:** they bypass the UART task, aren't thread-safe and may not be retargeted
  at all.
- **Fix:** `SOAR_PRINT(...)` (not in ISRs).

### `HAL_Delay()` in task code (Must fix)

- **Why:** it busy-waits, so the task keeps the CPU and starves every
  lower-priority task for the whole delay.
- **Fix:** `osDelay(ms)` or `vTaskDelay(MS_TO_TICKS(ms))`. `HAL_Delay` is fine
  only before `osKernelStart()`.

### Hard-coded tick counts (Should fix)

- **Look for:** raw numbers passed to `vTaskDelay`, `xQueueReceive`,
  `xTimerCreate` and similar, or maths assuming 1 tick = 1 ms.
- **Fix:** `MS_TO_TICKS()` / `TICKS_TO_MS()`.

### Unchecked errors (Should fix)

- **Look for:** ignored results of `xTaskCreate`, `CopyDataToCommand`,
  `AllocateData`, `soar_malloc`, HAL calls returning `HAL_StatusTypeDef`, or
  impossible states with no check.
- **Fix:** `SOAR_ASSERT(expr, "message")` for programming errors. Handle
  recoverable runtime failures (a sensor not responding) without asserting.

### Timer callback missing `Timer::DefaultCallback(xTimer)` (Must fix)

- **Why:** the `Timer` object's state stops matching the FreeRTOS timer.

## Memory (§7)

### Direct `malloc` / `free` / `calloc` / `realloc` (Must fix)

- **Why:** they use the newlib heap, not the FreeRTOS heap that SoarOS tracks, and
  aren't thread-safe.
- **Fix:** `soar_malloc` / `soar_free`, or `new` / `delete`.

### `new` / `delete` after `osKernelStart()` without justification (Should fix)

- **Look for:** allocation in `Run()`, `HandleCommand()`, drivers or callbacks,
  rather than in `InitTask()` or constructors.
- **Why:** repeated runtime allocation fragments a small heap, and a failure
  mid-flight is hard to recover from.
- **Fix:** allocate statically or during `InitTask()`. Command data allocated
  through `Command` is expected and fine.

### Growing STL containers in task code (Should fix)

- **Look for:** `std::vector`, `std::string`, `std::map`, `std::list`,
  `std::deque`, `std::unordered_map`.
- **Fix:** fixed-size arrays or ETL containers (`etl::vector<T, N>`,
  `etl::string<N>`, ...).
