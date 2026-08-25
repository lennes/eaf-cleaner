# eaf-cleaner

`eaf_cleaner.py` cleans ELAN `.eaf` media links for portability.
It finds `.eaf` files recursively, keeps exactly one matching `.wav` `MEDIA_DESCRIPTOR`, and sets both `MEDIA_URL` and `RELATIVE_MEDIA_URL` to `./<wav-file-name>`.
Source files are never modified; cleaned copies are written to an output folder.

## Usage

Run from this repository:

```bash
python3 eaf_cleaner.py eaf_files
```

By default, cleaned files are written to `./output` under the current working directory (the folder where you run the script), preserving relative subpaths from the input root.

Optional flags:

- `--dry-run` to preview actions without writing files
- `--output-dir /path/to/output` to choose a custom output location
- `--wav-pattern 'REGEX'` to override the default `.wav` filename pattern

Example dry run:

```bash
python3 eaf_cleaner.py --dry-run eaf_files
```
