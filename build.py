"""Build and emulate a K5 or K6 test image. Never opens a serial port."""
from pathlib import Path
import argparse
import hashlib
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
VERSION = "T2.2"
FLASH_LIMIT = 60 * 1024  # 61440 bytes (0xF000)
FLASH_RESERVE = 512  # Minimum unused Flash in the raw image, before packing.


def make_env():
    env = os.environ.copy()
    tools = ROOT / ".tools"
    if tools.is_dir():
        extra_paths = [
            str(p)
            for pattern in ("xpack-arm-none-eabi-gcc-*/bin", "xpack-windows-build-tools-*/bin")
            for p in sorted(tools.glob(pattern))
            if p.is_dir()
        ]
        if extra_paths:
            env["PATH"] = os.pathsep.join(extra_paths + [env.get("PATH", "")])
        deps = [str(p) for p in sorted(tools.glob("deps*")) if p.is_dir()]
        if deps:
            prev = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = os.pathsep.join(deps + ([prev] if prev else []))
    return env


def run(env, *args):
    exe = shutil.which(args[0], path=env.get("PATH")) or args[0]
    subprocess.run((exe, *args[1:]), cwd=ROOT / "firmware", env=env, check=True)


def build(model, env):
    version, chinese, pinyin = {"K5": ("133", 0, 0), "K6": ("133H", 4, 1)}[model]
    if not __debug__ or sys.flags.optimize:
        raise SystemExit("Enable Python assertions for validation")
    if os.environ.get("PYTHONOPTIMIZE"):
        raise SystemExit("Unset PYTHONOPTIMIZE")

    run(
        env,
        "make", "-B", "-j4", "firmware",
        f"ENABLE_CHINESE_FULL={chinese}",
        f"ENABLE_PINYIN={pinyin}",
        "ENABLE_ENGLISH=0",
        "ENABLE_4732=0",
        "ENABLE_BOOTLOADER=0",
        "ENABLE_SPECTRUM=1",
        "ENABLE_FMRADIO=1",
        "AUTHOR_STRING=LOSEHU",
        "VERSION_STRING=0.13.3",
    )
    run(env, "arm-none-eabi-objcopy", "-O", "binary", "firmware", "firmware.bin")
    run(env, "arm-none-eabi-size", "firmware")

    fw_bin = (ROOT / "firmware/firmware.bin").read_bytes()
    if len(fw_bin) > FLASH_LIMIT:
        raise SystemExit(f"{model} firmware.bin exceeds {FLASH_LIMIT} bytes: {len(fw_bin)}")
    if FLASH_LIMIT - len(fw_bin) < FLASH_RESERVE:
        raise SystemExit(f"{model} only {FLASH_LIMIT - len(fw_bin)} B free, need {FLASH_RESERVE} B reserve")
    if len(fw_bin) < 0x2000:
        raise SystemExit(f"{model} firmware.bin unexpectedly small: {len(fw_bin)}")

    run(env, sys.executable, "fw-pack.py", "firmware.bin", "LOSEHU", "packed.bin")
    run(env, sys.executable, "test_fm.py")

    if ("LOSEHU" + version + "\0").encode() not in fw_bin:
        raise SystemExit("Unexpected firmware variant")

    data = (ROOT / "firmware/packed.bin").read_bytes()
    dest = ROOT / "dist" / f"{model}-{version}-FM-Sleep-{VERSION}.bin"
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(data)
    print(f"{dest.name} ({len(fw_bin)}/{FLASH_LIMIT} B, free {FLASH_LIMIT - len(fw_bin)} B) {hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=["K5", "K6", "both"])
    choice = parser.parse_args().model
    env = make_env()
    for device in (["K5", "K6"] if choice == "both" else [choice]):
        build(device, env)
