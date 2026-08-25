---
description: Global recommendations for automated multi-document updates
---

When implementing scripts or tools that automatically modify several documents/files, follow these defaults:

- Provide a `--dry-run` mode that performs full validation and reports planned changes without writing files.
- Provide verbose output (`--verbose`) with per-file change details; include optional diff output when feasible.
- Make output location configurable (for example `--output-dir` and/or mode flags), with a safe default that does not overwrite sources.
- If offering source replacement, gate it behind an explicit opt-in flag and only perform replacement after a fully successful run (no file-level failures).
- Update [README.md](/Users/lennes/Documents/GitHub/eaf-cleaner/README.md) whenever repository changes affect overall functionality, CLI behavior, defaults, or instructions for use.
