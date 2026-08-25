# eaf-cleaner

`eaf_cleaner.py` cleans ELAN `.eaf` media links for portability.
It finds `.eaf` files recursively, rewrites media links so they always use the `.eaf` file basename, and keeps or creates exactly one `MEDIA_DESCRIPTOR` per selected media type.
By default, source files are not modified; cleaned copies are written to an output folder.

## Usage

Run from this repository:

```bash
python3 eaf_cleaner.py eaf_files
```

By default, cleaned files are written to `./output` under the current working directory (the folder where you run the script), preserving relative subpaths from the input root.

## Common examples

Default output under current folder:

```bash
python3 eaf_cleaner.py eaf_files
```

Keep both `.wav` and `.mp3` links, both renamed to match each `.eaf` basename:

```bash
python3 eaf_cleaner.py eaf_files --media-types wav,mp3 --multi-type-policy preserve
```

Prompt once for a run-wide decision when the script encounters a file that already contains more than one allowed media type:

```bash
python3 eaf_cleaner.py eaf_files --media-types wav,mp3 --multi-type-policy ask
```

Custom output root:

```bash
python3 eaf_cleaner.py eaf_files --output-dir /tmp/eaf-cleaned
```

Write output under each source file folder as `output/<file>.eaf`:

```bash
python3 eaf_cleaner.py eaf_files --output-mode source-folder
```

Preview the URL rewrites that would be made inside each EAF:

```bash
python3 eaf_cleaner.py eaf_files --dry-run
```

If a file has no matching `MEDIA_DESCRIPTOR` for one of the requested media types, the script prints the `MEDIA_URL` and `RELATIVE_MEDIA_URL` values it reuses to help with debugging.

Add `--verbose` to also show MIME type changes, removed descriptors, and other per-file details:

```bash
python3 eaf_cleaner.py eaf_files --dry-run --verbose
```

Preview full line-level changes:

```bash
python3 eaf_cleaner.py eaf_files --dry-run --verbose --show-diff
```

After review, replace original files automatically (only if all files succeed):

```bash
python3 eaf_cleaner.py eaf_files --replace-originals --verbose
```

Optional flags:

- `--dry-run` to preview actions without writing files
- `--media-types wav,mp3,...` to choose which linked media types the script may keep or create; default is `wav`
- `--multi-type-policy {single,preserve,ask}` to decide whether files with multiple allowed media types keep only the first configured type, preserve each file's existing allowed types, or prompt once for a run-wide choice
- `--output-dir /path/to/output` to choose a custom output location
- `--output-mode {mirrored-root,source-folder}` to choose output placement strategy
- `--source-output-subdir NAME` to change the subfolder name used by `source-folder` mode
- `--replace-originals` to overwrite source files only after a full successful run (no failures); cannot be used with `--dry-run`
- `--verbose` to show per-file change details
- `--show-diff` to print unified diffs (use with `--verbose`)

Notes:

- In `source-folder` mode, `--output-dir` is not used.
- `--replace-originals` is applied only after validation across all files passes.
- In `single` mode, only the first media type from `--media-types` is kept.
- In `preserve` mode, each file keeps the allowed media types it already has; if none are present, the first configured media type is used.
- `ask` mode requires an interactive terminal; for non-interactive runs, use `single` or `preserve`.
- Supported media types are: `avi`, `m4a`, `mov`, `mp3`, `mp4`, `mpeg`, `mpg`, `wav`.
