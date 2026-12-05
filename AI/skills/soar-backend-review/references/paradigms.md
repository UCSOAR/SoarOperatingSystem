# SOAR paradigms

The patterns SOAR firmware is expected to follow. Deviations are usually Should
fix. Hard rules are in `forbidden.md`. Code examples are in Markdown on purpose:
SoarOS is compiled by CubeIDE, so `.c` / `.cpp` files here would be built into
firmware.

## Boot flow

```
main.c (CubeMX)  ->  run_interface()      inside USER CODE BEGIN 2
                 ->  run_main()           main_avionics.cpp
                       X::Inst().InitTask() for every task
                       osKernelStart()    never returns
```

- New tasks must be initialized in `run_main()` before `osKernelStart()`.
- No application logic in `main.c`.
- IRQ-to-C++ bridges go in `Components/Core/RunInterface.cpp` inside
  `extern "C"`.

## Task

```cpp
// SystemDefines.hpp
constexpr uint8_t  TASK_IMU_PRIORITY          = 3;    // Sensor sampling, above logging
constexpr uint8_t  TASK_IMU_QUEUE_DEPTH_OBJS  = 10;   // Commands buffered before Send fails
constexpr uint16_t TASK_IMU_STACK_DEPTH_WORDS = 512;  // Measured high-water mark + margin

// ImuTask.hpp
class ImuTask : public Task {
 public:
  static ImuTask& Inst() {
    static ImuTask inst;
    return inst;
  }
  void InitTask();

 protected:
  static void RunTask(void* pvParams) { ImuTask::Inst().Run(pvParams); }
  void Run(void* pvParams);
  void HandleCommand(Command& cm);

 private:
  ImuTask() : Task(TASK_IMU_QUEUE_DEPTH_OBJS) {}
  ImuTask(const ImuTask&);                 // Not implemented
  ImuTask& operator=(const ImuTask&);      // Not implemented
};

// ImuTask.cpp
void ImuTask::InitTask() {
  SOAR_ASSERT(rtTaskHandle == nullptr, "Cannot initialize IMU task twice");
  BaseType_t rtValue = xTaskCreate((TaskFunction_t)ImuTask::RunTask, (const char*)"ImuTask",
                                   (uint16_t)TASK_IMU_STACK_DEPTH_WORDS, (void*)this,
                                   (UBaseType_t)TASK_IMU_PRIORITY, (TaskHandle_t*)&rtTaskHandle);
  SOAR_ASSERT(rtValue == pdPASS, "ImuTask::InitTask() - xTaskCreate() failed");
}

void ImuTask::Run(void* pvParams) {
  while (1) {
    Command cm;
    qEvtQueue->ReceiveWait(cm);
    HandleCommand(cm);
  }
}

void ImuTask::HandleCommand(Command& cm) {
  switch (cm.GetCommand()) {
    case REQUEST_COMMAND:
      switch (cm.GetTaskCommand()) {
        case IMU_SAMPLE: /* ... */ break;
        default: SOAR_PRINT("ImuTask - unknown task command %d\n", cm.GetTaskCommand()); break;
      }
      break;
    default:
      SOAR_PRINT("ImuTask - unknown command %d\n", cm.GetCommand());
      break;
  }
  cm.Reset();  // Every path
}
```

Check for:

- Singleton with private constructor and disabled copy and assignment.
- `PRIORITY`, `QUEUE_DEPTH`, `STACK_DEPTH_WORDS` in `SystemDefines.hpp`, each
  `constexpr` with a comment. Not hard-coded in the task.
- Both asserts in `InitTask()`.
- `Run()` blocks on the queue (or a timed `Receive`) instead of polling with a
  delay.
- Nested switch with `default:` branches that `SOAR_PRINT`.
- A new `TaskCommand` sent somewhere must have a matching `case` in the
  receiver.

## Sending a Command

```cpp
Command cm(TASK_SPECIFIC_COMMAND, IMU_SAMPLE);
cm.CopyDataToCommand(reinterpret_cast<uint8_t*>(&sample), sizeof(sample));
LoggerTask::Inst().SendCommandReference(cm);   // Do not Reset() cm afterwards
```

`GLOBAL_COMMANDS` (`REQUEST_COMMAND`, `TASK_SPECIFIC_COMMAND`, ...) is defined
in each board repo, not in SoarOS. Check the board's definition for the real
names before reporting an unknown command. `DATA_BROKER_COMMAND` is used by
SoarOS's `DataBroker` and must exist in every board.

## DataBroker

For sensor and telemetry data that several tasks consume.

```cpp
// Publisher
DataBroker::Publish<ImuData>(&imuData);

// Subscriber, in InitTask() or Run() before the loop
DataBroker::Subscribe<ImuData>(this);

// Subscriber, in HandleCommand
case DATA_BROKER_COMMAND: {
  ImuData data = DataBroker::ExtractData<ImuData>(cm);
  // ...
  break;
}
// cm.Reset() at the end as usual
```

- Prefer DataBroker over sending the same data to several tasks by hand.
- Subscribers must handle `DATA_BROKER_COMMAND` and still `Reset()`.

## ISR handoff

Follow `DebugTask::InterruptRxData`: in the ISR, store the byte or buffer, and when
a full message is ready, build a `Command` without allocating and
`SendFromISR` it to the task. Re-arm the receive (`HAL_UART_Receive_IT`). Do
everything else in the task.

## Files and style

- New files use the templates in `Components/Examples/FileTemplates/` (`@file`,
  `@author`, `@date`, `@brief`, then section comments).
- clang-format Google style, `ColumnLimit: 120`, `SortIncludes: false`.
- `constexpr` ALL_CAPS constants with comments, rather than `#define`.
- Doxygen `@brief` / `@param` / `@return` on functions.
