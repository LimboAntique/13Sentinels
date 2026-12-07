"""Create the Asian v0 touch APK and data pack with only Simplified Chinese text."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile


EXCLUDED = {Path("RomFS/ROBO_KO.CPK"), Path("RomFS/ROBO_TW.CPK")}
MANIFEST = "nx2a-data.json"
METADATA = {Path(name) for name in (MANIFEST, "env.txt", "settings.txt")}
FONT = "font/ui.bin"


def prepare_data(source, target, datapack):
    manifest = datapack.read_manifest(source)
    expected = {
        "title_id": "01008D7016438000",
        "version": "v0",
        "language": "zh-Hans",
        "package": "org.nx2a.thirteensentinelsasia.touchtest",
    }
    if not manifest or any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError("expected the Asian v0 Simplified Chinese touch data pack")
    env = (source / "env.txt").read_text(encoding="utf-8").splitlines()
    if [line for line in env if line.startswith("DM_LANG=")] != ["DM_LANG=zh-Hans"]:
        raise ValueError("env.txt must select only zh-Hans")
    if not (source / "RomFS/ROBO_CN.CPK").is_file():
        raise ValueError("Simplified Chinese archive is missing")

    files, size = 0, 0
    for src in sorted(source.rglob("*")):
        relative = src.relative_to(source)
        if not src.is_file() or relative in EXCLUDED or relative == Path(MANIFEST):
            continue
        datapack.link_or_copy(src, target / relative)
        if relative not in METADATA:
            files += 1
            size += src.stat().st_size
    manifest.update(files=files, bytes=size)
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def subset_font(apk, android, pixel_font):
    with ZipFile(apk) as archive:
        font = pixel_font.unpack(archive.read(f"assets/{FONT}"))
    # The game draws its own fonts. This pack only draws Android overlay labels.
    overlay = "".join(
        (android / name).read_text(encoding="utf-8")
        for name in ("screen_tap.h", "gfx_vk_present.c")
    )
    chars = set(re.findall(r'[^\x00-\x7f]', "".join(re.findall(r'"[^"\n]*"', overlay))))
    required = {ord(char) for char in chars}
    if missing := required - font.keys():
        raise ValueError(f"missing overlay glyphs: {''.join(map(chr, sorted(missing)))}")
    kept = {
        cp: glyph for cp, glyph in font.items()
        if cp < 256 or cp == 0xFFFD or cp in required
    }
    return pixel_font.pack(kept)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runtime", "apk", "data", "key", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("output must be a new directory")
    output.parent.mkdir(parents=True, exist_ok=True)

    dm = args.runtime.resolve() / "nxnative/dm"
    sys.path[:0] = [str(args.runtime.resolve()), str(dm / "tools")]
    from porter import datapack
    import make_pixel_font

    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "package"
        staging.mkdir()
        prepare_data(args.data, staging / args.data.name, datapack)
        font_path = Path(temp) / "ui.bin"
        font_path.write_bytes(subset_font(args.apk, dm / "android", make_pixel_font))
        subprocess.run([
            sys.executable, str(dm / "android/apk/apkdriver.py"),
            str(args.apk), str(staging / args.apk.name), str(args.key),
            "--asset", f"{FONT}={font_path}",
        ], check=True)
        staging.rename(output)


if __name__ == "__main__":
    main()
