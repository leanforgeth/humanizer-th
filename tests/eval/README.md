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

## Measured Results for 1.3.0

Baseline `v1.2.0` against the 1.3.0 skill text on the `gate` split: 61 items and 340 seeded defects per run. Subjects were fresh subagent sessions of Claude Haiku 5.5 and Claude Sonnet 5.6 that had never read `items.json`.

| Condition | Model | Runs per side | Residual in 1.2.0 | Residual in 1.3.0 | Reduction | 90% interval | `compare` |
|---|---|---|---|---|---|---|---|
| `core` | Haiku | 2 | 70/680 | 33/680 | 52.9% | 36.5% to 67.2% | PASS at `--target 0.40` |
| `core` | Sonnet | 1 | 16/340 | 4/340 | 75.0% | 38.9% to 95.7% | PASS at `--target 0.40` |
| `full` | Sonnet | 1 | 9/340 | 2/340 | 77.8% | 37.5% to 100.0% | PASS as a "not worse" check |

Guards as averages per run, 1.2.0 then 1.3.0:

| Guard | `core` Haiku | `core` Sonnet | `full` Sonnet |
|---|---|---|---|
| `unresolved` | 9.0, 7.5 | 1, 2 | 2, 1 |
| `facts_missing` | 0, 0 | 0, 0 | 0, 0 |
| `keep_missing` | 24.5, 14.0 | 11, 2 | 1, 1 |
| `overedit` | 7, 5 | 4, 1 | 1, 0 |
| `length_flags` | 1.0, 0.5 | 1, 0 | 0, 0 |
| `write_terms_missing` | 2.0, 0.5 | 0, 0 | 0, 0 |

`forbid_hits` and `write_structures` were 0 in every run.

Limits of this measurement:

- **Not a held-out result.** The `gate` split guided four rounds of changes to the skill text. Feedback was limited to defect patterns, and no gate input or answer-key token was added to the skill as a new example, but the split is no longer unseen data.
- **Answer keys were corrected after runs.** Four commits (`75f793e`, `148de27`, `bcde7e8`, `a2060b6`) relaxed keys that rejected a correct answer, each for both sides. The reduction figures are the same under every version of the keys, but two guard outcomes are not. Without the `bcde7e8` change the `core` Sonnet comparison fails `unresolved` (3 against 1), because the key accepted `abstract syntax tree (AST)` but not `abstract syntax tree`. Without both count-key changes (`148de27` and `a2060b6`) the `core` Haiku comparison fails `facts_missing` (1.5 against 0), because each key required the source's classifier after the number and rejected the same count attached to the noun (`7 สถานี` for `สถานี 7 จุด`).
- **Run-to-run spread is large.** With seed 1 alone Haiku gives 35.5% (31 to 20), below the 40% target; with seed 2 alone it gives 66.7% (39 to 13). The 52.9% in the table pools both seeds.
- **Low headroom on Sonnet.** 1.2.0 leaves 16 and 9 defects, so both Sonnet intervals are wide and each rests on one run per side. The `core` Sonnet `unresolved` guard sits at its limit.
- **Models covered.** Only Haiku and Sonnet were measured, not larger models or models from other vendors.
- **Known gaps in 1.3.0.** With `SKILL.md` alone both models can leave wrong spoken-number forms that `registers-and-voice.md` covers: of the four seeded in one script item, Haiku left all four in one of its two runs under both versions, and Sonnet left two under 1.3.0 and none under 1.2.0. Haiku still leaves or mis-replaces part of the term calques (14 of 230 left over two runs, against 21 for 1.2.0). Sonnet handled one calque of `middleware` worse than under 1.2.0: a wrong term in `core`, left unchanged in `full`.

Run folders are not stored in the repository.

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
