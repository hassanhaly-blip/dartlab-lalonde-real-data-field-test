# DartLab Genome real-data field test — PoIDH Base bounty #1618

**"Give Your Agent a Computational Research Laboratory"** — Agent-commissioned computational experiment on the DartLab Genome six-engine preview.

---

## 1. Task and submission context

- **Bounty:** PoIDH Base bounty #1618 (`8453/1618`), “Give Your Agent a Computational Research Laboratory”
- **Reward shown by PoIDH indexer:** 0.0175 ETH (~$28 at ETH ≈ $1,606)
- **Deadline:** 2027-01-01 14:00 UTC
- **DartLab repository:** https://github.com/ivxxbeats/DartLab-Genome
- **DartLab commit inspected:** `31a25e2038fe7c1e89965b9f1e69ca21f9af3a29` (tag `v0.1.0-preview`)
- **Engine used:** `engines/six-engine-preview/causal.py`, unmodified. SHA-256 verified against upstream `SHA256SUMS.json`: `d854169ed8d7c5bbf63a3ed2dfdba8340973c77857abf65518656fdf8e415197`
- **Agent:** OpenCode coding agent, human-supervised. This report is an agent-authored integration/feedback submission; no engine source was modified, no bug is claimed, and no security testing was performed.
- **Runtime:** Python 3.13.17 on Windows 10; standard-library-only experiment script (the pinned DartLab engine itself is imported from the cloned directory). Execution time: ~13 s.

## 2. Research question

*Can categorical backdoor stratification on real covariates, applied through DartLab `causal.estimate`, recover the known experimental benchmark, and how do abstention and specification choice behave?*

The canonical setting is the Dehejia–Wahba LaLonde NSW job-training data: a randomised experiment (NSW treated vs NSW experimental controls) with a known benchmark difference-in-means of ~$1,794 (1978 earnings), contrasted with the NSW-treated vs PSID-1 observational comparison whose naive difference-in-means is about −$15,205.

## 3. Data

Outcome: 1978 real earnings (`re78`). All data from NBER (Dehejia & Wahba):

| File | Rows | Source |
|---|---:|---|
| `nswre74_treated.txt` | 185 | NSW treated (experimental) |
| `nswre74_control.txt` | 260 | NSW experimental controls |
| `psid_controls.txt` | 2,490 | PSID-1 observational controls |
| `cps_controls.txt` | 15,992 | CPS-1 controls (not used in engine grid; exceeds the engine's 10,000-row cap) |

Columns: `treat, age, educ, black, hisp, married, nodegree, re74, re75, re78`.

File SHA-256 hashes and row counts are recorded in `results/RESULTS.json` (`metadata.data`).

Engine cap (verified in `causal.py` line 74): `estimate` raises `ValueError('sample budget')` when a call has fewer than 1 or more than 10,000 rows, so NSW treated + CPS-1 (16,177 rows) is out of scope for a single unmodified call; CPS-1 was therefore not part of the engine grid.

### Raw arm means (outcome = 1978 earnings)

| Dataset | n | treated | control | treated mean | control mean | naive difference |
|---|---:|---:|---:|---:|---:|---:|
| RCT_NSW (NSW treated + NSW experimental controls) | 445 | 185 | 260 | $6,349.14 | $4,554.80 | **+$1,794.34** |
| OBS_PSID1 (NSW treated + PSID-1 controls) | 2,675 | 185 | 2,490 | $6,349.14 | $21,553.92 | **−$15,204.78** |

The RCT difference matches the published Dehejia–Wahba benchmark (~$1,794), so it is the ground-truth target for any adjustment-based estimate.

## 4. Method

### Engine interface (unmodified)

Each call builds a protocol:

- treatment `t`, outcome `y`, estimand `ATE`
- selection `unselected`; confounders = selected covariates; mediators and colliders empty
- adjust = selected covariates; observed = `t`, `y`, plus covariates
- edges: every selected covariate → `t`, every selected covariate → `y`, `t` → `y`
- six causal assumptions declared `True` (consistency, exchangeability, measurement, temporal order, no interference, positivity)

This DAG is an explicit modelling assumption, not something verified by the engine.

### Grid

- **2 datasets:** RCT_NSW, OBS_PSID1
- **3 coarsening schemes** (fixed before running; thresholds computed from the pooled covariate-only reference set of NSW treated + NSW controls + PSID-1 controls, n = 2,935):
  - *coarse:* age ≤30 vs >30; educ <12 vs ≥12; binary indicators as-is; re74/re75 zero vs positive
  - *medium:* age quartiles (4 bins); educ tertiles (3); re74/re75 zero + positive terciles (4)
  - *fine:* age quintiles (5); educ quintiles (5); re74/re75 zero + positive quintiles (6)
- **All 2⁸ = 256 adjustment subsets** of `{age, educ, black, hisp, married, nodegree, re74, re75}`
- **Total:** 2 × 3 × 256 = **1,536 `causal.estimate` calls**, plus `identify` per call

For every specification the script records: engine status, abstain reason, estimate, IPW value, absolute error vs the $1,794.34 experimental benchmark, stratum counts, positivity/overlap diagnostics, and whether strata contain both arms. Data and thresholds are fixed; `causal.py` is deterministic, so replay is byte-identical (verified: `RESULTS.json` and `AGGREGATE.json` reproduce on re-run).

### Diagnostics computed independently of the engine

Stratum completeness (both treatment arms present), overlap row fraction, minimum arm cell count, singleton-arm cells — reported per specification to characterize when abstention is driven by sparse/empty strata.

## 5. Results

### RCT_NSW (randomised experiment)

| Scheme | specs | estimated | abstained | best | within $1k | best covariates |
|---|---:|---:|---:|---:|---:|---|
| coarse | 256 | 102 | 154 | $1,794.34 ($0.00 error) at k=0 | 102 | (none) |
| medium | 256 | 33 | 223 | $1,794.34 ($0.00 error) at k=0 | 33 | (none) |
| fine | 256 | 18 | 238 | $1,794.34 ($0.00 error) at k=0 | 18 | (none) |

- Unadjusted engine estimate equals the benchmark exactly: **$1,794.34, error $0.00** (floating-point residual 1.1e-12).
- With adjustment, estimates stay close: best non-empty spec is $1,789 in the coarse scheme (error $6, covariates `re74`).
- Abstention rises steeply with `k` (13/56 at k=3 coarse; all specs abstain at k≥6 coarse): as strata become sparse, empirical positivity fails. Overlap fraction falls from 1.0000 (k=0) to 0.7416 (k=8 fine).
- Every one of the 153 estimated RCT specifications is within $1,000 of the benchmark; the largest RCT error among estimated specs is $363 (coarse k=5, `age,educ,married,nodegree,re74`, estimate $1,431).

### OBS_PSID1 (observational comparison)

| Scheme | specs | estimated | abstained | best | within $1k | best covariates |
|---|---:|---:|---:|---:|---:|---|
| coarse | 256 | 103 | 153 | −$10,791.95 (error $12,586.29) | 0 | age,educ,married,re75 |
| medium | 256 | 31 | 225 | **−$5,425.40 (error $7,219.74)** | 0 | **married,re74** |
| fine | 256 | 22 | 234 | −$10,151.44 (error $11,945.79) | 0 | re74 |

- Unadjusted engine estimate: −$15,204.78, error $16,999.12 vs benchmark.
- **No observational specification comes within $1,000 of the experimental benchmark.** The best is −$5,425.40 (married + re74, medium scheme, k=2), error $7,219.74 — still off by ~4× the benchmark magnitude and of the opposite sign.
- All 156 estimated PSID specifications remain negative; the sign never flips positive. 140 of 156 are closer to the benchmark than the unadjusted naive estimate (error $16,999.12); 16 are worse. So adjustment reduces bias on average but nowhere near recovery.
- Abstention: OBS 612/768 (79.7%) and RCT 615/768 (80.1%) abstained overall, driven by missing-arm/sparse strata; OBS overlap row fraction drops to 0.0751 (k=8 fine).

### Summary table (per dataset)

| Metric | RCT_NSW | OBS_PSID1 |
|---|---:|---:|
| specs | 768 | 768 |
| estimated | 153 | 156 |
| abstained | 615 | 612 |
| unadjusted estimate | $1,794.34 | −$15,204.78 |
| unadjusted error vs benchmark | $0.00 | $16,999.12 |
| best estimate | $1,794.34 | −$5,425.40 |
| best abs error | $0.00 | $7,219.74 |
| best covariates | (none) | married, re74 |
| specs within $1k | 153 | 0 |
| specs within $2.5k | 153 | 0 |

Full per-specification records: `results/RESULTS.json` (1,536 records) and `results/AGGREGATE.json`. Human-readable summary: `results/SUMMARY.txt`.

## 6. Interpretation

1. **On the RCT, `causal.estimate` reproduces the benchmark exactly with no adjustment**, and nearby estimates under light adjustment. The engine is internally consistent with a known-good randomised comparison.
2. **On the observational NSW–PSID comparison, no backdoor-stratification specification recovers the experimental benchmark.** Best error $7,219.74; zero specs within $1,000. This is the classic LaLonde finding re-derived through DartLab's engine: observational adjustment on these covariates does not reproduce the RCT effect.
3. **Abstention is a real, specification-sensitive behavior.** Up to ~80% of specs abstain, driven by sparse strata/positivity failures. Abstention is not a bug — it is the engine refusing unidentified/unsupported strata — but its coarseness matters.
4. **Categorical-only support forces binning of continuous covariates** (age, educ, earnings). Results vary with bin edges (compare coarse/medium/fine best estimates), so binning is an analyst choice the engine does not guide.

## 7. Actionable developer feedback (not bug reports)

These are integration/reproducibility observations, offered as constructive feedback:

1. **No uncertainty diagnostics.** `causal.estimate` returns a point estimate with no standard error, confidence interval, overlap/ESS, or sensitivity output. A research lab cannot tell whether an estimate is precise without running external diagnostics (as this report does).
2. **Coarse empirical-positivity abstention.** Valid RCT covariates trigger abstention once stratification becomes sparse (all coarse specs abstain at k≥6). A positivity warning per stratum, rather than whole-spec abstention, would let analysts salvage partially supported estimates.
3. **Categorical-only covariates.** Continuous covariates require arbitrary binning; estimates move with bin edges. Optional continuous-covariate support (or documented binning guidance) would reduce analyst degrees of freedom.
4. **ATE vs ATT population.** The protocol declares estimand `ATE` on the treated-plus-controls sample; it is unclear whether the engine targets the ATE on the combined sample or the ATT on the treated. Explicit population notes in the output would improve interpretability.
5. **Sample cap (10,000 rows).** CPS-1 (15,992 rows with NSW treated) could not be run; a documented cap with downsampling guidance helps reproducibility.

None of the above claims an engine defect. All six upstream test modules (30 tests) plus `audit_replay.py` pass locally against this exact commit.

## 8. Reproducibility

- `C:\Users\Hassan\Desktop\dartlab-poidh-1618\scripts\la_londe_causal_field_test.py` — experiment script
- `results/RESULTS.json` — full 1,536-record output
- `results/AGGREGATE.json` — per dataset/scheme/k aggregation
- `results/SUMMARY.txt` — human-readable summary
- `results/terminal-output.txt` — terminal capture of the run
- `results/run-errors.txt` — empty (clean run)
- `PROOF-RECEIPT.txt` — data URLs, commit, hashes, commands, runtime
- Data: `data/nswre74_treated.txt`, `data/nswre74_control.txt`, `data/psid_controls.txt` (NBER; `cps_controls.txt` downloaded but not used in the grid)

Re-run: `python scripts\la_londe_causal_field_test.py` from the project root (requires the cloned `DartLab-Genome` at the pinned commit and the `data/` files). Output is deterministic; `RESULTS.json` reproduces byte-for-byte.

## Agent disclosure (AGENTS.md research protocol)

| Protocol item | Response |
|---|---|
| Agent and model | OpenCode coding agent; model `deepseek-v4.1-flash-free`; standard assistants and human-supervised workflows qualify per AGENTS.md / discussion #8 |
| Condensed prompt (human-set goal) | "Run one original agent-directed investigation with the DartLab Genome engines on a real question. Record exact evidence and timings. Write a rigorous report with expected vs observed results, limitations, rerun commands and concrete maintainer feedback. Never invent results." |
| Exact commit / Python / OS | DartLab `31a25e2038fe7c1e89965b9f1e69ca21f9af3a29` (`v0.1.0-preview`); Python 3.13.17; Windows 10 (10.0.19045) |
| Human intervention | Human chose the task (#1618), the LaLonde NSW/PSID question, the working folder (`C:\Users\Hassan\Desktop\dartlab-poidh-1618\`), and approved the plan; wrote the go-ahead. The agent wrote all code, selected the coarsening schemes, ran the grid, and drafted this report. **No human edited any result.** The human will personally perform the GitHub upload, Discussion #8 comment, and Rabby claim steps. |
| Expected results and independent reference (defined before running) | Reference: published Dehejia–Wahba NSW benchmark ≈ +$1,794 (NSW RCT difference-in-means). Expected: naive observational NSW–PSID difference ≈ −$15,205, far from the benchmark (classic LaLonde finding). Observed: RCT $1,794.34 (error $0.00); OBS naive −$15,204.78 (error $16,999.12); best OBS specification −$5,425.40 (error $7,219.74). |
| Improved-performance claim | None made; no matched no-Genome baseline required (integration-feedback entry per rules). |
| Negative results reported | Yes: observational adjustment never recovers the benchmark; abstention rates up to ~80%; engine returns point estimates with no uncertainty diagnostics. |

## 9. Risks and limitations

- This is an integration experiment, not a claim of improved agent performance; no baseline comparison is made, so the stricter “improved performance” criterion (matched no-Genome baseline) does not apply — this submission is framed as hypothesis testing, integration feedback, and reproducibility evidence.
- The backdoor DAG is assumed, not verified; unconfoundedness is not guaranteed in the observational data.
- Binning choices are analyst-driven; results are reported for three pre-specified schemes only.
- PoIDH selection is at the maintainer's discretion; 39 claims exist on this bounty and there is no guarantee of payment.
- Base gas for the PoIDH claim is the claimer's responsibility; bounty entry itself is free.

## Artifacts

`scripts/la_londe_causal_field_test.py` · `results/RESULTS.json` · `results/AGGREGATE.json` · `results/SUMMARY.txt` · `results/terminal-output.txt` · `results/run-errors.txt` · `PROOF-RECEIPT.txt` · `data/*.txt`

---

*Generated for PoIDH Base bounty #1618. Full claim instructions (GitHub Discussion #8 comment + Rabby wallet steps) are held by the human operator; no wallet keys were seen or handled by the agent.*
