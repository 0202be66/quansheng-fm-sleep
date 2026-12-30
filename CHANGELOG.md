# 更新记录

[简体中文 README](README.md) · [English README](README_EN.md) · [架构说明](docs/architecture.md) · [测试方案](docs/testing.md) · [刷机恢复](docs/recovery.md) · [功耗管理](docs/power-management.md)

---

## T2.0（`T2.0-test1` 测试版：K6 已完成 15 分钟模式 B 粗略实测）

### 新增
- **T2 定时深度休眠（双模式可选）**：
  - 定时已开启时，长按 `9`（400 ms）在 **模式 A（`FM  xxm`，退出 FM 返回对讲待机）** 与 **模式 B（`SL  xxm`，整机进入低功耗休眠）** 之间切换，切换时提供单音/双音区分提示。
  - 新增 `ST7565_ShutDown()`：按 `0xAE`（Display OFF）→ `0xA5`（All Pixel ON，进入 ST7565 休眠）→ `0x28`（关闭内部升压/稳压/跟随）序列关闭 LCD，并等待 SPI TX FIFO 完成。
  - 新增 `FM_EnterDeepSleep()`：静音并关闭音频功放与 BK1080 → 10 ms 功放放电 → 直接写 `BK4819_REG_3F/02/70/36/33 = 0`、`BK4819_DisableVox()`、`BK4819_Sleep()` → 关闭手电筒、背光 PWM 与 LCD → 关闭中断、`SysTick`、`ADC` 与外设时钟门控 → 进入 `FM_SleepHaltLoop()`（`__WFI()` 无限等待，需机械电源旋钮关再开恢复）。
- **工程化与 CI**：
  - `build.py` 支持自动检测 `.tools/`、显式固定 Makefile 参数、强制 Flash 60 KB 上限校验。
  - 新增 GitHub Actions CI（`.github/workflows/ci.yml`）与全套中文文档（`docs/`）。

### 修复（T1.2 全面审查确认的缺陷）
- **计时丢拍与回绕**：改用 `gGlobalSysTickCounter`（10 ms 无符号差值），避免主循环阻塞超过 500 ms 时 `gNextTimeslice_500ms` 合并丢拍导致定时偏慢，并覆盖 32 位计数器回绕。
- **可能永久无法退出的状态**：
  - 手动搜台（`M-SCAN`）已锁台（`!gFM_AutoScan && gFM_FoundFrequency`）时允许正常到期退出。
  - FM 数字输入（`Key_DIGITS`）补充 `gKeyInputCountdown = key_input_timeout_500ms`。
  - 放弃的输频/保存/删除/`F` 键状态在到期空闲 30 秒后自动丢弃并退出，绝不自动确认保存或删除。
  - 侧键（如默认 `SIDE2` `WIDTH`、`SIDE1` `D_DCD`）在 FM 下调整参数时保持 `DISPLAY_FM`，避免将 `gFmRadioMode` 滞留在 `DISPLAY_MAIN` 导致定时失效。
  - `FUNCTION_Foreground(FUNCTION_INCOMING)` 在 `gFmRadioMode && gScreenToDisplay != DISPLAY_FM` 时重新装填 `gFM_RestoreCountdown_10ms`。
  - `CheckFmSleep()` 补充 `!gPttDebounceCounter && !gFlagPrepareTX && gKeyReading0 == KEY_INVALID && !SerialConfigInProgress() && !gFmRadioCountdown_500ms && !gFM_RestoreCountdown_10ms && !gReducedService` 保护。
- **按键与越界缺陷**：
  - `KEY_3` 长按在 `gInputBoxIndex`/`gAskToSave`/`gAskToDelete`/`gFM_ScanState` 活动期间拒绝切换 VFO/MR，防止保存提示界面下误删 MR 信道。
  - 修复 `gFM_Channels[20]`（`gFM_ChannelPosition` / `gEeprom.FM_SelectedChannel`）越界写及 `FM_PlayAndUpdate()` 自动搜台结束未归零 `gFM_ChannelPosition` 的问题。
  - `Key_EXIT()` 增加 `gInputBoxIndex` 边界检查；移除 `fm.c` 重复的 `bool gFM_AutoScan;` 定义。
- **BK1080 与音频**：
  - 修复 `BK1080_SetFrequency(1080)` 严格 `< upper` 导致数组越界读与 `SEEK_THRESHOLD` 污染；`FM_CheckValidChannel()` 同步改为 `<= 1080`。
  - `BK1080_Init(0, false)` 置位 `DMUTE`（`0x4241`）减少关机爆音。
  - `AUDIO_PlayBeep()` 仅在 `gFmRadioMode && gEnableSpeaker` 时解除 BK1080 静音，并调整到开启功放之前。
- **电池保护**：
  - 修复 `gLowBattery` 在电压从等级 0/1 直接跳到等级 3+（跳过等级 2）时无法清除的锁存问题。
  - `BATTERY_TimeSlice500ms()` 进入 `gReducedService` 极低电量保护时主动调用 `FM_TurnOff()` 并无条件关闭背光。
- **测试套件**：
  - `firmware/test_fm.py` 补齐 `.data` 段从 Flash 到 SRAM 的启动拷贝，新增全部修复项与 T2 关断顺序的 ARM Unicorn 回归测试。

## T1.2（`main` 回退基线：`dc94ac8`）
- 修复 `F` 加短按 `8` 误触发及到期打断输入/搜台的问题，新增 `K6`（`LOSEHU133H`）构建目标。

## T1.1
- 增加 120 分钟档位。

## T1
- 初始增加 15 / 30 / 60 / 90 分钟四档 FM 睡眠定时。
