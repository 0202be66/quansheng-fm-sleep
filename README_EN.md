<div align="center">

# Quansheng FM Sleep

**FM Broadcast Sleep Timer & Timed Deep Sleep Firmware for Quansheng UV-K5 / UV-K6**

[简体中文](README.md) | **English**

[![Build and Emulate](https://github.com/0202be66/quansheng-fm-sleep/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/0202be66/quansheng-fm-sleep/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-T2.2%20Testing-orange.svg)](CHANGELOG.md)
[![Targets](https://img.shields.io/badge/targets-UV--K5%20133%20%7C%20UV--K6%20133H-blue.svg)](#build-targets)
[![License](https://img.shields.io/badge/license-Apache%202.0-green.svg)](LICENSE)

[Usage](#usage) · [Mode Comparison](#mode-comparison) · [Bug Fixes](#bug-fixes-included) · [Build Targets](#build-targets) · [Local Build](#local-build--test) · [Documentation](#documentation) · [Acknowledgements](#acknowledgements)

</div>

---

Built on top of [LOSEHU 0.13.3](https://github.com/losehu/uv-k5-firmware-custom/tree/0.13.3) Chinese standard (`LOSEHU133`) and expanded `H` (`LOSEHU133H`) editions. Adds an accurate bedtime FM broadcast sleep timer and optional low-power shutdown without touching the bootloader, EEPROM layout, RF calibration, or TX limits.

> [!WARNING]
> **`T2.0` is currently in testing.** Both build targets have passed ARM Unicorn function emulation and peripheral shutdown sequence verification; **UV-K6 (`LOSEHU133H`) has passed initial 15-minute Mode B rough hardware testing** (quiet dark shutdown, normal cold boot via mechanical power knob OFF→ON, channels/fonts/TX-RX intact). **UV-K5 hardware testing, 120-minute timing drift, static sleep current draw, and extended edge cases are still pending.** Source, tests, and docs live in this repo; test binaries are published under [Pre-release](https://github.com/0202be66/quansheng-fm-sleep/releases/tag/T2.0-test1).

---

## Usage

Enter **FM radio mode**, stop scanning, exit frequency input, and unlock the keypad:

| Action | Trigger | Behavior | Display | Beep |
| --- | --- | --- | --- | --- |
| **Cycle sleep duration** | Hold **`8`** (~400 ms) | `15 → 30 → 60 → 90 → 120 min → OFF` | `STBY 120m` (default) | Confirm tone |
| **Toggle end-of-timer mode** | While armed, hold **`9`** (~400 ms) | Switch between **Mode A (Standby)** and **Mode B (Deep Sleep)** | `STBY 120m` ↔ `SLEEP 120m` | Single (A) / Double (B) |
| **Normal digit entry** | Short-press **`8`** / **`9`** | Enters digits normally (e.g. `088.1`, `099.5`, `108.0`) | Frequency input | Normal beep |
| **Function combos** | **`F + 8`** / **`F + 9`** (tap or hold) | Ignored by the sleep timer and mode toggle | — | Error beep |

### Key Safeguards

- **Drift-free tick tracking**: Uses unsigned elapsed differences of the 10 ms `gGlobalSysTickCounter` (wraparound-safe), eliminating lost 500 ms ticks during blocking operations. Remaining minutes round up.
- **Volatile session state**: Duration and Mode A/B live in RAM only — **zero EEPROM writes**. Changing duration keeps the current A/B mode; cancelling to OFF, exiting FM manually, or rebooting clears the timer and resets to Mode A.
- **Deferred exit & anti-stall**: Expiry waits while RX/TX, PTT debounce, keypresses, serial programming, or auto-scan are active. Locked manual scan (`M-SCAN` with station found) may exit cleanly. Abandoned input/save/delete prompts are discarded after **30 seconds** idle once expired — **never auto-confirmed**.

---

## Mode Comparison

| Feature | Mode A (Default — Standby) | Mode B (T2.0 — Deep Sleep) |
| --- | --- | --- |
| **Header display** | `STBY 120m` | `SLEEP 120m` (inverted pill) |
| **FM / BK1080** | Muted & powered down | Muted & powered down |
| **Audio PA** | Disabled | Disabled (with 10 ms settle delay) |
| **BK4819** | Restored to RX standby | Registers quiesced + `BK4819_Sleep()` |
| **LCD / Backlight / Flashlight** | Returns to main screen | Backlight & flashlight off, ST7565 sleep (`0xAE → 0xA5 → 0x28`) |
| **MCU & Clocks** | Running normally | IRQs, SysTick, ADC & peripheral clocks off, `__WFI()` loop |
| **Recovery** | Normal operation / incoming RX | **Cycle the mechanical power knob OFF → ON** |
| **Best for** | Listening to FM while staying reachable on radio | Bedtime FM with full quiet shutdown |

> [!IMPORTANT]
> In **Mode A**, the radio **remains powered on** and incoming transmissions may still play audio. In **Mode B**, software voltage monitoring stops once halted; switch the mechanical power knob off for full disconnection or long-term storage.

---

## Bug Fixes Included

During the code audit alongside sleep-timer development, the following confirmed bugs were fixed and covered by ARM Unicorn regression tests:

### Upstream LOSEHU 0.13.3 Fixes
- **`108.0 MHz` out-of-bounds read & MR preset skip**: Fixed `BK1080_SetFrequency(1080)` using strict `< upper` (which read past the band table and corrupted `SEEK_THRESHOLD`) and updated `FM_CheckValidChannel()` to accept `108.0 MHz`.
- **FM 20-channel out-of-bounds write (`gFM_Channels[20]`)**: Reset `gFM_ChannelPosition` after auto-scan finishes and added bounds checks for `gFM_ChannelPosition`, `FM_SelectedChannel`, and `gInputBoxIndex`.
- **Accidental channel deletion via `KEY_3`**: Blocked long-press `3` (VFO↔MR toggle) while input, save/delete prompts, or scanning are active, preventing the wrong channel from being deleted behind a stale `SAVE?` prompt.
- **Critical low-battery shutdown leaving FM & backlight on**: Called `FM_TurnOff()` and unconditionally turned off the backlight before entering `gReducedService`.
- **Latched `gLowBattery` flag**: Cleared `gLowBattery` when voltage jumps directly above level 2 (skipping level 2).
- **FM exit pop & beep unmute order**: Enabled `DMUTE` (`0x4241`) during BK1080 power-down and fixed `AUDIO_PlayBeep()` to unmute BK1080 only when `gEnableSpeaker` is set and before enabling the audio PA.

### Sleep Timer Reliability Fixes (since T1.2)
- **Eliminated 500 ms tick loss & drift**: Switched to unsigned elapsed differences of the 10 ms `gGlobalSysTickCounter` (wraparound-safe) so blocking beeps/serial traffic never slow down the countdown.
- **Eliminated permanent stall states**: Fixed side-key tweaks (e.g., default `SIDE2` width / `SIDE1` `D_DCD`), brief `FUNCTION_INCOMING` interrupting the 5 s restore window, locked `M-SCAN` stations, and abandoned input/save/delete prompts from stalling the timer at `1m` forever.
- **Complete exit guards**: Added checks for PTT debounce, pending TX, serial config, FM restore countdown, and `gReducedService` before expiring.

---

## Build Targets

| Argument | Firmware Marker | Hardware & EEPROM Requirement |
| --- | --- | --- |
| `K5` | `LOSEHU133` | Quansheng UV-K5 standard, stock **8 KB** EEPROM |
| `K6` | `LOSEHU133H` | Quansheng UV-K6 expanded, **≥ 2 Mbit (512 KB tested)** EEPROM with H font & pinyin data |

> [!CAUTION]
> **Build, test, and flash each target separately — never mix them.** Flashing `K6` (`LOSEHU133H`) onto an 8 KB EEPROM K5 will wrap high addresses and corrupt settings/calibration. Other hardware variants and `HS` builds are not supported.

---

## Local Build & Test

```sh
python -m pip install -r requirements.txt
python build.py both   # or pass K5 / K6 individually
```

`build.py` automatically detects a local `.tools/` directory (`xpack-arm-none-eabi-gcc`, `make`, and `deps*`) if present, otherwise falls back to system `PATH`, and explicitly pins Makefile flags to prevent environment leakage. Every build checks:

1. **Flash budget**: `firmware.bin` strictly within `0x2000..0xF000` (≤ 61,440 bytes)
2. **Image integrity**: Reset vector, 8-byte aligned `SP`, and CRC-16/XMODEM
3. **Mutually exclusive marker**: `LOSEHU133\0` or `LOSEHU133H\0`
4. **Full ARM Unicorn regression suite** ([firmware/test_fm.py](firmware/test_fm.py))

> [!TIP]
> Outputs are written locally to `dist/` (gitignored). The build script never opens a serial port or flashes a radio. Do not run upstream Makefile `all` or `flash` targets.

---

## Documentation

The detailed engineering notes below are currently maintained in Chinese:

| Document | Summary |
| --- | --- |
| [CHANGELOG.md](CHANGELOG.md) | Release & development history (T1 → T1.1 → T1.2 → T2.0) |
| [docs/architecture.md](docs/architecture.md) | State machine, 10 ms SysTick timing, and dual-target architecture |
| [docs/testing.md](docs/testing.md) | ARM Unicorn emulation coverage & real-hardware checklist |
| [docs/recovery.md](docs/recovery.md) | Backups, bootloader flashing, and recovery guide |
| [docs/power-management.md](docs/power-management.md) | F4HWN `SetOff` comparison & T2.0 shutdown sequence |

---

## Safety Boundaries

- **Does not modify** the bootloader, TX power, frequency limits, or RF calibration.
- **Does not alter** EEPROM layout, channels, fonts, or boot logo.
- **Does not auto-flash** any radio and **does not upload** personal channels, calibration dumps, or compiled binaries.
- **Clearly separates** ARM Unicorn emulation results from real-hardware verification.

---

## Acknowledgements

Huge thanks to everyone who built and shared the Quansheng UV-K5 / UV-K6 open-source ecosystem — this project would not exist without your work:

- **[Dual Tachyon](https://github.com/DualTachyon/uv-k5-firmware)** — Creator of the original open-source UV-K5 firmware and hardware reverse engineering that opened the door for the entire community.
- **[LOSEHU (`losehu`, v0.13.3)](https://github.com/losehu/uv-k5-firmware-custom/tree/0.13.3)** — Upstream firmware powering both the Chinese standard and expanded H editions, including font and pinyin input support.
- **[F4HWN (Armel)](https://github.com/armel/uv-k5-firmware-custom)** — Inspiring open-source engineering practices; the `SetOff` power-saving approach and low-battery handling were valuable references for T2.0.
- **[egzumer](https://github.com/egzumer/uv-k5-firmware-custom) & the broader UV-K5 / UV-K6 open-source community** — For DP32G030 BSP definitions, BK1080 / BK4819 / ST7565 driver knowledge, FM/spectrum enhancements, and documentation.
- **Open-source toolchain & emulation projects**: **Arm GNU Toolchain** / **xPack**, **GNU Make**, **[Unicorn Engine](https://www.unicorn-engine.org/)**, **crcmod**, and **GitHub Actions** for enabling reproducible builds and instruction-level regression tests.
- **Amateur radio (HAM) & broadcast radio enthusiasts everywhere** — For the spirit of open sharing, testing, and constructive feedback.

Licensed under [Apache 2.0](LICENSE). All upstream and third-party notices and licenses are preserved.
