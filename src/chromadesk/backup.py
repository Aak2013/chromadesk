"""chromadesk.backup -- save the desktop layout to JSON and put it back.

A backup is the read-only snapshot from move.snapshot() written to disk: every
icon's path (or display name for virtual items), its pixel position, the grid
spacing and the folder flags. Restoring puts each icon back at its recorded
point with the same SelectAndPositionItems call move() uses, so Explorer needs
no restart and files on disk are never touched.

    python -m chromadesk.backup save [out.json]
    python -m chromadesk.backup restore [in.json] [--dry-run]
    python -m chromadesk.backup list

`save` defaults to %LOCALAPPDATA%\\chromadesk\\backups\\layout-<time>.json;
`restore` defaults to the newest backup there.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import chromadesk as cd
from chromadesk import _com, move
from chromadesk._com import com_method, owned_com_pointer

FORMAT_VERSION = 1


def backup_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / "chromadesk" / "backups"


def default_path() -> Path:
    return backup_dir() / time.strftime("layout-%Y%m%d-%H%M%S.json")


def _item_key(path: str, name: str) -> str:
    """Match key shared by backup and restore: normalised path, or name."""
    return move._key(path) if path else "display:" + name


def encode(snapshot: move.DesktopSnapshot) -> dict:
    """Snapshot -> JSON-ready dict (stable shape, versioned)."""
    return {
        "version": FORMAT_VERSION,
        "saved": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "spacing": list(snapshot.spacing),
        "flags": snapshot.flags,
        "items": [
            {
                "path": item.path,
                "name": item.name,
                "position": list(item.position),
            }
            for item in snapshot.items
        ],
    }


def decode(data: dict) -> dict[str, tuple[int, int]]:
    """Backup dict -> {match key: (x, y)}."""
    if data.get("version") != FORMAT_VERSION:
        raise ValueError(
            f"unsupported backup version {data.get('version')!r} "
            f"(expected {FORMAT_VERSION})"
        )
    wanted: dict[str, tuple[int, int]] = {}
    for row in data["items"]:
        x, y = row["position"]
        wanted[_item_key(row.get("path", ""), row.get("name", ""))] = (int(x), int(y))
    return wanted


def save(path: str | os.PathLike[str] | None = None) -> Path:
    """Write the current desktop layout to JSON and return the file path."""
    target = Path(path) if path is not None else default_path()
    snapshot = move.snapshot()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(encode(snapshot), ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    cd.log.info("layout backup: %d items, spacing %s, flags %#x -> %s",
                len(snapshot.items), snapshot.spacing, snapshot.flags, target)
    return target


def load(path: str | os.PathLike[str]) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != FORMAT_VERSION:
        raise ValueError(
            f"{path}: unsupported backup version {data.get('version')!r}"
        )
    return data


def files() -> list[Path]:
    directory = backup_dir()
    return sorted(directory.glob("layout-*.json")) if directory.is_dir() else []


def latest() -> Path:
    candidates = files()
    if not candidates:
        raise FileNotFoundError(f"no layout backups in {backup_dir()}")
    return candidates[-1]


@dataclass
class RestoreReport:
    """What restore put back, what was gone, and what is new since."""

    placed: list[move.Placement] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)    # in backup, off desktop now
    extra: list[str] = field(default_factory=list)      # on desktop, not in backup
    failed: list[tuple[str, str]] = field(default_factory=list)
    flags_before: int = 0
    flags_after: int = 0
    auto_arranged: bool = False


def restore(path: str | os.PathLike[str] | None = None, *,
            dry_run: bool = False) -> RestoreReport:
    """Put every icon of the backup back at its recorded pixel point."""
    if os.name != "nt":
        raise OSError("Restoring the desktop layout is only available on Windows")
    source = Path(path) if path is not None else latest()
    data = load(source)
    wanted = decode(data)
    archived_flags = int(data.get("flags", 0))
    auto_arranged = bool(archived_flags & move._FWF_AUTOARRANGE)
    report = RestoreReport(auto_arranged=auto_arranged)

    with _com.com_apartment():
        view = move._desktop_folder_view()
        with owned_com_pointer(view):
            report.flags_before = move._folder_flags(view)
            mask = move._FWF_AUTOARRANGE | move._FWF_SNAPTOGRID
            if not dry_run and (report.flags_before & mask) != (archived_flags & mask):
                try:
                    move._set_folder_flags(view, mask, archived_flags & mask)
                except OSError as exc:
                    cd.log.warning("Could not restore folder flags: %s", exc)
            if auto_arranged:
                cd.log.info(
                    "Backup was taken with auto arrange on; Explorer rebuilds "
                    "that layout itself once the flag is back",
                )
            place = com_method(view, 16, ctypes.c_long, [
                ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(move._POINT), ctypes.c_uint,
            ])
            seen: set[str] = set()
            with move._items(view) as pidls:
                for item in move._locate(view, pidls):
                    key = _item_key(item.path, item.name)
                    point = wanted.get(key)
                    if point is None:
                        report.extra.append(
                            os.path.basename(item.path) if item.path else item.name
                        )
                        continue
                    seen.add(key)
                    if auto_arranged and not dry_run:
                        continue
                    placement = move.Placement(
                        label=os.path.basename(item.path) if item.path else item.name,
                        path=item.path, row=0, column=0, point=point,
                    )
                    if dry_run:
                        report.placed.append(placement)
                    else:
                        move._place_one(view, place, item.pidl, placement, report)
            report.missing = [
                os.path.basename(row["path"]) if row.get("path") else row.get("name", "?")
                for row in data["items"]
                if _item_key(row.get("path", ""), row.get("name", "")) not in seen
            ]
            report.flags_after = move._folder_flags(view)

    cd.log.info(
        "restore %s%s: %d placed, %d missing, %d extra, %d failed, "
        "flags %#x -> %#x",
        source, " (dry run)" if dry_run else "", len(report.placed),
        len(report.missing), len(report.extra), len(report.failed),
        report.flags_before, report.flags_after,
    )
    for placement in report.placed:
        cd.log.info("  %-30s -> (%d, %d)", placement.label, *placement.point)
    for label, message in report.failed:
        cd.log.warning("  %s: %s", label, message)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m chromadesk.backup",
        description="Save the desktop icon layout to JSON and restore it later.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    save_parser = commands.add_parser("save", help="save the current layout")
    save_parser.add_argument("path", nargs="?", type=Path,
                             help="target JSON (default: new timestamped file)")

    restore_parser = commands.add_parser("restore", help="put icons back from a backup")
    restore_parser.add_argument("path", nargs="?", type=Path,
                                help="backup JSON (default: newest backup)")
    restore_parser.add_argument("--dry-run", action="store_true",
                                help="show what would move, change nothing")

    commands.add_parser("list", help="list backups")
    args = parser.parse_args(argv)

    try:
        if args.command == "save":
            target = save(args.path)
            print(f"saved layout to {target}")
            return 0
        if args.command == "list":
            found = files()
            if not found:
                print(f"no backups in {backup_dir()}")
            for path in found:
                print(path)
            return 0
        source = args.path if args.path is not None else latest()
        report = restore(source, dry_run=args.dry_run)
    except (OSError, ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}")
        return 1

    verb = "would restore" if args.dry_run else "restored"
    print(f"{verb} {len(report.placed)} icons from {source}")
    if report.missing:
        print(f"  {len(report.missing)} backup icons are no longer on the desktop: "
              + ", ".join(report.missing[:8]))
    if report.extra:
        print(f"  {len(report.extra)} desktop items were not in the backup "
              f"(left in place): " + ", ".join(report.extra[:8]))
    if report.failed:
        print(f"  {len(report.failed)} icons failed to move:")
        for label, message in report.failed:
            print(f"    {label}: {message}")
    if report.auto_arranged:
        print("  backup had auto arrange on; Explorer rebuilds that layout itself")
    return 0 if not report.failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
