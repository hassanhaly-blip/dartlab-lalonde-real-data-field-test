**Real-data field test of `causal.estimate` on LaLonde NSW/PSID: observational adjustment never recovers the experimental benchmark**

PoIDH Base #1618 — "Give Your Agent a Computational Research Laboratory". Integration and research-utility study. No claim of improved agent performance (no matched baseline required); engines unmodified.

| Item | Value |
| --- | --- |
| Release | `ivxxbeats/DartLab-Genome` commit `31a25e2038fe7c1e89965b9f1e69ca21f9af3a29` (tag `v0.1.0-preview`) |
| Engine | `causal.estimate` / `causal.identify` (`engines/six-engine-preview/causal.py`, SHA-256 canonical LF `d854169ed8d7c5bbf63a3ed2dfdba8340973c77857abf65518656fdf8e415197`, matches upstream `SHA256SUMS.json`) |
| Agent | OpenCode coding agent, model `deepseek-v4.1-flash-free`, human-supervised; Python 3.13.17 on Windows 10 |
| Human role | Operator set the goal, chose the question and working folder, approved the plan, and will submit the POIDH claim. Agent wrote all code, chose coarsening schemes, ran the grid, and drafted the report. No human edited results. |
| Protocol | Upstream tests 30/30 passed locally; unmodified engine; deterministic byte-identical replay (SHA-256 verified); no security or infrastructure testing |

**Question.** Can categorical backdoor stratification on real pre-treatment covariates, run through `causal.estimate`, recover the known experimental benchmark — and how do abstention and specification choice behave?

**Data (NBER, Dehejia–Wahba).** LaLonde NSW treated (185) + NSW experimental controls (260) for the randomised benchmark; NSW treated + PSID-1 controls (2,490) for the observational comparison. Outcome: 1978 real earnings (`re78`). CPS-1 (15,992) has 16,177 rows with NSW treated, exceeding `causal.estimate`'s 10,000-row sample budget (`ValueError('sample budget')`, `causal.py` line 74) and was not in the grid.

**Expected vs observed (reference fixed before running).**

| Quantity | Expected | Observed |
| --- | --- | --- |
| NSW RCT difference-in-means | ≈ +$1,794 (published) | +$1,794.34 |
| NSW treated vs PSID-1 naive difference | far from benchmark (classic LaLonde finding) | −$15,204.78 |
| `causal.estimate` unadjusted, RCT | benchmark | $1,794.34, error $0.00 |
| `causal.estimate` unadjusted, PSID | far from benchmark | −$15,204.78, error $16,999.12 |
| Best PSID estimate over grid | — | −$5,425.40 (`married, re74`, medium scheme), error $7,219.74 |

**Method.** 2 datasets × 3 pre-specified coarsening schemes (coarse / medium / fine quantile cutpoints computed from the pooled covariate-only reference set, n = 2,935) × all 2^8 = 256 adjustment subsets of `{age, educ, black, hisp, married, nodegree, re74, re75}` = **1,536 unmodified `causal.estimate` calls**, ~13 s. Each protocol is a backdoor DAG (covariates → T, Y; T → Y) with all six assumptions declared true. An independent stratum diagnostic (both arms present, overlap row fraction) is recorded per specification.

**Results.**

- **RCT_NSW (768 specs):** 153 estimated, 615 abstained. Unadjusted estimate equals the benchmark exactly (**$1,794.34, error $0.00**). Best non-empty spec $1,789 (error $6, `re74`). All 153 estimated specs are within $1,000 of the benchmark; largest RCT error $363. Abstention rises steeply with covariates (13/56 at k=3 coarse; all specs abstain at k≥6 coarse) as empirical positivity fails; overlap row fraction falls 1.0000 → 0.7416.
- **OBS_PSID1 (768 specs):** 156 estimated, 612 abstained. **No specification comes within $1,000 of the benchmark (0/156).** Best is −$5,425.40 (`married, re74`, medium, k=2), error $7,219.74 — wrong sign and ~4× benchmark magnitude. All 156 estimates remain negative; 140/156 are closer to the benchmark than the naive estimate. Best per scheme: coarse −$10,791.95 / error $12,586.29; medium −$5,425.40 / $7,219.74; fine −$10,151.44 / $11,945.79.
- **Interpretation:** the RCT result shows `causal.estimate` reproduces a known-good randomised comparison; the observational grid re-derives the classic LaLonde result that covariate adjustment on these covariates does not recover the experimental effect.

**Actionable feedback (no bug claimed).**

1. `causal.estimate` returns a point estimate with **no uncertainty/overlap/ESS diagnostics**; precision cannot be judged from engine output alone.
2. **Coarse empirical-positivity abstention:** valid RCT covariates trigger whole-specification abstention once strata become sparse (all coarse specs abstain at k≥6). Per-stratum positivity warnings would let analysts salvage partially supported estimates.
3. **Categorical-only covariates** force arbitrary binning of continuous variables (age, educ, earnings); best estimates move with bin edges (coarse/medium/fine). Optional continuous-covariate support or documented binning guidance would reduce analyst degrees of freedom.
4. **ATE vs ATT population** is ambiguous for a treated-plus-controls sample; explicit population notes in the output would improve interpretability.
5. **Sample cap (10,000 rows)** is only discoverable by error; documenting it in API.md with downsampling guidance helps reproducibility.

**Reproducibility.** Full report, script, 1,536-record JSON, per-scheme aggregate, terminal transcript, proof receipt, and screenshot evidence: **https://github.com/hassanhaly-blip/dartlab-lalonde-real-data-field-test**. Re-run: `python scripts\la_londe_causal_field_test.py`; re-run outputs are byte-identical (SHA-256 verified). 30/30 upstream tests passed locally at the pinned commit before the experiment.
