"""Build and emulate a K5 or K6 test image. Never opens a serial port."""
from pathlib import Path
import hashlib
import argparse
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
VERSION = "T1.2"
def run(*args):
    subprocess.run(args, cwd=ROOT / "firmware", check=True)

def build(model):
    version, chinese, pinyin = {"K5": ("133", 0, 0), "K6": ("133H", 4, 1)}[model]
    if not __debug__ or sys.flags.optimize:
        raise SystemExit("Enable Python assertions for validation")
    import os
    if os.environ.get("PYTHONOPTIMIZE"):
        raise SystemExit("Unset PYTHONOPTIMIZE")
    run("make", "-B", "-j4", "firmware", f"ENABLE_CHINESE_FULL={chinese}", f"ENABLE_PINYIN={pinyin}",
        "ENABLE_SPECTRUM=1", "ENABLE_FMRADIO=1", "VERSION_STRING=0.13.3")
    run("arm-none-eabi-objcopy", "-O", "binary", "firmware", "firmware.bin")
    run("arm-none-eabi-size", "firmware")
    run(sys.executable, "fw-pack.py", "firmware.bin", "LOSEHU", "packed.bin")
    run(sys.executable, "test_fm.py")
    if ("LOSEHU" + version + "\0").encode() not in (ROOT/"firmware/firmware.bin").read_bytes():
        raise SystemExit("Unexpected firmware variant")
    data = (ROOT/"firmware/packed.bin").read_bytes()
    dest = ROOT / "dist" / f"{model}-{version}-FM-Sleep-{VERSION}.bin"
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(data)
    print(dest.name, hashlib.sha256(data).hexdigest())

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=["K5", "K6", "both"])
    choice = parser.parse_args().model
    for device in (["K5", "K6"] if choice == "both" else [choice]):
        build(device)
