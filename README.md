# eaf-cleaner

`eaf_cleaner.py` cleans ELAN `.eaf` media links for portability.
It finds `.eaf` files recursively, keeps exactly one matching `.wav` `MEDIA_DESCRIPTOR`, and sets both `MEDIA_URL` and `RELATIVE_MEDIA_URL` to `./<wav-file-name>`.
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

Custom output root:

```bash
python3 eaf_cleaner.py eaf_files --output-dir /tmp/eaf-cleaned
```

Write output under each source file folder as `output/<file>.eaf`:

```bash
python3 eaf_cleaner.py eaf_files --output-mode source-folder
```

Preview changes with per-file details:

```bash
python3 eaf_cleaner.py eaf_files --dry-run --verbose
```

If a file has no matching `MEDIA_DESCRIPTOR`, the script prints the `MEDIA_URL` and `RELATIVE_MEDIA_URL` values it found to help with debugging.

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
- `--output-dir /path/to/output` to choose a custom output location
- `--output-mode {mirrored-root,source-folder}` to choose output placement strategy
- `--source-output-subdir NAME` to change the subfolder name used by `source-folder` mode
- `--replace-originals` to overwrite source files only after a full successful run (no failures); cannot be used with `--dry-run`
- `--verbose` to show per-file change details
- `--show-diff` to print unified diffs (use with `--verbose`)
- `--wav-pattern 'REGEX'` to override the default `.wav` filename pattern

Notes:

- In `source-folder` mode, `--output-dir` is not used.
- `--replace-originals` is applied only after validation across all files passes.
