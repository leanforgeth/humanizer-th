# `humanizer-th` Evaluation Benchmark

Offline, deterministic benchmark for measuring how well an agent edits or writes Thai text under `humanizer-th`. Runs with Python 3.9+ standard library only; no model calls and no network access.

## Scope and Limitations

- **What it measures:** Regex-counted removal of seeded defects (over-translated Thai tech calques, docs-English sentence structures, catalog AI tells, and punctuation errors), retention of protected facts and wording, non-over-editing of clean `noop` texts, and natural Thai tech-term usage in write/translate tasks.
- **What it does not measure:** Overall prose beauty, editorial creativity, or AI authorship. It is not an AI detector.
- **Synthetic inputs:** Every item is authored for controlled testing rather than sampled from live traffic.
- **Contamination rule:** Any model or session that has already read `tests/eval/items.json` is not a valid evaluation subject.

## Conditions

| Condition | Skill files copied into run folder | What it tests |
|---|---|---|
| `bare` | None | Model baseline without `humanizer-th` |
| `core` | `SKILL.md` only | Performance when an agent reads only the entry file |
| `full` | `SKILL.md` and `references/` (never `scripts/`) | Full skill with reference guides |

## Full Round on Two Versions

Example: compare `v1.2.0` (baseline) against the current working tree (candidate) on the `gate` split under `core`.

1. **Prepare isolated run folders** (repeat with different `--seed` values or separate `--out` paths for multiple runs per side):

```sh
python3 tests/eval/bench.py prepare --condition core --ref v1.2.0 \
  --out /tmp/eval/base-core-1 --split gate --seed 1 --label v1.2.0-core-1

python3 tests/eval/bench.py prepare --condition core --skill-dir skills/humanizer-th \
  --out /tmp/eval/cand-core-1 --split gate --seed 1 --label cand-core-1
```

Use `--chunk-size N` (for example `--chunk-size 20`) if you want to split large runs into `part1/`, `part2/`, and so on.

2. **Hand each brief to the agent under test:**

Give the agent the exact contents of `<run-dir>/part<k>/brief.md` in a clean session. Do not pass `items.json` or extra repo context. The brief uses absolute paths and instructs the agent to read only the listed files and write the final outputs to `<run-dir>/part<k>/out.md` using `[ID]` markers.

3. **Score each completed run:**

```sh
python3 tests/eval/bench.py score /tmp/eval/base-core-1 /tmp/eval/cand-core-1
```

This writes `<run-dir>/score.json` for every run and prints one summary line per run. Pass `--json` to print machine-readable JSON to stdout.

4. **Compare baseline vs. candidate and run the gate:**

```sh
python3 tests/eval/bench.py compare \
  --base /tmp/eval/base-core-1 \
  --cand /tmp/eval/cand-core-1 \
  --target 0.40 \
  --guard-slack 1.0 \
  --seed 0
```

Pass multiple run directories after `--base` and `--cand` to pool repeated runs. `compare` always re-scores each run directory and prints pooled `By category` and `By kind` reduction tables alongside the headline gate and guards. Exit codes: `0` on `GATE: PASS`, `1` on `GATE: FAIL`, `2` on input errors (such as mismatched item sets or changed inputs).

## Run Integrity

- Inputs are locked when `prepare` writes `<part>/input.md` and records `items_sha256` in `manifest.json`.
- Before scoring, `score` rebuilds each chunk's expected `input.md` from `items.json` and compares it with the stored copy. If any input or label changed since `prepare`, `score` exits with code `2` and names the first differing item.
- Answer keys (`defects`, `facts`, `keep`, `forbid`, `expect_terms`, `structures`) may be corrected after a run without re-running the agent. When `items.json` has a different sha256 than recorded at prepare time while all inputs still match, scoring succeeds with `keys_changed: true` in `score.json` and `keys_changed=yes` on the summary line.
- `compare` always re-scores every run directory rather than trusting an older `score.json`.

## Gate Definition

- **Pooling:** All runs on each side are pooled. Both sides must cover the exact same set of item IDs.
- **Reduction:** `residual_rate = total_residual / total_seeded`, and `reduction = 1 - cand_rate / base_rate`.
  - If `base_rate == 0`, the gate fails with `no headroom`.
  - If baseline total residual is under 40, `compare` prints a low-headroom warning because the confidence interval will be wide.
- **Confidence interval:** 90% percentile bootstrap interval over items (2,000 resamples with replacement using `--seed`).
- **Pass criteria:**
  1. `reduction >= --target`.
  2. Bootstrap lower bound `> 0` (skipped when `--target < 0`, for "not worse than" regression checks).
  3. All eight guards pass.

## Reading Guard Lists and Findings

`compare` checks eight guard metrics as averages per run:

- `unresolved`: term defects removed without matching any acceptable replacement in `accept`.
- `facts_missing`: dropped or altered numbers, operators, conditions, or uncertainty markers.
- `keep_missing`: dropped protected Thai terms, quotes, polite particles, or author-voice markers.
- `forbid_hits`: unwanted English overshoot or forbidden context swaps.
- `overedit`: `noop` items with whitespace-normalized `SequenceMatcher` similarity below `0.93`.
- `length_flags`: edit items whose output length falls outside `0.70x–1.40x` of the gold length.
- `write_terms_missing`: expected dev English terms missing from write-mode outputs.
- `write_structures`: translationese structures (from `items.json["structures"]`) appearing in write-mode outputs.

A guard fails when `cand_avg - base_avg > --guard-slack`. Whenever any guard gets worse (`cand_avg > base_avg`), `compare` prints the affected item IDs. Open `<run-dir>/score.json` and inspect `findings` and `per_item[<id>]` to see the exact defect, fact, keep, or forbid keys behind each count.

## Adding an Item

1. Add the entry to `tests/eval/items.json` with a unique ID (`E###` for edit, `W###` for write) and `split` set to `"dev"` or `"gate"`.
2. Write natural Thai in `gold` and seed only unambiguous defects that a careful Thai editor would fix in that register.
3. Make sure every defect `find` matches its input exactly `count` times and uses a short core pattern that still matches when a defect is only reworded.
4. Change only what a defect key covers in `gold` (no extra synonym swaps), and keep `noop` items fully clean Thai with `gold == input`.
5. For every `term` defect, include an `accept` regex covering the English term, common short forms, and valid Thai-dev equivalents; wrap short Latin words with `(?<![A-Za-z])...(?![A-Za-z])` instead of `\b`.
6. Add at least two `facts` to every item with defects, plus `keep`/`forbid` traps where natural.
7. Keep gate inputs free of 25-character overlaps with `skills/humanizer-th/` and `tests/fixtures/cases.json`, and keep `tech_unlisted` term regexes from matching anywhere under `skills/humanizer-th/`.
8. Run the offline test suite to verify every schema, regex, `gold`, slop-scanner, and leak-guard check:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```
