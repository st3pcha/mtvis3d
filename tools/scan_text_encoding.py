#!/usr/bin/env python3
"""Scan project text files for likely encoding issues.

Finds:
- UTF-8 BOM markers
- Unicode replacement char U+FFFD
- probable mojibake fragments (e.g. "X (ÐºÐ¼)" instead of "X (км)")

Usage:
    python tools/scan_text_encoding.py
    python tools/scan_text_encoding.py --root mtvis --strict
    python tools/scan_text_encoding.py --fix mtvis/callbacks/model_building_callbacks.py
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path


DEFAULT_EXTENSIONS = {
    ".py",
    ".md",
    ".txt",
    ".toml",
    ".yaml",
    ".yml",
    ".json",
    ".ini",
    ".cfg",
    ".css",
    ".js",
    ".html",
    ".csv",
}

IGNORE_DIR_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".vscode",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "node_modules",
    "test_files",
}

BOM_UTF8 = b"\xef\xbb\xbf"

# Typical UTF-8 mojibake patterns after wrong cp1251/latin1 decode.
MOJIBAKE_RE = re.compile(r"(?:Ð.|Ñ.){2,}|(?:Р.|С.){2,}|(?:Ã.|Â.){2,}|аКа|ÐºÐ|Ð¼")

MANUAL_REPLACEMENTS: dict[str, dict[int, str]] = {
    "mtvis/callbacks/model_building_callbacks.py": {
        94: '                create_empty_edi_map_figure("\u0418\u043c\u043f\u043e\u0440\u0442 \u043d\u0435 \u0443\u0434\u0430\u043b\u0441\u044f", map_style=basemap_style),',
        1070: '            empty_xy = create_empty_mesh_slice_figure("", "\u0418\u043c\u043f\u043e\u0440\u0442\u0438\u0440\u0443\u0439\u0442\u0435 .edi \u0444\u0430\u0439\u043b\u044b")',
        1071: '            empty_xz = create_empty_mesh_slice_figure("", "\u0418\u043c\u043f\u043e\u0440\u0442\u0438\u0440\u0443\u0439\u0442\u0435 .edi \u0444\u0430\u0439\u043b\u044b")',
        1072: '            empty_yz = create_empty_mesh_slice_figure("", "\u0418\u043c\u043f\u043e\u0440\u0442\u0438\u0440\u0443\u0439\u0442\u0435 .edi \u0444\u0430\u0439\u043b\u044b")',
        1485: '                text="\u0418\u043c\u043f\u043e\u0440\u0442\u0438\u0440\u0443\u0439\u0442\u0435 .edi \u0444\u0430\u0439\u043b\u044b",',
    }
}


@dataclass
class Issue:
    path: Path
    line_no: int
    kind: str
    text: str
    suggestion: str | None = None


def _is_ignored(path: Path) -> bool:
    return any(part in IGNORE_DIR_NAMES for part in path.parts)


def _short(text: str, width: int = 180) -> str:
    text = text.strip().replace("\t", " ")
    return text if len(text) <= width else f"{text[: width - 3]}..."


def _safe_print(text: str) -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        sys.stdout.buffer.write((text + "\n").encode(encoding, errors="replace"))


def _looks_cyrillic(text: str) -> bool:
    return bool(re.search(r"[А-Яа-яЁё]", text))


def _decode_mojibake_candidates(line: str) -> str | None:
    """Try common reverse transforms for mojibake and return best candidate."""
    candidates: list[str] = []
    transforms = (
        ("cp1251", "utf-8"),
        ("latin1", "utf-8"),
    )
    for src_enc, dst_enc in transforms:
        try:
            fixed = line.encode(src_enc).decode(dst_enc)
        except UnicodeError:
            continue
        if fixed != line:
            candidates.append(fixed)

    if not candidates:
        return None

    # Prefer candidate with real Cyrillic letters if available.
    for candidate in candidates:
        if _looks_cyrillic(candidate):
            return candidate
    return candidates[0]


def scan_file(path: Path) -> list[Issue]:
    issues: list[Issue] = []

    raw = path.read_bytes()
    if raw.startswith(BOM_UTF8):
        issues.append(Issue(path=path, line_no=1, kind="bom", text="UTF-8 BOM marker"))

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        issues.append(
            Issue(
                path=path,
                line_no=1,
                kind="decode_error",
                text=f"Cannot decode as UTF-8: {exc}",
            )
        )
        return issues

    for line_no, line in enumerate(text.splitlines(), start=1):
        if "\ufffd" in line:
            issues.append(
                Issue(
                    path=path,
                    line_no=line_no,
                    kind="replacement_char",
                    text=_short(line),
                )
            )

        if MOJIBAKE_RE.search(line):
            suggestion = _decode_mojibake_candidates(line)
            issues.append(
                Issue(
                    path=path,
                    line_no=line_no,
                    kind="mojibake",
                    text=_short(line),
                    suggestion=_short(suggestion) if suggestion else None,
                )
            )

    return issues


def repair_file(path: Path, root: Path) -> bool:
    try:
        rel_path = path.relative_to(root).as_posix()
    except ValueError:
        rel_path = path.as_posix()

    manual = MANUAL_REPLACEMENTS.get(rel_path, {})
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    changed = False

    for line_no, line in enumerate(lines, start=1):
        if line_no in manual:
            if lines[line_no - 1] != manual[line_no]:
                lines[line_no - 1] = manual[line_no]
                changed = True
            continue

        if not MOJIBAKE_RE.search(line):
            continue

        fixed = _decode_mojibake_candidates(line)
        if fixed and fixed != line:
            lines[line_no - 1] = fixed
            changed = True

    if changed:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return changed


def _resolve_target_files(root: Path, extensions: set[str], raw_paths: list[str]) -> list[Path]:
    if not raw_paths:
        return iter_text_files(root, extensions)

    files: list[Path] = []
    for raw_path in raw_paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        else:
            path = path.resolve()

        if not path.exists():
            raise FileNotFoundError(f"Path does not exist: {path}")

        if path.is_dir():
            files.extend(iter_text_files(path, extensions))
            continue

        files.append(path)

    return sorted(set(files))


def iter_text_files(root: Path, extensions: set[str]) -> list[Path]:
    files: list[Path] = []
    this_script = Path(__file__).resolve()
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if _is_ignored(path):
            continue
        if path.resolve() == this_script:
            continue
        if path.suffix.lower() not in extensions:
            continue
        files.append(path)
    return sorted(files)


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan text files for encoding issues.")
    parser.add_argument("--root", default=".", help="Path to scan (default: current dir).")
    parser.add_argument(
        "--extensions",
        default=",".join(sorted(DEFAULT_EXTENSIONS)),
        help="Comma-separated file extensions to scan.",
    )
    parser.add_argument(
        "--max-per-file",
        type=int,
        default=40,
        help="Maximum number of printed issues per file.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 if any issues are found.",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Rewrite likely mojibake in the selected files before printing the scan report.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Optional file or directory paths to scan or repair. Defaults to scanning under --root.",
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    extensions = {ext.strip().lower() for ext in args.extensions.split(",") if ext.strip()}

    if not root.exists():
        print(f"Root path does not exist: {root}")
        return 2

    try:
        files = _resolve_target_files(root, extensions, args.paths)
    except FileNotFoundError as exc:
        print(str(exc))
        return 2

    changed_count = 0
    if args.fix:
        for path in files:
            changed_count += 1 if repair_file(path, root) else 0

    all_issues: list[Issue] = []
    for path in files:
        all_issues.extend(scan_file(path))

    if not all_issues:
        if args.fix:
            print(f"Files changed: {changed_count}")
        print(f"No encoding issues found. Files scanned: {len(files)}")
        return 0

    if args.fix:
        print(f"Files changed: {changed_count}")
    print(f"Files scanned: {len(files)}")
    print(f"Issues found: {len(all_issues)}")

    by_file: dict[Path, list[Issue]] = {}
    for issue in all_issues:
        by_file.setdefault(issue.path, []).append(issue)

    for path in sorted(by_file):
        rel_path = path.relative_to(root) if path.is_relative_to(root) else path
        _safe_print(f"\n{rel_path}")
        issues = by_file[path]
        for issue in issues[: args.max_per_file]:
            _safe_print(f"  L{issue.line_no:>4} [{issue.kind}] {issue.text}")
            if issue.suggestion:
                _safe_print(f"           -> {issue.suggestion}")
        if len(issues) > args.max_per_file:
            _safe_print(f"  ... {len(issues) - args.max_per_file} more issues in file")

    return 1 if args.strict else 0


if __name__ == "__main__":
    raise SystemExit(main())
