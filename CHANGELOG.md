# 更新记录

[简体中文 README](README.md) · [English README](README_EN.md) · [架构说明](docs/architecture.md) · [测试方案](docs/testing.md) · [刷机恢复](docs/recovery.md) · [功耗管理](docs/power-management.md)

---

## T2.2（`dev/fm-sleep` / `main`：写频协议合并加固与 FM 预设保护，待真机验证）

### UART / CPS 写频协议合并与兼容性修复
- 合并 K6 `0x0538` 与标准 `CMD_051D` 写入路径，支持任意长度与非对齐写入（按 8 字节页边界拆分），保留 K5 `8 KB` / K6 `512 KB` 地址上限保护。
- 修复 `UART_IsCommandAvailable()` DMA 环形缓冲回绕拷贝与清零逻辑，仅清除已消费帧，不破坏队列中的下一帧；拦截 `< 4 B` 短帧，防止 `0` 字节帧（CRC=0）重放上一条 `UART_Command.Header.ID`。
- 加固 `CMD_051B` / `0x052B` 读取路径：先校验帧长（`12` / `14` B），再校验 `Size` 位于 `1..128` 与 EEPROM 地址上限，消除 128 B 栈溢出与 0 字节 I2C 越界读风险。
- `CMD_051D` 改用 `uartFrameSize < sizeof(*pCmd) + left` 拒绝截断帧的同时兼容带尾部填充字节的写频软件（CPS）。
- 移除 `CMD_051B`/`CMD_051D` 的 `noinline` 以恢复 LTO 公共代码合并（改在 `UART_HandleCommand` 标记 `noinline` 供仿真测试真实分发）。
- `EEPROM_WriteBuffer()` 将 `SYSTEM_DelayMs(10)` 移入实际写入分支：内容未变化时跳过 10 ms 等待（128 B 写频包最高减少 160 ms 阻塞），同时保持 `EEPROM_ReadBuffer()` 原有中断行为避免长时间屏蔽 SysTick。

### FM 预设保护
- 自动搜台先把结果暂存到 RAM（`40 B` 静态 `.bss`）。中途取消或未搜到电台时保留原有预设；搜完整个频段且有结果或搜满 20 台时替换整组预设，未填满的位置清空。
- 输入信道号期间按 `MENU` 不再确认保存；输入 `00` 或 `21–99` 后取消本次保存，防止覆盖上次选中的信道。
- 删除确认期间锁定目标信道，方向键不再切换电台；输入数字、确认保存或删除期间，星号键不会启动搜台。

### 构建与验证
构建脚本在打包前强制要求原始固件至少保留 **512 B** Flash 冗余。两轮独立全量构建与 ARM Unicorn 回归测试 SHA256 完全一致（覆盖 `UART_HandleCommand` 真实分发、任意长度/非对齐/填充写、读越界拒绝、DMA 环形回绕与 0 字节短帧拦截、FM 预设保护、滑动刻度盘、T2.0 深度休眠与 T1.2 全量回归）：

| 构建目标 | Flash 占用 / 上限 | 剩余 | 打包大小 | 本地刷机包 SHA-256 |
| --- | ---: | ---: | ---: | --- |
| K5 · `LOSEHU133` | 60,748 / 61,440 B | **692 B** | 60,766 B | `ab6ba94710238048860da60f97fcc6e3e0b7c368a596fd5ee04a5721b72392d3` |
| K6 · `LOSEHU133H` | 60,920 / 61,440 B | **520 B** | 60,938 B | `756ed2c7ec2afb4e177ae69e2fb4f2db721fa6d76e53ecf118e8f5afc82fbc6f` |

---

## T2.1 测试版 · 2027-01-02 · 滑动刻度盘界面

### 界面与 CI 优化
- **新版 FM 滑动刻度盘界面**（提交 `8f7fe84`）：
  - 固定中央倒三角指针，刻度随调台平滑滑动（每调整 `0.1 MHz` 移动 1 像素）。
  - 简化信道显示、去除重复信息，优化大号频率与 `MHz` 单位排版，合并定时状态显示。
- **GitHub Actions CI 工具链统一**：固定使用 **xPack ARM GCC 13.3.1-1.1**（修复 GCC 14.2.1 导致 K5 超出 Flash 220 字节的问题）并增加下载完整性校验，本地与云端构建 SHA256 完全一致。
- **测试增强**：新增刻度滑动、频段边界、保存与删除界面 Unicorn 像素级测试。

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
