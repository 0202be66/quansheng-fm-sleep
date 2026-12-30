# 测试方案与验证边界

[简体中文 README](../README.md) · [English README](../README_EN.md) · [更新记录](../CHANGELOG.md) · [架构说明](architecture.md) · [刷机恢复](recovery.md) · [功耗管理](power-management.md)

---

## 1. ARM Unicorn 自动化回归测试

运行 `python build.py both` 时，脚本会在打包后自动调用 `firmware/test_fm.py`，在 Unicorn ARM Cortex-M0 模拟器中直接执行编译生成的真实 Thumb 机器码。

### 当前覆盖范围
- **基础映像校验**：Flash 大小 `0x2000..0xF000`、`SP` 8 字节对齐、复位向量合法、CRC-16/XMODEM 校验、互斥固件标识 `LOSEHU133\0` / `LOSEHU133H\0`。
- **`.data` 初始化镜像**：按 `DATA_Init()` 从 Flash 复制 `.data` 到 SRAM，确保 `gRequestDisplayScreen == 0xFF`、`gKeyReading1 == 19` 等为真实启动值。
- **五档定时完整路径**：15 / 30 / 60 / 90 / 120 分钟逐分钟边界、取消、换档重新计时、短按 `8` 输入 `08x.x`、`F+8` 短/长按不误触发、手动退出取消。
- **延后退出保护**：RX/TX/INCOMING/MONITOR、PTT/去抖/准备发射、按键未松开、串口写频、FM 恢复倒计时、极低电量、非 FM 界面、搜台等全部场景。
- **T1.2 缺陷回归**：
  - 真实 `SystickHandler()` 跨 32 位回绕与 6000 个合并节拍零丢拍。
  - `M-SCAN` 未锁台延后、已锁台允许退出。
  - 放弃的输频自动设置 `gKeyInputCountdown`，到期空闲 30 s 后放弃并退出。
  - `KEY_3` 长按在 `gAskToSave` 期间拒绝切换模式。
  - `gFM_Channels[20]` 保存越界保护。
  - `BK1080_SetFrequency(1080)` 正确选择 `band=0`、`channel=410`（`0x819A`）与 `FM_FindNextChannel` 接受 `1080`。
  - `gLowBattery` 电压从等级 0 跳到等级 4（跳过等级 2）正确清零。
  - `BATTERY_TimeSlice500ms()` 进入 `gReducedService` 主动关闭 FM。
  - `FUNCTION_Foreground(FUNCTION_INCOMING)` 在 `DISPLAY_MAIN` 下重装 `gFM_RestoreCountdown_10ms`。
- **T2.0 深度休眠**：
  - 未定时长按 `9` 无效；短按 `9` 正常输频；`F+9` 无效。
  - 定时后长按 `9` 切换模式 A/B；换档保留模式；归零或 `FM_TurnOff()` 重置为模式 A。
  - 模式 B 到期严格按顺序调用：`AUDIO_AudioPathOff` → `BK1080_Init(0, 0)` → `BK4819_WriteRegister(3F/02/70/36/33 = 0)` → `BK4819_DisableVox` → `BK4819_Sleep` → `BACKLIGHT_TurnOff` → `ST7565_ShutDown` → `ADC_Disable` → `FM_SleepHaltLoop`，且不调用 `ApplyVfoRequest`/`GUI_SelectNextDisplay`。

## 2. 必须真机实测的项目（模拟测试无法替代）

1. **走时精度**：使用秒表对比 `RCHF` 内部 RC 振荡器在 15 min 与 120 min 下的真实偏差（室温与低温/低电）。
2. **模式 B 待机电流**：使用万用表串联电源测出正常 FM 播放、模式 A 对讲待机、模式 B 深度休眠三态真实电流（mA/μA）。
3. **机械旋钮恢复**：进入模式 B 后关闭电源旋钮再重新开机，确认冷启动、信道、校准、背光与 LCD 均完全正常。
4. **音频爆音与开关机感官**：确认退出 FM 及进入模式 B 时功放无明显“啪”声或底噪漏音。
5. **108.0 MHz 实收**：在 VFO 与 MR 模式下保存并调谐 108.0 MHz，确认 BK1080 实际锁频正确。
6. **低电量与 Type-C 充电**：确认低电报警、极低电关停 FM 与插拔 Type-C 充电时行为符合预期。
7. **长按手感与夜间盲操**：确认长按 `8`、`9`（400 ms）在锁键/解锁/输频/搜台下的实际交互体验。
