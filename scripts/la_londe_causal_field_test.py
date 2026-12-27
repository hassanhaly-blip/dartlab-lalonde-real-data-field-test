#!/usr/bin/env python3
"""Real-data field test of DartLab Genome causal.estimate on LaLonde NSW/PSID.

Agent-directed experiment for PoIDH Base bounty #1618 (DartLab Genome).
Standard-library only at runtime, except that the pinned DartLab engine itself
is imported from the cloned public engine directory.

The script:
  1. Parses the canonical NBER Dehejia-Wahba NSW experimental files and the
     PSID-1 observational comparison file.
  2. Reproduces the experimental benchmark and the observational naive
     difference-in-means.
  3. Enumerates all 2^8 adjustment subsets of eight pre-treatment covariates
     under three fixed coarsening schemes (coarse, medium, fine).
  4. Calls the unmodified DartLab causal.estimate() on both the randomised
     experiment (NSW treated + NSW experimental controls) and the observational
     comparison (NSW treated + PSID-1 controls).
  5. Writes deterministic JSON artifacts and a text summary.

No engine source is modified. No network access is used by this script; the
data must already be in ../data and the engine in ../DartLab-Genome.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import platform
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = ROOT / "DartLab-Genome" / "engines" / "six-engine-preview"
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"

sys.path.insert(0, str(ENGINE_DIR))
from causal import estimate, identify  # noqa: E402

COMMIT = "31a25e2038fe7c1e89965b9f1e69ca21f9af3a29"
TAG = "v0.1.0-preview"
COLUMNS = ["treat", "age", "educ", "black", "hisp", "married", "nodegree", "re74", "re75", "re78"]
INTEGER_COLUMNS = {"treat", "age", "educ", "black", "hisp", "married", "nodegree"}
COVARIATES = ["age", "educ", "black", "hisp", "married", "nodegree", "re74", "re75"]
ASSUMPTIONS = ["consistency", "exchangeability", "measurement", "temporal_order", "no_interference", "positivity"]
CANONICAL_BENCHMARK = 1794.0
ROW_CAP = 10000
DATA_FILES = {
    "nswre74_treated.txt": 185,
    "nswre74_control.txt": 260,
    "psid_controls.txt": 2490,
    "cps_controls.txt": 15992,
}
DATASETS = ["RCT_NSW", "OBS_PSID1"]
SCHEMES = ["coarse", "medium", "fine"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, normalize_crlf: bool = False) -> str:
    data = path.read_bytes()
    if normalize_crlf:
        data = data.replace(b"\r\n", b"\n")
    return sha256_bytes(data)


def parse_nber(path: Path, expected_rows: int) -> list[dict]:
    rows: list[dict] = []
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            parts = line.split()
            if not parts:
                continue
            if len(parts) != 10:
                raise ValueError(f"{path.name}:{lineno}: expected 10 fields, got {len(parts)}")
            vals = [float(p) for p in parts]
            if any(not math.isfinite(v) for v in vals):
                raise ValueError(f"{path.name}:{lineno}: non-finite value")
            row: dict = {}
            for name, val in zip(COLUMNS, vals):
                if name in INTEGER_COLUMNS:
                    iv = int(round(val))
                    if abs(val - iv) > 1e-6:
                        raise ValueError(f"{path.name}:{lineno}:{name}: non-integer value {val}")
                    row[name] = iv
                else:
                    # Earnings columns (re74, re75, re78) can carry cents
                    # (e.g. 2027.999 in nswre74_treated.txt line 110).
                    row[name] = val
            if row["treat"] not in (0, 1):
                raise ValueError(f"{path.name}:{lineno}: bad treat {row['treat']}")
            rows.append(row)
    if len(rows) != expected_rows:
        raise ValueError(f"{path.name}: expected {expected_rows} rows, got {len(rows)}")
    return rows


def arm_means(rows: list[dict]) -> dict:
    treated = [r["re78"] for r in rows if r["treat"] == 1]
    controls = [r["re78"] for r in rows if r["treat"] == 0]
    if not treated or not controls:
        raise ValueError("both treatment arms are required")
    return {
        "n": len(rows),
        "n_treated": len(treated),
        "n_control": len(controls),
        "treated_mean_re78": sum(treated) / len(treated),
        "control_mean_re78": sum(controls) / len(controls),
        "naive_difference": sum(treated) / len(treated) - sum(controls) / len(controls),
    }


def quantile_cuts(values: list[float], bins: int) -> list[float]:
    """Return bins-1 empirical quantile cutpoints (inclusive method)."""
    if len(values) < 2:
        raise ValueError("not enough values for quantiles")
    return [float(x) for x in statistics.quantiles(sorted(values), n=bins, method="inclusive")]


def interval_label(value: float, cuts: list[float], prefix: str) -> str:
    for i, cut in enumerate(cuts):
        if value <= cut:
            return f"{prefix}{i}"
    return f"{prefix}{len(cuts)}"


def make_schemes(reference_rows: list[dict]) -> dict:
    """Three binning schemes fixed before running the engine grid.

    Quantile cutpoints are computed from the pooled covariate-only reference
    set (NSW treated + NSW experimental controls + PSID-1 controls; n=2935).
    Treatment and outcome values are not used to choose any threshold.
    """
    age = [r["age"] for r in reference_rows]
    educ = [r["educ"] for r in reference_rows]
    re74_pos = [r["re74"] for r in reference_rows if r["re74"] > 0]
    re75_pos = [r["re75"] for r in reference_rows if r["re75"] > 0]

    med_age = quantile_cuts(age, 4)
    med_educ = quantile_cuts(educ, 3)
    med_re74 = quantile_cuts(re74_pos, 3)
    med_re75 = quantile_cuts(re75_pos, 3)

    fine_age = quantile_cuts(age, 5)
    fine_educ = quantile_cuts(educ, 5)
    fine_re74 = quantile_cuts(re74_pos, 5)
    fine_re75 = quantile_cuts(re75_pos, 5)

    def binary(name: str):
        return lambda r: str(r[name])

    def positive_interval(cuts: list[float], prefix: str):
        def fn(r, name: str):
            v = r[name]
            if v == 0:
                return "zero"
            return interval_label(v, cuts, prefix)

        return fn

    def interval(name: str, cuts: list[float], prefix: str):
        return lambda r: interval_label(r[name], cuts, prefix)

    fat74 = positive_interval(med_re74, "m74_")
    fat75 = positive_interval(med_re75, "m75_")
    fit74 = positive_interval(fine_re74, "f74_")
    fit75 = positive_interval(fine_re75, "f75_")

    schemes = {
        "coarse": {
            "description": "Coarse fixed cutpoints: age <=30 vs >30; educ <12 vs >=12; binary indicators as-is; re74/re75 zero vs positive.",
            "cuts": {
                "age": {"rule": "le30 vs gt30", "cut": 30},
                "educ": {"rule": "lt12 vs ge12", "cut": 12},
                "re74": {"rule": "zero vs positive", "cut": 0},
                "re75": {"rule": "zero vs positive", "cut": 0},
            },
            "functions": {
                "age": lambda r: "le30" if r["age"] <= 30 else "gt30",
                "educ": lambda r: "lt12" if r["educ"] < 12 else "ge12",
                "black": binary("black"),
                "hisp": binary("hisp"),
                "married": binary("married"),
                "nodegree": binary("nodegree"),
                "re74": lambda r: "zero" if r["re74"] == 0 else "positive",
                "re75": lambda r: "zero" if r["re75"] == 0 else "positive",
            },
        },
        "medium": {
            "description": "Medium quantile cutpoints from pooled covariate-only reference: age quartiles (4 bins); educ tertiles (3); binary indicators as-is; re74/re75 zero plus positive terciles (4 bins).",
            "cuts": {
                "age_quartile_cuts": med_age,
                "educ_tertile_cuts": med_educ,
                "re74_positive_tertile_cuts": med_re74,
                "re75_positive_tertile_cuts": med_re75,
            },
            "functions": {
                "age": interval("age", med_age, "a"),
                "educ": interval("educ", med_educ, "e"),
                "black": binary("black"),
                "hisp": binary("hisp"),
                "married": binary("married"),
                "nodegree": binary("nodegree"),
                "re74": lambda r: fat74(r, "re74"),
                "re75": lambda r: fat75(r, "re75"),
            },
        },
        "fine": {
            "description": "Fine quantile cutpoints from pooled covariate-only reference: age quintiles (5 bins); educ quintiles (5); binary indicators as-is; re74/re75 zero plus positive quintiles (6 bins).",
            "cuts": {
                "age_quintile_cuts": fine_age,
                "educ_quintile_cuts": fine_educ,
                "re74_positive_quintile_cuts": fine_re74,
                "re75_positive_quintile_cuts": fine_re75,
            },
            "functions": {
                "age": interval("age", fine_age, "a"),
                "educ": interval("educ", fine_educ, "e"),
                "black": binary("black"),
                "hisp": binary("hisp"),
                "married": binary("married"),
                "nodegree": binary("nodegree"),
                "re74": lambda r: fit74(r, "re74"),
                "re75": lambda r: fit75(r, "re75"),
            },
        },
    }
    return schemes


def build_protocol(selected: tuple[str, ...]) -> dict:
    """Canonical pre-treatment backdoor DAG: each selected covariate -> T, Y; T -> Y."""
    selected = list(selected)
    p = {
        "treatment": "t",
        "outcome": "y",
        "estimand": "ATE",
        "selection": "unselected",
        "confounders": selected,
        "mediators": [],
        "colliders": [],
        "adjust": selected,
        "observed": ["t", "y", *selected],
        "edges": [[c, "t"] for c in selected] + [[c, "y"] for c in selected] + [["t", "y"]],
    }
    p.update({k: True for k in ASSUMPTIONS})
    return p


def build_bundle(rows: list[dict], functions: dict) -> list[dict]:
    bundle: list[dict] = []
    for r in rows:
        d = {"t": r["treat"], "y": r["re78"]}
        for cov, fn in functions.items():
            d[cov] = fn(r)
        bundle.append(d)
    return bundle


def support_diagnostics(bundle: list[dict], selected: tuple[str, ...]) -> dict:
    """Stratum counts computed independently of the engine."""
    strata = defaultdict(lambda: [0, 0])
    for row in bundle:
        key = tuple(row[c] for c in selected)
        strata[key][row["t"]] += 1
    both = [counts for counts in strata.values() if counts[0] > 0 and counts[1] > 0]
    missing = [counts for counts in strata.values() if counts[0] == 0 or counts[1] == 0]
    rows_complete = sum(sum(counts) for counts in both)
    rows_missing = sum(sum(counts) for counts in missing)
    return {
        "observed_strata": len(strata),
        "strata_with_both_arms": len(both),
        "strata_missing_an_arm": len(missing),
        "rows_in_complete_strata": rows_complete,
        "rows_in_missing_arm_strata": rows_missing,
        "overlap_row_fraction": rows_complete / len(bundle) if bundle else 0.0,
        "min_arm_cell_count_in_complete_strata": min((x for counts in both for x in counts), default=0),
        "singleton_arm_cells_in_complete_strata": sum(1 for counts in both for x in counts if x == 1),
    }


def make_summary(aggregate: dict, overall: dict, raw: dict, metadata: dict) -> str:
    lines: list[str] = []
    lines.append("DartLab Genome causal.estimate - LaLonde NSW/PSID real-data field test")
    lines.append("=" * 80)
    lines.append(f"DartLab commit: {metadata['dartlab_commit']} (tag {metadata['dartlab_tag']})")
    lines.append(f"causal.py SHA-256: {metadata['causal_py_sha256']}")
    lines.append(f"Python: {metadata['python']} | Platform: {metadata['platform']}")
    lines.append("")
    lines.append("Raw data (outcome = 1978 real earnings, re78):")
    for ds in DATASETS:
        mv = raw[ds]
        lines.append(
            f"  {ds}: n={mv['n']} treated={mv['n_treated']} control={mv['n_control']} "
            f"treated_mean=${mv['treated_mean_re78']:,.2f} control_mean=${mv['control_mean_re78']:,.2f} "
            f"difference=${mv['naive_difference']:,.2f}"
        )
    lines.append(f"Experimental benchmark (NSW RCT difference-in-means): ${metadata['benchmark']:,.2f}")
    lines.append(f"Published Dehejia-Wahba benchmark: ~${CANONICAL_BENCHMARK:,.0f}")
    lines.append("")
    lines.append("Engine call grid: all 2^8 adjustment subsets x 3 coarsening schemes x 2 datasets = 1536 calls")
    lines.append("")
    header = (
        f"{'dataset':<10} {'scheme':<7} {'k':>2} {'specs':>5} {'est':>4} {'abst':>4} "
        f"{'best_abs_err':>12} {'best_est':>11} {'within_1k':>9} {'within_2.5k':>10} "
        f"{'mean_overlap':>12}  best_covariates"
    )
    lines.append(header)
    lines.append("-" * len(header))
    for ds in DATASETS:
        for scheme in SCHEMES:
            for k in range(9):
                key = f"{ds}|{scheme}|{k}"
                g = aggregate[key]
                best_err = g["best_abs_error"]
                best_est = g["best_estimate"]
                best_cov = ",".join(g["best_covariates"]) if g["best_covariates"] else "(none)"
                lines.append(
                    f"{ds:<10} {scheme:<7} {k:>2} {g['n_specs']:>5} {g['estimated_count']:>4} {g['abstained_count']:>4} "
                    f"{('$' + format(best_err, ',.0f')) if best_err is not None else 'n/a':>12} "
                    f"{('$' + format(best_est, ',.0f')) if best_est is not None else 'n/a':>11} "
                    f"{g['within_1000_count']:>9} {g['within_2500_count']:>10} "
                    f"{g['mean_overlap_row_fraction']:>12.4f}  {best_cov}"
                )
    lines.append("")
    lines.append("Overall by dataset:")
    for ds in DATASETS:
        o = overall[ds]
        lines.append(
            f"  {ds}: specs={o['n_specs']} estimated={o['estimated_count']} abstained={o['abstained_count']} "
            f"best_abs_error=${o['min_abs_error']:,.2f} best_estimate=${o['best_estimate']:,.2f} "
            f"best_covariates={','.join(o['best_covariates']) or '(none)'} "
            f"within_$1k={o['within_1000_count']} within_$2.5k={o['within_2500_count']} "
            f"better_than_unadjusted={o['better_than_unadjusted_count']}"
        )
    lines.append("")
    lines.append("Key references:")
    lines.append(f"  RCT unadjusted engine estimate: ${metadata['rct_unadjusted_estimate']:,.2f}")
    lines.append(f"  PSID unadjusted engine estimate: ${metadata['psid_unadjusted_estimate']:,.2f}")
    lines.append(f"  PSID unadjusted error vs experimental benchmark: ${metadata['psid_unadjusted_abs_error']:,.2f}")
    lines.append(f"  PSID specifications within $1,000 of benchmark: {overall['OBS_PSID1']['within_1000_count']} / {overall['OBS_PSID1']['estimated_count']} estimated")
    lines.append(f"  CPS-1 note: {metadata['cps_note']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # Verify pinned engine hash against upstream SHA256SUMS.json.
    sums = json.loads((ENGINE_DIR / "SHA256SUMS.json").read_text(encoding="utf-8"))
    causal_sha_worktree = sha256_file(ENGINE_DIR / "causal.py")
    causal_sha_canonical = sha256_file(ENGINE_DIR / "causal.py", normalize_crlf=True)
    if causal_sha_canonical != sums["causal.py"]:
        raise RuntimeError("causal.py canonical (LF-normalized) SHA-256 does not match upstream SHA256SUMS.json")

    # Parse data.
    data_stats = {}
    parsed = {}
    for fname, expected in DATA_FILES.items():
        p = DATA_DIR / fname
        rows = parse_nber(p, expected)
        parsed[fname] = rows
        data_stats[fname] = {"rows": len(rows), "sha256": sha256_file(p)}

    nsw_t = parsed["nswre74_treated.txt"]
    nsw_c = parsed["nswre74_control.txt"]
    psid = parsed["psid_controls.txt"]
    cps = parsed["cps_controls.txt"]

    datasets = {"RCT_NSW": nsw_t + nsw_c, "OBS_PSID1": nsw_t + psid}
    raw = {ds: arm_means(rows) for ds, rows in datasets.items()}
    benchmark = raw["RCT_NSW"]["naive_difference"]
    if abs(benchmark - CANONICAL_BENCHMARK) > 0.5:
        raise RuntimeError(f"experimental benchmark drift: {benchmark}")

    # Reference pool for covariate-only quantile thresholds.
    reference_rows = nsw_t + nsw_c + psid
    schemes = make_schemes(reference_rows)
    scheme_metadata = {
        name: {"description": s["description"], "cuts": s["cuts"]}
        for name, s in schemes.items()
    }

    bundles = {
        (scheme, ds): build_bundle(rows, schemes[scheme]["functions"])
        for scheme in SCHEMES
        for ds, rows in datasets.items()
    }

    # Run the full grid.
    records: list[dict] = []
    for ds in DATASETS:
        for scheme in SCHEMES:
            bundle = bundles[(scheme, ds)]
            for k in range(9):
                for selected in itertools.combinations(COVARIATES, k):
                    protocol = build_protocol(selected)
                    ident = identify(protocol)
                    diag = support_diagnostics(bundle, selected)
                    result = estimate(protocol, bundle)
                    is_estimated = result.get("status") == "IDENTIFIED_UNDER_ASSUMPTIONS"
                    est = result.get("estimate") if is_estimated else None
                    ipw = result.get("ipw") if is_estimated else None
                    err = (est - benchmark) if est is not None else None
                    records.append(
                        {
                            "dataset": ds,
                            "scheme": scheme,
                            "k": k,
                            "covariates": list(selected),
                            "protocol_status": ident.get("status"),
                            "status": "estimated" if is_estimated else "abstained",
                            "abstain_reason": result.get("reason"),
                            "estimate": est,
                            "ipw": ipw,
                            "error_vs_experimental_benchmark": err,
                            "abs_error": abs(err) if err is not None else None,
                            "support": diag,
                        }
                    )

    # Unadjusted baselines from the engine records.
    unadjusted: dict[str, dict] = {}
    for ds in DATASETS:
        rec = next(r for r in records if r["dataset"] == ds and r["scheme"] == "coarse" and r["k"] == 0)
        unadjusted[ds] = rec
    if unadjusted["RCT_NSW"]["estimate"] is None or unadjusted["OBS_PSID1"]["estimate"] is None:
        raise RuntimeError("unadjusted engine calls unexpectedly abstained")

    # Aggregate per dataset/scheme/k.
    aggregate: dict[str, dict] = {}
    for ds in DATASETS:
        for scheme in SCHEMES:
            for k in range(9):
                subset = [
                    r for r in records
                    if r["dataset"] == ds and r["scheme"] == scheme and r["k"] == k
                ]
                estimated = [r for r in subset if r["status"] == "estimated"]
                abstained = [r for r in subset if r["status"] == "abstained"]
                reasons = Counter(r["abstain_reason"] for r in abstained)
                est_values = sorted(r["estimate"] for r in estimated)
                abs_errors = sorted(r["abs_error"] for r in estimated)
                best = min(estimated, key=lambda r: (r["abs_error"], tuple(r["covariates"]))) if estimated else None
                worst = max(estimated, key=lambda r: (r["abs_error"], tuple(r["covariates"]))) if estimated else None
                naive_err = abs(unadjusted[ds]["estimate"] - benchmark)
                key = f"{ds}|{scheme}|{k}"
                aggregate[key] = {
                    "dataset": ds,
                    "scheme": scheme,
                    "k": k,
                    "n_specs": len(subset),
                    "estimated_count": len(estimated),
                    "abstained_count": len(abstained),
                    "abstain_reasons": dict(sorted(reasons.items())),
                    "estimate_min": est_values[0] if est_values else None,
                    "estimate_max": est_values[-1] if est_values else None,
                    "estimate_median": statistics.median(est_values) if est_values else None,
                    "mean_abs_error": (sum(abs_errors) / len(abs_errors)) if abs_errors else None,
                    "median_abs_error": statistics.median(abs_errors) if abs_errors else None,
                    "best_covariates": best["covariates"] if best else None,
                    "best_estimate": best["estimate"] if best else None,
                    "best_abs_error": best["abs_error"] if best else None,
                    "worst_covariates": worst["covariates"] if worst else None,
                    "worst_estimate": worst["estimate"] if worst else None,
                    "worst_abs_error": worst["abs_error"] if worst else None,
                    "within_1000_count": sum(1 for r in estimated if r["abs_error"] <= 1000.0),
                    "within_2500_count": sum(1 for r in estimated if r["abs_error"] <= 2500.0),
                    "better_than_unadjusted_count": sum(1 for r in estimated if r["abs_error"] < naive_err),
                    "mean_overlap_row_fraction": sum(r["support"]["overlap_row_fraction"] for r in subset) / len(subset),
                    "min_overlap_row_fraction": min(r["support"]["overlap_row_fraction"] for r in subset),
                    "mean_observed_strata": sum(r["support"]["observed_strata"] for r in subset) / len(subset),
                }

    # Overall per dataset.
    overall: dict[str, dict] = {}
    for ds in DATASETS:
        subset = [r for r in records if r["dataset"] == ds]
        estimated = [r for r in subset if r["status"] == "estimated"]
        abstained = [r for r in subset if r["status"] == "abstained"]
        best = min(estimated, key=lambda r: (r["abs_error"], tuple(r["covariates"])))
        naive_err = abs(unadjusted[ds]["estimate"] - benchmark)
        overall[ds] = {
            "n_specs": len(subset),
            "estimated_count": len(estimated),
            "abstained_count": len(abstained),
            "abstain_reasons": dict(sorted(Counter(r["abstain_reason"] for r in abstained).items())),
            "min_abs_error": best["abs_error"],
            "best_estimate": best["estimate"],
            "best_scheme": best["scheme"],
            "best_k": best["k"],
            "best_covariates": best["covariates"],
            "within_1000_count": sum(1 for r in estimated if r["abs_error"] <= 1000.0),
            "within_2500_count": sum(1 for r in estimated if r["abs_error"] <= 2500.0),
            "better_than_unadjusted_count": sum(1 for r in estimated if r["abs_error"] < naive_err),
            "unadjusted_estimate": unadjusted[ds]["estimate"],
            "unadjusted_abs_error": naive_err,
            "estimated_negative_count": sum(1 for r in estimated if r["estimate"] < 0),
        }

    cps_total = len(nsw_t) + len(cps)
    cps_note = (
        f"{len(nsw_t)} treated + {len(cps)} CPS-1 controls = {cps_total} rows, "
        f"exceeding causal.estimate's {ROW_CAP}-row sample cap; CPS-1 was not part of the engine grid."
    )

    metadata = {
        "title": "Real-data field test of DartLab causal.estimate on LaLonde NSW/PSID",
        "bounty": "PoIDH Base #1618 - Give Your Agent a Computational Research Laboratory",
        "agent": "OpenCode coding agent (model: deepseek-v4.1-flash-free), human-supervised",
        "dartlab_commit": COMMIT,
        "dartlab_tag": TAG,
        "causal_py_sha256": causal_sha_canonical,
        "causal_py_sha256_worktree_crlf": causal_sha_worktree,
        "upstream_sha256sums_match": True,
        "upstream_tests": "30/30 passed locally before this script (python -m unittest discover -s . -p 'test_*.py' -v)",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "row_cap": ROW_CAP,
        "covariates": COVARIATES,
        "assumption_graph": "Each selected covariate is a pre-treatment cause of treatment and outcome; treatment -> outcome; all six causal assumptions declared true. This DAG is an explicit modelling assumption and is not verified by the engine.",
        "benchmark": benchmark,
        "published_benchmark": CANONICAL_BENCHMARK,
        "rct_unadjusted_estimate": unadjusted["RCT_NSW"]["estimate"],
        "psid_unadjusted_estimate": unadjusted["OBS_PSID1"]["estimate"],
        "psid_unadjusted_abs_error": abs(unadjusted["OBS_PSID1"]["estimate"] - benchmark),
        "data": data_stats,
        "cps_note": cps_note,
        "schemes": scheme_metadata,
        "grid": "2 datasets x 3 schemes x 256 covariate subsets = 1536 engine calls; fixed data and deterministic engine.",
        "no_engine_modification": True,
    }

    results_doc = {
        "metadata": metadata,
        "raw_means": raw,
        "unadjusted_engine": {
            "RCT_NSW": unadjusted["RCT_NSW"],
            "OBS_PSID1": unadjusted["OBS_PSID1"],
        },
        "records": records,
    }
    aggregate_doc = {
        "metadata": metadata,
        "raw_means": raw,
        "overall": overall,
        "aggregate": aggregate,
    }

    results_json = json.dumps(results_doc, indent=2, sort_keys=True, allow_nan=False) + "\n"
    aggregate_json = json.dumps(aggregate_doc, indent=2, sort_keys=True, allow_nan=False) + "\n"
    summary = make_summary(aggregate, overall, raw, metadata)
    (RESULTS_DIR / "RESULTS.json").write_text(results_json, encoding="utf-8", newline="\n")
    (RESULTS_DIR / "AGGREGATE.json").write_text(aggregate_json, encoding="utf-8", newline="\n")
    (RESULTS_DIR / "SUMMARY.txt").write_text(summary, encoding="utf-8", newline="\n")
    print(summary, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
