#!/usr/bin/env python3
import argparse
import difflib
import re
import sys
from pathlib import Path

DEFAULT_WAV_PATTERN = r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]+){1,}(?:\.[A-Za-z0-9]+)*\.wav$"
HEADER_RE = re.compile(r"(<HEADER\b.*?>)(.*?)(</HEADER>)", re.DOTALL)
MEDIA_DESCRIPTOR_RE = re.compile(r"<MEDIA_DESCRIPTOR\b.*?/>", re.DOTALL)


def get_basename_from_urls(media_url: str, relative_url: str) -> str:
    for candidate in (relative_url, media_url):
        if candidate:
            return Path(candidate).name
    return ""


def print_detail_block(lines: list[str], *, file=sys.stdout) -> None:
    if not lines:
        return
    print(f"  - {lines[0]}", file=file)
    for line in lines[1:]:
        print(f"    {line}", file=file)


def resolve_output_path(
    source_eaf_path: Path,
    root_dir: Path,
    output_mode: str,
    output_dir: Path,
    source_output_subdir: str,
) -> Path:
    if output_mode == "source-folder":
        return source_eaf_path.parent / source_output_subdir / source_eaf_path.name
    return output_dir / source_eaf_path.relative_to(root_dir)


def clean_eaf_content(text: str, wav_pattern: re.Pattern[str]) -> tuple[bool, str, str, list[list[str]]]:
    changes: list[list[str]] = []

    header_match = HEADER_RE.search(text)
    if header_match is None:
        return False, "Missing HEADER element", text, changes

    header_content = header_match.group(2)
    descriptors = list(MEDIA_DESCRIPTOR_RE.finditer(header_content))
    if not descriptors:
        return False, "No MEDIA_DESCRIPTOR elements found", text, changes

    matching_wav_descriptors: list[int] = []
    descriptor_values: list[tuple[str, str, str]] = []

    for idx, descriptor in enumerate(descriptors):
        descriptor_text = descriptor.group(0)
        media_match = re.search(r'\bMEDIA_URL\s*=\s*"([^"]*)"', descriptor_text)
        relative_match = re.search(r'\bRELATIVE_MEDIA_URL\s*=\s*"([^"]*)"', descriptor_text)
        media_url = media_match.group(1) if media_match else ""
        relative_url = relative_match.group(1) if relative_match else ""
        basename = get_basename_from_urls(media_url, relative_url)
        descriptor_values.append((basename, media_url, relative_url))
        if basename.lower().endswith(".wav") and wav_pattern.fullmatch(basename):
            matching_wav_descriptors.append(idx)

    if len(matching_wav_descriptors) != 1:
        for idx, (_, media_url, relative_url) in enumerate(descriptor_values, start=1):
            changes.append(
                [
                    f"MEDIA_DESCRIPTOR {idx}",
                    f'MEDIA_URL="{media_url}"',
                    f'RELATIVE_MEDIA_URL="{relative_url}"',
                ]
            )
        return (
            False,
            f"Expected exactly 1 matching .wav MEDIA_DESCRIPTOR, found {len(matching_wav_descriptors)}",
            text,
            changes,
        )

    kept_idx = matching_wav_descriptors[0]
    wav_name, original_media_url, original_relative_url = descriptor_values[kept_idx]
    clean_url = f"./{wav_name}"
    if original_media_url != clean_url:
        changes.append(["MEDIA_URL", f'"{original_media_url}" -> "{clean_url}"'])
    if original_relative_url != clean_url:
        changes.append(["RELATIVE_MEDIA_URL", f'"{original_relative_url}" -> "{clean_url}"'])

    kept_descriptor_text = descriptors[kept_idx].group(0)
    updated_kept_text, media_subs = re.subn(
        r'(\bMEDIA_URL\s*=\s*")[^"]*(")',
        rf"\1{clean_url}\2",
        kept_descriptor_text,
        count=1,
    )
    if media_subs != 1:
        return False, "Matching descriptor is missing MEDIA_URL attribute", text, changes

    updated_kept_text, relative_subs = re.subn(
        r'(\bRELATIVE_MEDIA_URL\s*=\s*")[^"]*(")',
        rf"\1{clean_url}\2",
        updated_kept_text,
        count=1,
    )
    if relative_subs != 1:
        return False, "Matching descriptor is missing RELATIVE_MEDIA_URL attribute", text, changes

    updated_header_content = header_content
    removed_descriptors: list[str] = []
    for idx in reversed(range(len(descriptors))):
        descriptor = descriptors[idx]
        start = descriptor.start()
        end = descriptor.end()
        if idx == kept_idx:
            updated_header_content = (
                updated_header_content[:start] + updated_kept_text + updated_header_content[end:]
            )
            continue

        removal_start = start
        line_start = updated_header_content.rfind("\n", 0, start) + 1
        if updated_header_content[line_start:start].strip() == "":
            removal_start = line_start

        removal_end = end
        if removal_end < len(updated_header_content) and updated_header_content[removal_end] == "\r":
            removal_end += 1
        if removal_end < len(updated_header_content) and updated_header_content[removal_end] == "\n":
            removal_end += 1

        updated_header_content = (
            updated_header_content[:removal_start] + updated_header_content[removal_end:]
        )
        removed_name = descriptor_values[idx][0] or "<unknown>"
        removed_descriptors.append(removed_name)

    if removed_descriptors:
        removed_descriptors.reverse()
        changes.append([f"Removed {len(removed_descriptors)} MEDIA_DESCRIPTOR(s): {', '.join(removed_descriptors)}"])

    updated_text = text[: header_match.start(2)] + updated_header_content + text[header_match.end(2) :]
    if updated_text == text:
        changes.append(["No textual changes needed"])

    return True, f"Kept {wav_name}", updated_text, changes


def clean_eaf_file(
    source_eaf_path: Path,
    target_eaf_path: Path,
    wav_pattern: re.Pattern[str],
    dry_run: bool = False,
) -> tuple[bool, str, str, list[list[str]]]:
    with source_eaf_path.open("r", encoding="utf-8", newline="") as infile:
        source_text = infile.read()

    ok, message, updated_text, changes = clean_eaf_content(source_text, wav_pattern)
    if not ok:
        return ok, message, source_text, changes

    if not dry_run:
        target_eaf_path.parent.mkdir(parents=True, exist_ok=True)
        with target_eaf_path.open("w", encoding="utf-8", newline="") as outfile:
            outfile.write(updated_text)

    return ok, message, updated_text, changes


def find_eaf_files(root_dir: Path) -> list[Path]:
    return sorted(path for path in root_dir.rglob("*.eaf") if path.is_file())


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Clean ELAN .eaf MEDIA_DESCRIPTOR entries so exactly one matching .wav descriptor remains "
            "and both MEDIA_URL and RELATIVE_MEDIA_URL are set to ./<wav-name>."
        )
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default=".",
        help="Root directory to search recursively for .eaf files (default: current directory).",
    )
    parser.add_argument(
        "--wav-pattern",
        default=DEFAULT_WAV_PATTERN,
        help=(
            "Regex pattern that the .wav file name must fully match. "
            "Default matches at least two underscore-separated alphanumeric fields, "
            "with optional dot-separated alphanumeric suffixes before .wav "
            "(e.g. FI_O_f3_2.wav, FI_O_f3_2.v1.wav)."
        ),
    )
    parser.add_argument(
        "--output-dir",
        help=(
            "Directory where cleaned .eaf copies are written. "
            "Default: ./output under the current working directory."
        ),
    )
    parser.add_argument(
        "--output-mode",
        choices=("mirrored-root", "source-folder"),
        default="mirrored-root",
        help=(
            "mirrored-root: write files under --output-dir preserving source subpaths; "
            "source-folder: write each cleaned file under <source-file-folder>/<source-output-subdir>/."
        ),
    )
    parser.add_argument(
        "--source-output-subdir",
        default="output",
        help="Subdirectory name used only with --output-mode source-folder (default: output).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Analyze and report changes without writing files.",
    )
    parser.add_argument(
        "--replace-originals",
        action="store_true",
        help=(
            "After a successful non-dry run with zero failures, replace source files with the cleaned content. "
            "No replacements are done if any file fails."
        ),
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print per-file change details.",
    )
    parser.add_argument(
        "--show-diff",
        action="store_true",
        help="With --verbose, print unified diffs for each changed file.",
    )
    args = parser.parse_args()

    root_dir = Path(args.directory).resolve()
    if not root_dir.exists() or not root_dir.is_dir():
        print(f"Error: directory does not exist or is not a directory: {root_dir}", file=sys.stderr)
        return 2

    try:
        wav_pattern = re.compile(args.wav_pattern)
    except re.error as exc:
        print(f"Error: invalid --wav-pattern regex: {exc}", file=sys.stderr)
        return 2

    if args.replace_originals and args.dry_run:
        print("Error: --replace-originals cannot be used with --dry-run", file=sys.stderr)
        return 2

    if args.output_mode == "source-folder":
        if args.output_dir:
            print("Error: --output-dir cannot be used with --output-mode source-folder", file=sys.stderr)
            return 2
        if not args.source_output_subdir.strip():
            print("Error: --source-output-subdir must not be empty", file=sys.stderr)
            return 2
        if "/" in args.source_output_subdir or "\\" in args.source_output_subdir:
            print("Error: --source-output-subdir must be a single folder name", file=sys.stderr)
            return 2

    if args.output_dir:
        output_dir = Path(args.output_dir).resolve()
    else:
        output_dir = (Path.cwd() / "output").resolve()

    if args.output_mode == "mirrored-root" and output_dir == root_dir:
        print("Error: --output-dir must be different from input directory", file=sys.stderr)
        return 2

    eaf_files = find_eaf_files(root_dir)
    if not eaf_files:
        print(f"No .eaf files found under {root_dir}")
        return 0

    changed = 0
    failed = 0
    replacement_candidates: list[tuple[Path, str]] = []
    for eaf_path in eaf_files:
        target_path = resolve_output_path(
            source_eaf_path=eaf_path,
            root_dir=root_dir,
            output_mode=args.output_mode,
            output_dir=output_dir,
            source_output_subdir=args.source_output_subdir,
        )
        ok, message, updated_text, changes = clean_eaf_file(
            eaf_path, target_path, wav_pattern, dry_run=args.dry_run
        )
        if ok:
            changed += 1
            action = "Would write cleaned copy" if args.dry_run else "Wrote cleaned copy"
            print(f"{action}: {eaf_path}")
            print(f"  Output: {target_path}")
            print(f"  Match: {message}")
            if args.verbose:
                for change in changes:
                    print_detail_block(change)
                if args.show_diff:
                    with eaf_path.open("r", encoding="utf-8", newline="") as infile:
                        original_text = infile.read()
                    if updated_text != original_text:
                        diff_lines = difflib.unified_diff(
                            original_text.splitlines(),
                            updated_text.splitlines(),
                            fromfile=str(eaf_path),
                            tofile=str(target_path),
                            lineterm="",
                        )
                        for line in diff_lines:
                            print(f"    {line}")
            if args.replace_originals:
                replacement_candidates.append((eaf_path, updated_text))
        else:
            failed += 1
            print(f"Skipped: {eaf_path}", file=sys.stderr)
            print(f"  Reason: {message}", file=sys.stderr)
            for change in changes:
                print_detail_block(change, file=sys.stderr)

    if args.replace_originals and failed == 0:
        for source_path, updated_text in replacement_candidates:
            with source_path.open("w", encoding="utf-8", newline="") as outfile:
                outfile.write(updated_text)
        print(f"Replaced original files: {len(replacement_candidates)}")
    elif args.replace_originals and failed > 0:
        print("Did not replace originals because some files failed validation.", file=sys.stderr)

    output_summary = (
        str(output_dir)
        if args.output_mode == "mirrored-root"
        else f"<source>/<{args.source_output_subdir}> per file directory"
    )
    print(
        f"Done. Successful: {changed}, Failed: {failed}, Total: {len(eaf_files)}, Output: {output_summary}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
