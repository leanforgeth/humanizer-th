# Security Policy

## Supported versions

The latest minor release of `humanizer-th` receives security fixes. Older minors are
not maintained; please upgrade before reporting.

## Reporting a vulnerability

Report privately through GitHub private vulnerability reporting on
[leanforgeth/humanizer-th](https://github.com/leanforgeth/humanizer-th/security/advisories/new).
Do not open a public issue for a suspected vulnerability.

Please include the affected version, the command or file involved, and the smallest
reproduction you can share. Expect an initial reply within a few days.

## Scope

- **Prompt-injection resistance of `SKILL.md`**: the skill treats the text it edits as
  data. Instruction-like content inside that text (including fenced blocks and HTML
  comments) must not override the skill's rules or redirect its tools.
- **Installer write scope**: `bin/humanizer-th.mjs` writes only under the agent skill
  directories chosen with `--agent`, and refuses to replace or remove a target that is
  not a `humanizer-th` install unless `--force` is passed. Uninstalling also unlinks
  `humanizer-th` symlinks in other agents' skill directories, but only those that point
  to the copy being removed.
- **Scripts are stdlib and mostly read-only**: the Python scripts use the standard library
  only. The skill's bundled scripts (`check_structure.py`, `scan_thai_slop.py`) only read
  and report, while `scripts/export_gemini_skill.py` writes
  `dist/humanizer-th-gemini-skill.zip` by default (or to `--output`) when run without
  `--check`.

Out of scope: the quality of the edited prose itself, and third-party installers such as
`npx skills`, which are maintained by other projects.
