<div align="center">

# Quansheng FM Sleep

**为泉盛 UV-K5 / UV-K6 打造的 FM 广播睡眠定时器与定时深度休眠固件**

**简体中文** | [English](README_EN.md)

[![Build and Emulate](https://github.com/0202be66/quansheng-fm-sleep/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/0202be66/quansheng-fm-sleep/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-T2.2%20Testing-orange.svg)](CHANGELOG.md)
[![Targets](https://img.shields.io/badge/targets-UV--K5%20133%20%7C%20UV--K6%20133H-blue.svg)](#构建目标)
[![License](https://img.shields.io/badge/license-Apache%202.0-green.svg)](LICENSE)

[快速上手](#使用说明) · [模式对比](#模式对比) · [缺陷修复](#顺手修复的缺陷) · [构建目标](#构建目标) · [本地构建](#本地构建与测试) · [文档导航](#文档导航) · [致谢](#致谢)

</div>

---

基于 [LOSEHU 0.13.3](https://github.com/losehu/uv-k5-firmware-custom/tree/0.13.3) 中文标准版（`LOSEHU133`）与 H 扩容版（`LOSEHU133H`）二次开发。在不改动 Bootloader、EEPROM 数据布局、射频校准及发射参数的前提下，增加适合睡前收听广播的精准定时与低功耗关断功能。

> [!WARNING]
> **当前版本 `T2.0` 处于测试阶段。** 两个构建目标均已通过 ARM Unicorn 函数模拟与硬件关断序列校验；**UV-K6（`LOSEHU133H`）已完成 15 分钟模式 B 粗略实机测试**（到点静音熄屏、旋钮关再开正常恢复，信道/字库/收发正常）。**UV-K5 实机测试、120 分钟走时偏差、静态休眠电流及更多边界场景仍待验证。** 仓库仅托管源码、测试与文档，测试固件位于 [Pre-release](https://github.com/0202be66/quansheng-fm-sleep/releases/tag/T2.0-test1)。

---

## 使用说明

进入 **FM 广播**，停止搜台，退出频率输入，解锁键盘后即可操作：

| 操作 | 触发方式 | 效果 | 屏幕显示 | 提示音 |
| --- | --- | --- | --- | --- |
| **设置定时时长** | 长按数字 **`8`**（按住约 400 ms） | `15 → 30 → 60 → 90 → 120 分钟 → 关闭` | `STBY 120m`（默认） | 确认音 |
| **切换结束行为** | 定时开启时，长按数字 **`9`**（按住约 400 ms） | 在 **模式 A（待机）** 与 **模式 B（深度休眠）** 间切换 | `STBY 120m` ↔ `SLEEP 120m` | 单音（A）/ 双音（B） |
| **正常输入频率** | 短按数字 **`8`** / **`9`** | 照常输入（如 `088.1`、`099.5`、`108.0`） | 正常输频界面 | 正常按键音 |
| **功能组合键** | **`F + 8`** / **`F + 9`**（短按或长按） | 不会误触发定时器或切换模式 | — | 错误提示音 |

### 细节与保护机制

- **精确计时**：基于 10 ms 硬件节拍差值 `gGlobalSysTickCounter`（无符号回绕安全），消除主循环阻塞导致的 500 ms 节拍丢失与累积漂移。剩余分钟向上取整。
- **状态隔离**：定时时长与 A/B 模式为纯 RAM 会话状态，**不写入 EEPROM**。切换时长保留当前 A/B 模式；取消到关闭、手动退出 FM 或重启会清除计时并重置为模式 A。
- **延后退出与防卡死**：到期时若正在收发、PTT 去抖、按键、串口写频或自动搜台中，将延后退出；手动锁台（`M-SCAN` 已锁台）允许直接退出。放弃的输频/保存/删除提示在到期后空闲 **30 秒** 自动放弃并退出，**绝不会自动确认保存或删除**。

---

## 模式对比

| 特性 | 模式 A（默认，对讲待机） | 模式 B（T2.0，深度休眠） |
| --- | --- | --- |
| **屏幕标题** | `STBY 120m` | `SLEEP 120m`（反白胶囊） |
| **FM / BK1080** | 静音并关断 | 静音并关断 |
| **音频功放** | 关闭 | 关闭（含 10 ms 放电等待） |
| **BK4819** | 恢复对讲待机接收 | 静默寄存器并进入 `BK4819_Sleep()` |
| **屏幕 / 背光 / 手电筒** | 恢复对讲主界面 | 熄灭背光与手电筒，ST7565 进入休眠 |
| **主控与时钟** | 正常运行 | 关闭 SysTick/ADC 与外设时钟，进入 `__WFI()` |
| **恢复方式** | 直接操作或接收对讲信号 | **机械电源旋钮关闭再重新打开** |
| **适合场景** | 睡前听广播后仍需守候对讲 | 睡前听广播，希望整机彻底静音熄屏省电 |

> [!IMPORTANT]
> 模式 A 到点后**整机仍然通电，收到对讲信号仍可能出声**。模式 B 到点后主控停止电压监测，若希望彻底断电或长期存放，仍请关闭机械电源旋钮。

---

## 顺手修复的缺陷

在开发睡眠定时器期间，我们对上游代码与 T1.2 进行了交叉审查，并一并修复了以下确认存在的缺陷（均已纳入 ARM Unicorn 回归测试）：

### 上游 LOSEHU 0.13.3 缺陷修复
- **`108.0 MHz` 越界读与存台失效**：修复 `BK1080_SetFrequency(1080)` 因严格 `< upper` 导致的频段表越界读与 `SEEK_THRESHOLD` 污染；同步修复 `FM_CheckValidChannel()` 拒绝 `108.0 MHz` 存台的问题。
- **FM 20 信道越界写（`gFM_Channels[20]`）**：修复自动搜台存满 20 个台后 `gFM_ChannelPosition` 未归零导致的数组越界写及内存破坏，并补齐 `gFM_ChannelPosition`、`FM_SelectedChannel` 与 `gInputBoxIndex` 边界校验。
- **`KEY_3` 切换模式误删信道**：修复保存/删除提示或输频期间长按 `3` 切换 VFO/MR 导致界面仍显示“保存?”却实际删除 MR 信道的问题。
- **极低电量保护漏关 FM 与背光**：修复进入 `gReducedService` 极低电量保护时未调用 `FM_TurnOff()` 导致按键锁死但 FM 仍持续出声耗电，以及背光设为常亮时未熄灭的问题。
- **低电标志锁存（`gLowBattery`）**：修复电池电压从低电直接跳升到 3 格以上（跳过 2 格）时低电报警标志无法清除的问题。
- **退播爆音与提示音静音顺序**：关断 BK1080 时置位 `DMUTE`（`0x4241`）降低退播爆音；修正 `AUDIO_PlayBeep()` 仅在开扬声器时先解除 BK1080 静音再开功放。

### 睡眠定时器稳定性修复（相较 T1.2）
- **防 500 ms 丢拍与漂移**：改用 10 ms `gGlobalSysTickCounter` 无符号差值（兼容 32 位回绕），避免提示音/写频阻塞导致定时偏慢。
- **防永久卡死不退出**：修复侧键调参（如默认 `SIDE2` 带宽 / `SIDE1` `D_DCD`）、短暂来电打断 5 秒恢复窗口（`FUNCTION_INCOMING`）、手动搜台已锁台（`M-SCAN`）及放弃的输频/保存/删除提示导致定时卡在 `1m` 永不退出的问题。
- **完善退出前保护**：补充 PTT 去抖、准备发射、串口写频、FM 恢复倒计时及极低电量等检查，避免在关键操作中途打断。

---

## 构建目标

| 命令参数 | 固件标识 | 适用设备与硬件要求 |
| --- | --- | --- |
| `K5` | `LOSEHU133` | 泉盛 UV-K5 标准版，原装 **8 KB** EEPROM |
| `K6` | `LOSEHU133H` | 泉盛 UV-K6 扩容版，**≥ 2 Mbit（本机 512 KB）** EEPROM，已有 H 版字库与拼音数据 |

> [!CAUTION]
> **两个版本必须独立编译、独立测试、独立刷入，严禁混用。** 切勿将 `K6`（`LOSEHU133H`）刷入 8 KB EEPROM 的 K5，高地址回绕可能覆盖设置与校准数据。本项目未对其他硬件平台或 HS 版进行验证。

---

## 本地构建与测试

```sh
python -m pip install -r requirements.txt
python build.py both   # 也可单独传 K5 或 K6
```

`build.py` 会自动检测本地 `.tools/` 目录中的 `xpack-arm-none-eabi-gcc`、`make` 与 `deps*`（若无则使用系统 `PATH`），并显式固定所有 Makefile 特性开关防止环境变量泄漏。每次构建后自动执行：

1. **Flash 容量硬校验**：`firmware.bin` 必须位于 `0x2000..0xF000`（≤ 61,440 字节）
2. **映像完整性校验**：复位向量、`SP` 8 字节对齐与 CRC-16/XMODEM
3. **版本互斥标识校验**：确认仅包含 `LOSEHU133\0` 或 `LOSEHU133H\0`
4. **全量 ARM Unicorn 回归测试**（[firmware/test_fm.py](firmware/test_fm.py)）

> [!TIP]
> 产物仅输出到本地 `dist/` 目录（已加入 `.gitignore`）。构建脚本从不打开串口或自动刷机；请勿使用上游 Makefile 的 `all` 或 `flash` 目标。

---

## 文档导航

| 文档 | 内容说明 |
| --- | --- |
| [CHANGELOG.md](CHANGELOG.md) | 从 T1 → T1.1 → T1.2 → T2.0 的完整更新记录 |
| [docs/architecture.md](docs/architecture.md) | 定时状态机、10 ms 时钟节拍与双机型架构 |
| [docs/testing.md](docs/testing.md) | ARM Unicorn 模拟覆盖范围与真机验收清单 |
| [docs/recovery.md](docs/recovery.md) | 刷机前备份、Bootloader 升级与异常恢复指南 |
| [docs/power-management.md](docs/power-management.md) | F4HWN `SetOff` 源码对比与 T2.0 低功耗关断方案 |

---

## 安全边界

- **不修改** Bootloader、发射功率、频段限制或射频校准参数。
- **不改变** 现有 EEPROM 数据布局，不覆盖信道、字库或开机画面。
- **不自动** 连接或刷入对讲机；**不上传** 个人信道、校准数据或预编译二进制文件。
- **如实区分** ARM 模拟测试通过与真机验收通过，未实测项均已明确标注。

---

## 致谢

由衷感谢所有为泉盛 UV-K5 / UV-K6 开源生态付出心血的开发者与爱好者，没有你们的探索与无私分享，就没有本项目：

- **[Dual Tachyon](https://github.com/DualTachyon/uv-k5-firmware)** —— 泉盛 UV-K5 开源固件与底层硬件逆向工程的奠基人，为整个社区打开了自由定制之门。
- **[LOSEHU（losehu / 0.13.3）](https://github.com/losehu/uv-k5-firmware-custom/tree/0.13.3)** —— 本项目直接基于其优秀的中文标准版与 H 扩容版固件，感谢其在中文字库、拼音输入法及本土化体验上的持续打磨。
- **[F4HWN（Armel）](https://github.com/armel/uv-k5-firmware-custom)** —— 感谢其高质量的开源固件工程实践，特别是 `SetOff` 省电思路与低电量保护实现为本项目 T2.0 提供了宝贵参考。
- **[egzumer](https://github.com/egzumer/uv-k5-firmware-custom) 及全体泉盛 UV-K5 / UV-K6 开源社区贡献者** —— 感谢在 DP32G030 外设定义、BK1080 / BK4819 / ST7565 驱动分析、频谱/FM 改进及详尽技术文档上的持续贡献。
- **开源工具链与仿真生态**：感谢 **Arm GNU Toolchain** / **xPack**、**GNU Make**、**[Unicorn Engine](https://www.unicorn-engine.org/)**、**crcmod** 以及 **GitHub Actions**，让固件的自动化构建与 ARM 指令级回归测试成为可能。
- **每一位业余无线电（HAM）与收音机同好**：感谢开源共享精神、每一次实测反馈与对无线电技术的热爱。

本项目遵循 [Apache 2.0](LICENSE) 开源协议，并保留各上游及第三方组件的原始版权声明与许可证。
