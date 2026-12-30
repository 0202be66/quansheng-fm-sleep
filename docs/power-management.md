# 功耗管理方案（T2.0）

[简体中文 README](../README.md) · [English README](../README_EN.md) · [更新记录](../CHANGELOG.md) · [架构说明](architecture.md) · [测试方案](testing.md) · [刷机恢复](recovery.md)

---

## 1. 与 F4HWN `SetOff` 的对比分析

基于参考源码（F4HWN v4.3 `ENABLE_FEAT_F4HWN_SLEEP`）：

| 维度 | F4HWN `SetOff` | Quansheng FM Sleep T2.0（模式 B） |
| --- | --- | --- |
| 定位 | 熄屏 + 20× 慢速轮询省电 | 定时结束后整机低功耗停机（旋钮重启恢复） |
| BK1080 FM 芯片 | **未关闭**（FM 继续播放） | 调用 `FM_TurnOff()` 静音并关断（`REG_02=0x4241`, `PB15=1`） |
| 音频功放 | **未关闭** | `AUDIO_AudioPathOff()` + 10 ms 放电等待 |
| BK4819 | 仅在非 FM 的 `POWER_SAVE` 周期休眠 | 直接清零 `REG_3F/02/70/36/33`、`DisableVox()`、`BK4819_Sleep()` |
| ST7565 LCD | `0x28` + `0x40` + `0xAE`（缺少 FIFO 等待与 `0xA5`） | `0xAE` → `0xA5` → `0x28` + `SPI_WaitForUndocumentedTxFifoStatusBit()` |
| 背光 / 手电筒 / LED | 仅背光归零；红灯每 2 秒闪烁一次 | 背光 PWM 归零并关灯；强制关闭手电筒；红绿灯清零 |
| 主控时钟 / 中断 | 保持 48 MHz + SysTick + 忙等循环 | 关闭全局中断、`SysTick`、`ADC` 与外设时钟门控，进入 `__WFI()` |
| 唤醒方式 | 任意按键 / RX / TX | 机械电源旋钮关闭再重新打开 |

> 注意：`BK4819_SetupPowerAmplifier(0, 0)` 在上游代码中硬编码了 `enable = 1`，会使 `REG_36` bit 7（PA_CTL）保持为 1。因此 T2.0 在 `FM_EnterDeepSleep()` 中直接写入 `BK4819_REG_36 = 0x0000`。

## 2. 外设关断顺序

1. `FM_TurnOff()`（关闭音频通路，静音并关闭 BK1080）
2. `SYSTEM_DelayMs(10)`（功放电容放电，降低爆音）
3. BK4819 寄存器静默 + `BK4819_DisableVox()` + `BK4819_Sleep()`
4. 手电筒关断、`PWM_PLUS0_CH0_COMP = 0`、`BACKLIGHT_TurnOff()`
5. `ST7565_ShutDown()`
6. `gReducedService = true`、`gCurrentFunction = FUNCTION_POWER_SAVE`
7. `__disable_irq()`、`SysTick->CTRL = 0`、`ADC_Disable()`、关闭 `SYSCON_DEV_CLK_GATE` 中 UART0/1/2、SPI0/1、PWM_PLUS0/1、SARADC、CRC、AES 时钟
8. `FM_SleepHaltLoop()`（`for (;;) { __WFI(); }`）

## 3. 电池保护与已知限制

- **运行期间极低电量保护**：修复后，`BATTERY_TimeSlice500ms()` 在进入 `gReducedService` 前主动调用 `FM_TurnOff()` 并无条件熄灭背光，防止电池过放时 FM 继续出声耗电。
- **进入模式 B 之后**：主控已关闭 `SysTick` 与 `ADC`，不再执行软件电压监测或 Type-C 充电界面刷新。若在极低电量下仍长期不断开电源旋钮，静态漏电流仍会缓慢消耗电池——**具体静态电流与 DP32G030 在 `__WFI()` 下的功耗必须通过万用表真机实测确认。**
- 因仓库 `firmware/bsp/dp32g030/pmu.h` 未提供 DP32G030 深度停机（STOP/SLEEPDEEP）寄存器位定义，T2.0 未盲写未文档化的 PMU 位，以确保机械旋钮 100% 可靠冷启动恢复。
