#!/usr/bin/env python3
import argparse
import difflib
import re
import sys
from pathlib import Path

DEFAULT_MEDIA_TYPES = ("wav",)
SUPPORTED_MEDIA_TYPES = {
    "wav": "audio/x-wav",
    "mp3": "audio/mpeg",
    "mp4": "video/mp4",
    "m4a": "audio/mp4",
    "mov": "video/quicktime",
    "mpeg": "video/mpeg",
    "mpg": "video/mpeg",
    "avi": "video/x-msvideo",
}
MULTI_TYPE_POLICIES = ("single", "preserve", "ask")
HEADER_RE = re.compile(r"(<HEADER\b.*?>)(.*?)(</HEADER>)", re.DOTALL)
MEDIA_DESCRIPTOR_RE = re.compile(r"<MEDIA_DESCRIPTOR\b.*?/>", re.DOTALL)


def extract_attribute_value(descriptor_text: str, attribute_name: str) -> str:
    match = re.search(rf'\b{re.escape(attribute_name)}\s*=\s*"([^"]*)"', descriptor_text)
    return match.group(1) if match else ""


def set_attribute_value(descriptor_text: str, attribute_name: str, new_value: str) -> tuple[str, str]:
    pattern = re.compile(rf'(\b{re.escape(attribute_name)}\s*=\s*")[^"]*(")')
    old_value = extract_attribute_value(descriptor_text, attribute_name)
    if pattern.search(descriptor_text):
        return pattern.sub(rf"\1{new_value}\2", descriptor_text, count=1), old_value

    insert_at = descriptor_text.rfind("/>")
    if insert_at == -1:
        raise ValueError("MEDIA_DESCRIPTOR is missing closing '/>'")

    insertion = f' {attribute_name}="{new_value}"'
    return descriptor_text[:insert_at] + insertion + descriptor_text[insert_at:], old_value


def get_basename_from_urls(media_url: str, relative_url: str) -> str:
    for candidate in (relative_url, media_url):
        if candidate:
            return Path(candidate).name
    return ""


def get_extension_from_urls(media_url: str, relative_url: str) -> str:
    basename = get_basename_from_urls(media_url, relative_url)
    suffix = Path(basename).suffix.lower()
    return suffix[1:] if suffix.startswith(".") else ""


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


def normalize_media_types(media_types_arg: str) -> list[str]:
    media_types = [item.strip().lower().lstrip(".") for item in media_types_arg.split(",")]
    media_types = [item for item in media_types if item]
    if not media_types:
        raise ValueError("at least one media type must be provided")

    invalid_media_types = [item for item in media_types if item not in SUPPORTED_MEDIA_TYPES]
    if invalid_media_types:
        supported = ", ".join(sorted(SUPPORTED_MEDIA_TYPES))
        invalid = ", ".join(invalid_media_types)
        raise ValueError(f"unsupported media type(s): {invalid}. Supported types: {supported}")

    deduped_media_types: list[str] = []
    seen: set[str] = set()
    for media_type in media_types:
        if media_type not in seen:
            deduped_media_types.append(media_type)
            seen.add(media_type)
    return deduped_media_types


def parse_header_and_descriptors(
    text: str,
) -> tuple[object | None, str | None, list[dict[str, object]], str | None]:
    header_match = HEADER_RE.search(text)
    if header_match is None:
        return None, None, [], "Missing HEADER element"

    header_content = header_match.group(2)
    descriptor_matches = list(MEDIA_DESCRIPTOR_RE.finditer(header_content))
    if not descriptor_matches:
        return header_match, header_content, [], "No MEDIA_DESCRIPTOR elements found"

    descriptors: list[dict[str, object]] = []
    for descriptor_match in descriptor_matches:
        descriptor_text = descriptor_match.group(0)
        media_url = extract_attribute_value(descriptor_text, "MEDIA_URL")
        relative_media_url = extract_attribute_value(descriptor_text, "RELATIVE_MEDIA_URL")
        descriptors.append(
            {
                "text": descriptor_text,
                "start": descriptor_match.start(),
                "end": descriptor_match.end(),
                "media_url": media_url,
                "relative_media_url": relative_media_url,
                "extension": get_extension_from_urls(media_url, relative_media_url),
                "basename": get_basename_from_urls(media_url, relative_media_url),
            }
        )

    return header_match, header_content, descriptors, None


def get_existing_allowed_media_types(
    descriptors: list[dict[str, object]], allowed_media_types: list[str]
) -> list[str]:
    allowed_set = set(allowed_media_types)
    found_types: list[str] = []
    seen: set[str] = set()
    for descriptor in descriptors:
        extension = str(descriptor["extension"])
        if extension in allowed_set and extension not in seen:
            found_types.append(extension)
            seen.add(extension)
    return found_types


def choose_effective_media_types(
    descriptors: list[dict[str, object]],
    allowed_media_types: list[str],
    multi_type_policy: str,
) -> list[str]:
    if multi_type_policy == "single":
        return [allowed_media_types[0]]

    existing_allowed_media_types = get_existing_allowed_media_types(descriptors, allowed_media_types)
    if existing_allowed_media_types:
        return existing_allowed_media_types
    return [allowed_media_types[0]]


def find_first_multi_type_file(
    eaf_files: list[Path], allowed_media_types: list[str]
) -> tuple[Path, list[str]] | None:
    for eaf_path in eaf_files:
        with eaf_path.open("r", encoding="utf-8", newline="") as infile:
            source_text = infile.read()
        _, _, descriptors, error_message = parse_header_and_descriptors(source_text)
        if error_message is not None:
            continue
        existing_allowed_media_types = get_existing_allowed_media_types(descriptors, allowed_media_types)
        if len(existing_allowed_media_types) > 1:
            return eaf_path, existing_allowed_media_types
    return None


def prompt_for_multi_type_policy(
    eaf_path: Path, existing_allowed_media_types: list[str], allowed_media_types: list[str]
) -> str:
    if not sys.stdin.isatty():
        raise ValueError(
            "cannot prompt in non-interactive mode; use --multi-type-policy single or --multi-type-policy preserve"
        )

    detected_types = ", ".join(f".{media_type}" for media_type in existing_allowed_media_types)
    allowed_types = ", ".join(f".{media_type}" for media_type in allowed_media_types)
    primary_type = f".{allowed_media_types[0]}"
    print(f"Found multiple allowed media types in {eaf_path}: {detected_types}")
    print("Choose one run-wide policy for all files in this run:")
    print(f"  1) Keep only {primary_type} and remove additional media links")
    print(f"  2) Keep each file's existing allowed media types ({allowed_types}) and rename them to the EAF basename")

    while True:
        response = input("Enter 1 or 2: ").strip().lower()
        if response in {"1", "single", "s"}:
            return "single"
        if response in {"2", "preserve", "p"}:
            return "preserve"
        print("Please enter 1 or 2.")


def record_attribute_change(changes: list[list[str]], attribute_name: str, old_value: str, new_value: str) -> None:
    if old_value == new_value:
        return
    if old_value:
        changes.append([attribute_name, f'"{old_value}" -> "{new_value}"'])
    else:
        changes.append([attribute_name, f'added "{new_value}"'])


def build_descriptor_block(header_content: str, descriptors: list[dict[str, object]], new_texts: list[str]) -> str:
    first_descriptor = descriptors[0]
    first_start = int(first_descriptor["start"])
    last_end = int(descriptors[-1]["end"])

    line_start = header_content.rfind("\n", 0, first_start) + 1
    indent = header_content[line_start:first_start]
    if indent.strip():
        block_start = first_start
        indent = ""
    else:
        block_start = line_start

    if len(descriptors) > 1:
        separator = header_content[int(descriptors[0]["end"]):int(descriptors[1]["start"])]
        if separator.strip():
            separator = "\n" + indent
    else:
        newline = "\r\n" if "\r\n" in header_content else "\n"
        separator = newline + indent

    rebuilt_block = indent + new_texts[0]
    for descriptor_text in new_texts[1:]:
        rebuilt_block += separator + descriptor_text

    return header_content[:block_start] + rebuilt_block + header_content[last_end:]


def rewrite_descriptor_text(
    descriptor_text: str,
    desired_media_url: str,
    desired_mime_type: str,
    changes: list[list[str]],
) -> str:
    updated_text, old_media_url = set_attribute_value(descriptor_text, "MEDIA_URL", desired_media_url)
    record_attribute_change(changes, "MEDIA_URL", old_media_url, desired_media_url)

    updated_text, old_relative_url = set_attribute_value(
        updated_text, "RELATIVE_MEDIA_URL", desired_media_url
    )
    record_attribute_change(changes, "RELATIVE_MEDIA_URL", old_relative_url, desired_media_url)

    updated_text, old_mime_type = set_attribute_value(updated_text, "MIME_TYPE", desired_mime_type)
    record_attribute_change(changes, "MIME_TYPE", old_mime_type, desired_mime_type)

    return updated_text


def clean_eaf_content(
    eaf_path: Path,
    text: str,
    allowed_media_types: list[str],
    multi_type_policy: str,
) -> tuple[bool, str, str, list[list[str]]]:
    changes: list[list[str]] = []

    header_match, header_content, descriptors, error_message = parse_header_and_descriptors(text)
    if error_message is not None or header_match is None or header_content is None:
        return False, error_message or "Could not parse MEDIA_DESCRIPTOR elements", text, changes

    media_types = choose_effective_media_types(descriptors, allowed_media_types, multi_type_policy)
    exact_match_indices: dict[str, int] = {}
    reserved_indices: set[int] = set()
    for media_type in media_types:
        matching_index = next(
            (
                idx
                for idx, descriptor in enumerate(descriptors)
                if idx not in reserved_indices and descriptor["extension"] == media_type
            ),
            None,
        )
        if matching_index is not None:
            exact_match_indices[media_type] = matching_index
            reserved_indices.add(matching_index)

    unused_indices = [idx for idx in range(len(descriptors)) if idx not in reserved_indices]
    new_descriptor_texts: list[str] = []
    eaf_stem = eaf_path.stem

    for media_type in media_types:
        desired_media_url = f"./{eaf_stem}.{media_type}"
        desired_mime_type = SUPPORTED_MEDIA_TYPES[media_type]

        matching_index = exact_match_indices.get(media_type)
        if matching_index is not None:
            source_descriptor = descriptors[matching_index]
            source_text = str(source_descriptor["text"])
        elif unused_indices:
            replacement_index = unused_indices.pop(0)
            source_descriptor = descriptors[replacement_index]
            source_text = str(source_descriptor["text"])
            changes.append(
                [
                    f"No existing .{media_type} MEDIA_DESCRIPTOR found",
                    f'MEDIA_URL="{source_descriptor["media_url"]}"',
                    f'RELATIVE_MEDIA_URL="{source_descriptor["relative_media_url"]}"',
                ]
            )
        else:
            source_descriptor = descriptors[0]
            source_text = str(source_descriptor["text"])
            changes.append(
                [
                    f"Created .{media_type} MEDIA_DESCRIPTOR",
                    f'MEDIA_URL="{desired_media_url}"',
                    f'RELATIVE_MEDIA_URL="{desired_media_url}"',
                    f'MIME_TYPE="{desired_mime_type}"',
                ]
            )

        descriptor_changes: list[list[str]] = []
        rewritten_descriptor_text = rewrite_descriptor_text(
            source_text,
            desired_media_url,
            desired_mime_type,
            descriptor_changes,
        )
        changes.extend(descriptor_changes)
        new_descriptor_texts.append(rewritten_descriptor_text)

    if unused_indices:
        removed_descriptors = []
        for idx in unused_indices:
            basename = str(descriptors[idx]["basename"]) or "<unknown>"
            removed_descriptors.append(basename)
        changes.append(
            [f"Removed {len(removed_descriptors)} MEDIA_DESCRIPTOR(s): {', '.join(removed_descriptors)}"]
        )

    updated_header_content = build_descriptor_block(header_content, descriptors, new_descriptor_texts)
    updated_text = text[: header_match.start(2)] + updated_header_content + text[header_match.end(2) :]
    if updated_text == text:
        changes.append(["No textual changes needed"])

    configured_types = ", ".join(f".{media_type}" for media_type in media_types)
    return True, f"Configured {configured_types} for {eaf_stem}", updated_text, changes


def clean_eaf_file(
    source_eaf_path: Path,
    target_eaf_path: Path,
    allowed_media_types: list[str],
    multi_type_policy: str,
    dry_run: bool = False,
) -> tuple[bool, str, str, list[list[str]]]:
    with source_eaf_path.open("r", encoding="utf-8", newline="") as infile:
        source_text = infile.read()

    ok, message, updated_text, changes = clean_eaf_content(
        source_eaf_path, source_text, allowed_media_types, multi_type_policy
    )
    if not ok:
        return ok, message, source_text, changes

    if not dry_run:
        target_eaf_path.parent.mkdir(parents=True, exist_ok=True)
        with target_eaf_path.open("w", encoding="utf-8", newline="") as outfile:
            outfile.write(updated_text)

    return ok, message, updated_text, changes


def find_eaf_files(root_dir: Path) -> list[Path]:
    return sorted(path for path in root_dir.rglob("*.eaf") if path.is_file())


def should_print_detail_block(detail_block: list[str], verbose: bool, dry_run: bool) -> bool:
    if verbose:
        return True
    if not detail_block:
        return False
    if dry_run and detail_block[0] in {"MEDIA_URL", "RELATIVE_MEDIA_URL"}:
        return True
    return detail_block[0].startswith("No existing .")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Clean ELAN .eaf MEDIA_DESCRIPTOR entries so linked media names always match the EAF base name."
        )
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default=".",
        help="Root directory to search recursively for .eaf files (default: current directory).",
    )
    parser.add_argument(
        "--media-types",
        default="wav",
        help=(
            "Comma-separated media types the script may keep or create. "
            f"Default: wav. Supported types: {', '.join(sorted(SUPPORTED_MEDIA_TYPES))}."
        ),
    )
    parser.add_argument(
        "--multi-type-policy",
        choices=MULTI_TYPE_POLICIES,
        default="single",
        help=(
            "How to handle files that already link more than one allowed media type: "
            "single keeps only the first type from --media-types; "
            "preserve keeps each file's existing allowed types; "
            "ask prompts once for a run-wide choice."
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
        media_types = normalize_media_types(args.media_types)
    except ValueError as exc:
        print(f"Error: invalid --media-types value: {exc}", file=sys.stderr)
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

    multi_type_policy = args.multi_type_policy
    if multi_type_policy == "ask":
        first_multi_type_match = find_first_multi_type_file(eaf_files, media_types)
        if first_multi_type_match is None or len(media_types) == 1:
            multi_type_policy = "single" if len(media_types) == 1 else "preserve"
        else:
            eaf_path, existing_allowed_media_types = first_multi_type_match
            try:
                multi_type_policy = prompt_for_multi_type_policy(
                    eaf_path, existing_allowed_media_types, media_types
                )
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2

    successful = 0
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
            source_eaf_path=eaf_path,
            target_eaf_path=target_path,
            allowed_media_types=media_types,
            multi_type_policy=multi_type_policy,
            dry_run=args.dry_run,
        )
        if ok:
            successful += 1
            action = "Would write cleaned copy" if args.dry_run else "Wrote cleaned copy"
            print(f"{action}: {eaf_path}")
            print(f"  Output: {target_path}")
            print(f"  Media: {message}")
            for detail_block in changes:
                if should_print_detail_block(detail_block, args.verbose, args.dry_run):
                    print_detail_block(detail_block)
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
            for detail_block in changes:
                print_detail_block(detail_block, file=sys.stderr)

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
        f"Done. Successful: {successful}, Failed: {failed}, Total: {len(eaf_files)}, Output: {output_summary}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
