"""Build a full, *blank-board only* image. Never opens the serial port or flashes a device."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

VERSION = "0.4.1"


def merge(build, folder):
    args = json.loads((build / "flasher_args.json").read_text(encoding="utf-8"))
    chip = args["extra_esptool_args"]["chip"]
    if chip not in ("esp32s3","esp32c3","esp32c6","esp32c5"):
        raise ValueError("Unexpected build target")
    project = json.loads((build / "project_description.json").read_text(encoding="utf-8"))
    # ESP-IDF 应用描述位于首段开头。避免旧版产物被标为支持蓝牙的新固件。
    header = (build / "lightsmart_signal.bin").read_bytes()[:112]
    if (project["target"] != chip or project["project_name"] != "lightsmart_signal"
            or project["project_version"] != VERSION or header[32:36] != bytes.fromhex("3254cdab")
            or header[48:80].rstrip(b"\0") != VERSION.encode()
            or header[80:112].rstrip(b"\0") != b"lightsmart_signal"):
        raise ValueError("Unexpected Signal firmware or version")
    files = {int(offset, 16): name for offset, name in args["flash_files"].items()}
    expected = {0x2000 if chip=="esp32c5" else 0:"bootloader/bootloader.bin",
                0x8000:"partition_table/partition-table.bin", 0x10000:"lightsmart_signal.bin"}
    if files != expected or args["flash_settings"] != dict(flash_mode="dio", flash_size="4MB", flash_freq="80m"):
        raise ValueError("Unexpected flash layout")
    folder.mkdir(exist_ok=True, parents=True)
    dest = (folder / f"LightSmart_Signal_{VERSION}_{chip}_full.bin").resolve()
    cmd = [sys.executable,"-m","esptool","--chip",chip,"merge_bin","-o",str(dest)]
    for address, name in sorted(files.items()):
        cmd.extend([hex(address),name])
    subprocess.run(cmd, cwd=build, check=True)
    image = dest.read_bytes()
    pos = 0
    for address, name in sorted(files.items()):
        data = (build / name).read_bytes()
        if address < pos or any(v != 0xff for v in image[pos:address]) or image[address:address+len(data)] != data:
            raise ValueError("Merged image mismatch at "+hex(address))
        pos = address+len(data)
    if len(image) != pos or pos > 4*1024*1024:
        raise ValueError("Unexpected full image size")
    print(chip, len(image), "bytes, SHA256", hashlib.sha256(image).hexdigest())


if __name__ == "__main__":
    merge(Path(sys.argv[1]), Path(sys.argv[2]))
