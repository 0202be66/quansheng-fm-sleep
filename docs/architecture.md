# 架构说明

[简体中文 README](../README.md) · [English README](../README_EN.md) · [更新记录](../CHANGELOG.md) · [测试方案](testing.md) · [刷机恢复](recovery.md) · [功耗管理](power-management.md)

---

## 1. 总体原则

- **零 EEPROM 布局变更**：`gFmSleepMinutes`、`gFmSleepDeep`、`sleepPreset`、`sleepStartTick`、`sleepLastBusyTick` 全部位于 `.bss` RAM，重启即归零。
- **双目标严格隔离**：`build.py` 使用 `make -B` 顺序编译：
  - `K5` → `ENABLE_CHINESE_FULL=0 ENABLE_PINYIN=0` → `LOSEHU133`（8 KB EEPROM）
  - `K6` → `ENABLE_CHINESE_FULL=4 ENABLE_PINYIN=1` → `LOSEHU133H`（≥ 2 Mbit EEPROM）

## 2. 定时与调度

- `SystickHandler()`（`firmware/scheduler.c`）每 10 ms 递增 `volatile uint32_t gGlobalSysTickCounter`。
- 主循环 `APP_TimeSlice500ms()` 在前部调用 `CheckFmSleep()`（`firmware/app/app.c`）。
- `FM_SleepTick(bool canExit)` 使用无符号差值 `now - sleepStartTick` 计算已过去节拍（`FM_SLEEP_TICKS_PER_MIN = 6000`），避免 `gNextTimeslice_500ms` 布尔标志合并导致的丢拍，并天然免疫 32 位回绕。
- 剩余分钟向上取整显示，仅在变化时置位 `gUpdateDisplay = true`。
- **空闲宽限**：到期且 `canExit == true` 时，若仍停留在未确认的 `gAskToSave`/`gAskToDelete`/`gWasFKeyPressed`/`gInputBoxIndex`，等待 `FM_SLEEP_IDLE_GRACE_TICKS = 3000`（30 s）后丢弃这些状态并执行退出。

## 3. 退出条件 `canExit`

同时满足以下条件才允许退出 FM：

1. `gCurrentFunction == FUNCTION_FOREGROUND`
2. `!gPttIsPressed && !gPttDebounceCounter && !gFlagPrepareTX`
3. `gKeyReading0 == KEY_INVALID && gKeyReading1 == KEY_INVALID`
4. `!SerialConfigInProgress() && !gFmRadioCountdown_500ms && !gFM_RestoreCountdown_10ms && !gReducedService`
5. `gScreenToDisplay == DISPLAY_FM`
6. `gFM_ScanState == FM_SCAN_OFF || (!gFM_AutoScan && gFM_FoundFrequency)`

## 4. 结束行为状态机（T2.0）

- **模式 A（`gFmSleepDeep == false`）**：调用 `ACTION_FM()` → `ApplyVfoRequest()` → `GUI_SelectNextDisplay(DISPLAY_MAIN)`，关闭 FM 并恢复对讲待机。
- **模式 B（`gFmSleepDeep == true`）**：调用 `FM_EnterDeepSleep()`，按顺序关闭音频功放/BK1080、BK4819、手电筒、背光、ST7565 LCD，关闭 SysTick/ADC 与非必要外设时钟，进入 `FM_SleepHaltLoop()`（`__WFI()`），由机械电源旋钮关再开复位恢复。

## 5. 界面显示

- `UI_DisplayFM()`（`firmware/ui/fmradio.c`）：
  - 未定时：`FM`
  - 模式 A：`FM  %um`（最长 `FM  120m`，8 个 ASCII 字符 = 56 px，居中 `x=36..92`）
  - 模式 B：`SL  %um`（最长 `SL  120m`，同上，纯 ASCII 兼容 K5 与 K6 字库）
