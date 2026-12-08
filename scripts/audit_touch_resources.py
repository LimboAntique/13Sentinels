"""Inventory input hints and menu resources in a local Simplified Chinese CPK."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import struct

from patch_attack_tutorial import REPLACEMENTS, cpk


PICTOGRAM = re.compile(r"@#\((\d+)\)")
CONTROL_WORD = re.compile(
    r"\b(?:press any button|press start)\b|"
    r"(?:按下?|长按|轻按|松开|同时按|使用|用)\s*(?:D-Pad|[A-Z]{1,2})(?=\s*(?:键|按钮|摇杆|键来))|"
    r"(?:任意|手柄|确认|取消|方向|肩|面)按?键|左摇杆|右摇杆",
    re.IGNORECASE,
)
MENU_TEXT = re.compile(r"菜单|返回|选择|切换|设置|确定|出击|存档|读档|说明书|装备|解锁|强化|探明篇|追想篇|崩坏篇")
MENU_FILES = {
    "Branch.fms", "CloudThink.fms", "HistoryList.fms", "MetaSkillName.fms",
    "MysteryList.fms", "SavePlaceList.fms", "SysMsg.fms", "WeaponName.fms",
}
CHOICE_DELIMITER = "\n＞"  # SelectDialog uses this separator for the title and each row.
MANUAL_PAGE = re.compile(r"Manual/Manual(\d+)\.ftx", re.IGNORECASE)
GUI_NAME = re.compile(rb"[A-Z][A-Z0-9_]{3,}")
GUI_CONTROL = re.compile(
    rb"BUTTON|KEY_HELP|MENU|HELP|TARGET|CANCEL|CURSOR|CLOUD_UNREAD|"
    rb"VICTORY|DEFEAT|RESULT|SORTIE|CUSTOM|WEAPON|PILOT|FORMATION|"
    rb"^TEAM_(?:ICON_(?:STAY|UP|DOWN)|READY_(?:ON|OFF|SELECTED)|GO_(?:ON|OFF))$"
)


def fms_records(data):
    """Yield original string-pool ordinals, used by the Asian v0 patcher."""
    magic, size, header_size, _, _, count, *_ = struct.unpack_from("<4s7I", data)
    start = header_size + 8 * count
    end = header_size + size
    if magic != b"FMSB" or not 32 <= header_size <= start <= end or data[end:end+4] != b"FEOC":
        raise ValueError("unexpected FMS header or footer")
    for index, raw in enumerate(data[start:end].split(b"\0")):
        if raw:
            yield index, raw.decode("utf-8")



def gui_control_regions(entry, data):
    """Decode named FMBS rectangles without mistaking float bytes for name prefixes."""
    if not data.startswith(b"FMBS"):
        return []
    candidates = []
    for offset in range(24, len(data)-23, 4):
        label, separator, padding = data[offset:offset+24].partition(b"\0")
        if not separator or any(padding) or not GUI_NAME.fullmatch(label):
            continue
        left, top, right, bottom = struct.unpack_from("<4f", data, offset-16)
        # The values are local edges. A rectangle can lie entirely left of or
        # above its origin, as happens in several native HUD compositions.
        if not (-8192 < left < right < 8192 and -8192 < top < bottom < 8192):
            continue
        candidates.append((offset, label, [left, top, right, bottom]))
    if not candidates:
        return []
    # Names are at byte 24 of a fixed 48-byte record in these FMBS files.
    alignments = Counter(offset % 48 for offset, _, _ in candidates)
    (alignment, _), = alignments.most_common(1)
    return [
        {"entry": entry, "offset": offset, "name": label.decode("ascii"), "local_rect": rect}
        for offset, label, rect in candidates
        if offset % 48 == alignment and GUI_CONTROL.search(label)
    ]

def audit(source):
    entries = cpk.files(source)
    hints, menu_files, manual, unknown, script_choices = [], [], [], [], []
    types = Counter()
    gui_families = defaultdict(list)
    gui_symbols = []
    for entry in entries:
        name = entry[0]
        ext = Path(name).suffix.lower()
        types[ext] += 1
        if name.startswith(("GUI/", "OTM/GUI/")):
            gui_families[Path(name).stem].append(name)
        if match := MANUAL_PAGE.fullmatch(name):
            manual.append({"entry": name, "index": int(match[1])})
        if name.startswith("GUI/") and ext == ".mbs":
            gui_symbols.extend(gui_control_regions(name, cpk.read(source, entry)))
        if ext != ".fms":
            continue
        try:
            strings = list(fms_records(cpk.read(source, entry)))
        except (UnicodeDecodeError, struct.error, ValueError) as error:
            unknown.append({"entry": name, "error": str(error)})
            continue
        labels = 0
        for index, value in strings:
            if CHOICE_DELIMITER in value:
                heading, *options = value.split(CHOICE_DELIMITER)
                script_choices.append({
                    "entry": name, "record": index, "heading": heading, "options": options,
                })
            if Path(name).name in MENU_FILES and MENU_TEXT.search(value):
                labels += 1
            icons = list(map(int, PICTOGRAM.findall(value)))
            words = [match[0] for match in CONTROL_WORD.finditer(value)]
            if not icons and not words:
                continue
            reviewed = REPLACEMENTS.get(name, {}).get(index, ())
            result = value
            applied = []
            for original, replacement in reviewed:
                if result.count(original) == 1:
                    result = result.replace(original, replacement, 1)
                    applied.append(replacement)
            remaining = list(map(int, PICTOGRAM.findall(result)))
            # Keep intentional controller terminology in the inventory. For a
            # touch review, ignore only text matched by an explicit rewrite.
            unreviewed = result
            for _, replacement in reviewed:
                if unreviewed.count(replacement) == 1:
                    unreviewed = unreviewed.replace(replacement, " ", 1)
            remaining_words = [match[0] for match in CONTROL_WORD.finditer(unreviewed)]
            hints.append({
                "entry": name, "record": index, "icons": icons, "control_words": words,
                "reviewed_replacements": applied, "remaining_icons": remaining,
                "remaining_control_words": remaining_words,
                "original": value,
            })
        if labels:
            menu_files.append({"entry": name, "strings": len(strings), "candidate_labels": labels})
    return {
        "archive_entries": len(entries),
        "file_types": dict(sorted(types.items())),
        "hints": hints,
        "menu_text_tables": menu_files,
        "script_choices": script_choices,
        "gui_control_symbols": gui_symbols,
        "gui_resource_families": {
            stem: sorted(paths) for stem, paths in sorted(gui_families.items())
            if len(paths) > 1 and not re.fullmatch(r"Mystery\d+", stem)
        },
        "manual_pages": sorted(manual, key=lambda page: page["index"]),
        "unread_fms": unknown,
    }



def native_ui_names(main):
    """Read the Asia v0 UI-manager names from the relocated MOD0 table."""
    image = main.read_bytes()
    mod0 = struct.unpack_from("<I", image, 4)[0]
    if image[mod0:mod0+4] != b"MOD0":
        raise ValueError("expected a relocated main module with a MOD0 header")
    dynamic = struct.unpack_from("<I", image, mod0+4)[0] + mod0
    fields = {}
    for tag, value in struct.iter_unpack("<QQ", image[dynamic:dynamic+0x1000]):
        if not tag:
            break
        fields[tag] = value
    start, size = fields[7], fields[8]
    if fields[9] != 24 or start + size > len(image):
        raise ValueError("unexpected relocation table")
    table, count = 0x10CD9F0, 39
    names = {}
    for offset, _, target in struct.iter_unpack("<QQq", image[start:start+size]):
        if table <= offset < table + 8 * count and 0 < target < len(image):
            end = image.index(0, target, min(len(image), target + 96))
            names[(offset-table)//8] = image[target:end].decode("ascii")
    if len(names) != count or any(names.get(i) != name for i, name in
                                  {0: "Serif", 5: "Log", 11: "PauseMenu", 14: "SelectDialog",
                                   20: "Title", 21: "SaveLoad", 24: "Manual"}.items()):
        raise ValueError("native UI table does not match Asia v0")
    # The native constructor dispatch uses the same UI type as the name table.
    # Keep the entry address with each name so the update and input handlers can
    # be traced from the constructor without matching a screenshot.
    factory_base, factory_table = 0x27A9D4, 0xE161D6
    if struct.unpack_from("<2I", image, 0x27A9C0) != (0x7868792B, 0x8B0B094A):
        raise ValueError("native UI factory does not match Asia v0")
    branch_offsets = struct.unpack_from(f"<{count}H", image, factory_table)
    return [
        {"type": i, "name": names[i], "factory_entry": hex(factory_base + 4 * branch_offsets[i])}
        for i in range(count)
    ]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path, help="Local JSON output (place it under .m0)")
    parser.add_argument("--main", type=Path, help="Optional locally unpacked Asia v0 main.patched.bin")
    args = parser.parse_args()
    report = audit(args.source)
    if args.main:
        report["native_ui_types"] = native_ui_names(args.main)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    hints = report["hints"]
    print(f"{report['archive_entries']} archive entries, {len(hints)} input-hint candidates, "
          f"{len(report['menu_text_tables'])} menu text tables, {len(report['manual_pages'])} manual textures")
    pending = sum(bool(row["remaining_icons"] or row["remaining_control_words"]) for row in hints)
    print(f"Unreviewed control text records: {pending}")
    print(f"Script choice records: {len(report['script_choices'])}")
    print(f"Decoded named GUI control rectangles: {len(report['gui_control_symbols'])}")
    if args.main:
        print(f"Native UI types: {len(report['native_ui_types'])}")
    print("Icon IDs:", dict(sorted(Counter(icon for row in hints for icon in row["icons"]).items())))
    if report["unread_fms"]:
        print(f"Unread FMS entries: {len(report['unread_fms'])}")


if __name__ == "__main__":
    main()
