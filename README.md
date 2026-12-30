# Quansheng FM Sleep

给泉盛 UV-K5 和 UV-K6 增加 **FM 广播睡眠定时器** 与 **定时深度休眠（T2.0）**。基于 [LOSEHU 0.13.3](https://github.com/losehu/uv-k5-firmware-custom/tree/0.13.3) 中文标准版（`LOSEHU133`）与 H 扩容版（`LOSEHU133H`）。

> [!WARNING]
> **当前版本 T2.0 处于测试阶段。** 两个构建目标均已通过 ARM Unicorn 函数模拟与硬件关断序列校验，**尚未完成真机验收**。仓库仅托管源码、测试与文档，不包含预编译固件或个人校准/信道数据。

## 使用说明

进入 FM 广播，停止搜台，退出频率输入，解锁键盘。

1. **设置定时时长**：长按数字 **`8`**（按住约 **400 ms** 立即切换一档，无需等到松开）。
   **`15 → 30 → 60 → 90 → 120 分钟 → 关闭`**
2. **切换定时结束行为（T2.0 新增）**：定时已开启时，长按数字 **`9`**（按住约 **400 ms**）在两种模式间切换：
   - **模式 A（默认，待机）**：标题显示 **`FM  120m`**。到点关闭 FM 收音机并返回对讲待机；**整机仍通电，收到对讲信号仍可能出声**。
   - **模式 B（深度休眠）**：标题显示 **`SL  120m`**，切换时发出双音提示（切回模式 A 为单音）。到点后关闭音频功放、BK1080、BK4819、手电筒、背光与 ST7565 屏幕，关闭 SysTick/ADC 与外设时钟并进入 `__WFI()` 停止循环。**需将机械电源旋钮关闭再重新打开恢复使用。**
3. 短按 `8` / `9` 仍正常输入频率数字（如 `088.1`、`099.5`、`108.0`）。`F+8` / `F+9` 不会误触发定时器。
4. 切换时长保留当前 A/B 模式；取消到关闭、手动退出 FM 或重启会清除计时并重置为模式 A（纯 RAM 会话状态，**不写入 EEPROM**）。
5. 使用 `gGlobalSysTickCounter`（10 ms 硬件节拍差值，无符号回绕安全），消除主循环阻塞导致的 500 ms 节拍丢失与累积漂移。剩余分钟向上取整。
6. 若到期时正在收发、PTT 去抖、按键、串口写频或搜台中，将延后退出；若停留在手动锁台（`M-SCAN` 已找到台），允许直接退出。放弃的输频/保存/删除提示在到期后空闲 **30 秒** 自动放弃并退出，**绝不会自动确认保存或删除**。

## 构建目标

| 命令参数 | 固件标识 | 适用设备与要求 |
| --- | --- | --- |
| `K5` | `LOSEHU133` | 泉盛 UV-K5 标准版，原装 8 KB EEPROM |
| `K6` | `LOSEHU133H` | 泉盛 UV-K6 扩容版，≥ 2 Mbit（本机 512 KB）EEPROM，已有 H 版字库与拼音数据 |

**两个版本必须独立编译、独立测试、独立刷入，严禁混用。** 未对其他硬件平台或 HS 版进行验证。

## 本地构建与测试

```sh
python -m pip install -r requirements.txt
python build.py both   # 也可单独传 K5 或 K6
```

`build.py` 会自动检测本地 `.tools/` 目录中的 `xpack-arm-none-eabi-gcc`、`make` 与 `deps*`（若无则使用系统 `PATH`），并显式固定所有 Makefile 特性开关防止环境变量泄漏。每次构建完成后自动检查：

- Flash 大小 ≤ 61,440 字节（`0xF000`）
- 复位向量、`SP` 8 字节对齐与 CRC-16/XMODEM
- `LOSEHU133\0` / `LOSEHU133H\0` 互斥标识
- 全量 ARM Unicorn 回归测试（`firmware/test_fm.py`）

产物仅输出到本地 `dist/` 目录（已加入 `.gitignore`）。请勿使用上游 Makefile 的 `all` 或 `flash` 目标。

## 文档索引

- [CHANGELOG.md](CHANGELOG.md)：版本变更记录
- [docs/architecture.md](docs/architecture.md)：状态机、时钟节拍与双机型架构
- [docs/testing.md](docs/testing.md)：Unicorn 模拟覆盖范围与真机验收清单
- [docs/recovery.md](docs/recovery.md)：备份、刷机注意事项与恢复指南
- [docs/power-management.md](docs/power-management.md)：F4HWN `SetOff` 对比与 T2.0 低功耗实现说明

## 安全边界

- 不修改 Bootloader、发射功率、频率限制或射频校准参数。
- 不改变现有 EEPROM 数据布局，不覆盖信道、字库或开机画面。
- 不自动连接或刷入设备；不包含个人信道与校准数据。
- 遵循 [Apache 2.0](LICENSE) 及第三方组件原始许可证。
