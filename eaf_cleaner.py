#!/usr/bin/env python3
import argparse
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


def clean_eaf_file(
    source_eaf_path: Path,
    target_eaf_path: Path,
    wav_pattern: re.Pattern[str],
    dry_run: bool = False,
) -> tuple[bool, str]:
    with source_eaf_path.open("r", encoding="utf-8", newline="") as infile:
        text = infile.read()

    header_match = HEADER_RE.search(text)
    if header_match is None:
        return False, "Missing HEADER element"

    header_content = header_match.group(2)
    descriptors = list(MEDIA_DESCRIPTOR_RE.finditer(header_content))
    if not descriptors:
        return False, "No MEDIA_DESCRIPTOR elements found"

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
        return (
            False,
            f"Expected exactly 1 matching .wav MEDIA_DESCRIPTOR, found {len(matching_wav_descriptors)}",
        )

    kept_idx = matching_wav_descriptors[0]
    wav_name = descriptor_values[kept_idx][0]
    clean_url = f"./{wav_name}"

    kept_descriptor_text = descriptors[kept_idx].group(0)
    updated_kept_text, media_subs = re.subn(
        r'(\bMEDIA_URL\s*=\s*")[^"]*(")',
        rf"\1{clean_url}\2",
        kept_descriptor_text,
        count=1,
    )
    if media_subs != 1:
        return False, "Matching descriptor is missing MEDIA_URL attribute"

    updated_kept_text, relative_subs = re.subn(
        r'(\bRELATIVE_MEDIA_URL\s*=\s*")[^"]*(")',
        rf"\1{clean_url}\2",
        updated_kept_text,
        count=1,
    )
    if relative_subs != 1:
        return False, "Matching descriptor is missing RELATIVE_MEDIA_URL attribute"

    updated_header_content = header_content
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

    updated_text = text[: header_match.start(2)] + updated_header_content + text[header_match.end(2) :]

    if not dry_run:
        target_eaf_path.parent.mkdir(parents=True, exist_ok=True)
        with target_eaf_path.open("w", encoding="utf-8", newline="") as outfile:
            outfile.write(updated_text)

    return True, f"Kept {wav_name} -> {target_eaf_path}"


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
            "Default: sibling 'output' folder next to the input directory."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Analyze and report changes without writing files.",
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

    if args.output_dir:
        output_dir = Path(args.output_dir).resolve()
    else:
        output_dir = root_dir.parent / "output"

    if output_dir == root_dir:
        print("Error: --output-dir must be different from input directory", file=sys.stderr)
        return 2

    eaf_files = find_eaf_files(root_dir)
    if not eaf_files:
        print(f"No .eaf files found under {root_dir}")
        return 0

    changed = 0
    failed = 0
    for eaf_path in eaf_files:
        relative_path = eaf_path.relative_to(root_dir)
        target_path = output_dir / relative_path
        ok, message = clean_eaf_file(eaf_path, target_path, wav_pattern, dry_run=args.dry_run)
        if ok:
            changed += 1
            action = "Would write cleaned copy" if args.dry_run else "Wrote cleaned copy"
            print(f"{action}: {eaf_path} ({message})")
        else:
            failed += 1
            print(f"Skipped: {eaf_path} ({message})", file=sys.stderr)

    print(f"Done. Successful: {changed}, Failed: {failed}, Total: {len(eaf_files)}, Output: {output_dir}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
