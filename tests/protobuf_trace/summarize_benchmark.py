"""Summarize every planned benchmark row without changing inputs or performance criteria."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median


def spread(values):
    return {"min": min(values), "median": median(values), "max": max(values)}


def summarize(package):
    rows = json.loads((package / "matrix.yaml").read_text())
    ledger = json.loads((package / "ledger.json").read_text())
    results, groups = [], {}
    for row in rows:
        state = ledger[row["case_id"]]
        result = {key: row[key] for key in ("case_id", "block_id", "treatment", "repetition")}
        result.update(
            status=state["status"],
            classification="inconclusive",
            evidence=str(package / "ledger.json"),
        )
        if state["status"] == "success":
            result["evidence"] = str(Path(row["case_dir"]) / "metrics.json")
            metrics = json.loads(Path(result["evidence"]).read_text())
            for key in (
                "wall_s",
                "user_s",
                "system_s",
                "peak_rss_kib",
                "phases_s",
                "raw_bytes",
                "collection_case_bytes",
                "records",
                "bytes_per_event",
                "analysis",
                "export",
                "comparison",
                "reports",
                "canonical",
            ):
                if key in metrics:
                    result[key] = metrics[key]
            family_counts = Counter()
            for path, count in metrics.get("stream_records", {}).items():
                name = Path(path).name
                family = name.split("_node_", 1)[0].removesuffix(".csv")
                family_counts[family] += count
            result["family_records"] = dict(sorted(family_counts.items()))
            result["raw_file_count"] = len(metrics["raw_inventory"])
            phases = metrics["phases_s"]
            if row["ranks"] == 1:
                result["teardown_gap_s"] = phases["total"][0] - sum(
                    phases[k][0] for k in ("config", "run", "trace")
                )
            if isinstance(row["repetition"], int):
                groups.setdefault((row["block_id"], row["treatment"]), []).append(result)
        else:
            result["reason"] = state.get("error", state.get("reason", "not executed"))
            result["measurements"] = state.get("measurements", {})
            result["measurement_evidence"] = {
                name: str(Path(row["case_dir"]) / name) for name in result["measurements"]
            }
            if "run-measurement.json" in result["measurements"]:
                result["wall_s"] = result["measurements"]["run-measurement.json"]["wall_s"]
        results.append(result)
    summaries, comparisons = {}, {}
    for (block, treatment), samples in groups.items():
        summaries[block + "/" + treatment] = {
            "n": len(samples),
            "wall_s": spread([r["wall_s"] for r in samples]),
            "raw_bytes": spread([r["raw_bytes"] for r in samples]),
            "records": spread([r["records"] for r in samples]),
            "bytes_per_event": spread([r["bytes_per_event"] for r in samples]),
            "analysis_s": spread([r["analysis"]["wall_s"] for r in samples]),
            "user_s": spread([r["user_s"] for r in samples]),
            "system_s": spread([r["system_s"] for r in samples]),
            "peak_rss_kib": spread([r["peak_rss_kib"] for r in samples]),
            "teardown_gap_s": spread([r["teardown_gap_s"] for r in samples]),
        }
        if treatment == "protobuf":
            summaries[block + "/" + treatment]["export_s"] = spread(
                [r["export"]["wall_s"] for r in samples]
            )
    for block in ("clos-balanced", "clos-detailed"):
        for treatment in ("candidate-csv", "protobuf"):
            old = groups.get((block, "baseline-csv"), [])
            new = groups.get((block, treatment), [])
            if len(old) != 5 or len(new) != 5:
                comparisons[block + "/" + treatment] = {
                    "classification": "inconclusive",
                    "reason": "five valid formal pairs unavailable",
                }
                continue
            old = sorted(old, key=lambda r: r["repetition"])
            new = sorted(new, key=lambda r: r["repetition"])
            faster = max(r["wall_s"] for r in new) < min(r["wall_s"] for r in old)
            slower = min(r["wall_s"] for r in new) > max(r["wall_s"] for r in old)
            smaller = max(r["raw_bytes"] for r in new) < min(r["raw_bytes"] for r in old)
            time_classification = (
                "matched" if faster else ("mismatched" if slower else "inconclusive")
            )
            classification = (
                "inconclusive"
                if time_classification == "inconclusive"
                else (
                    "matched"
                    if faster and smaller
                    else ("partially_matched" if faster or smaller else "mismatched")
                )
            )
            if treatment == "candidate-csv":
                # This control isolates refactor cost; the original spec expects equal CSV bytes.
                classification = (
                    "matched"
                    if all(n["raw_bytes"] == o["raw_bytes"] for o, n in zip(old, new))
                    else "mismatched"
                )
            space_classification = (
                classification
                if treatment == "candidate-csv"
                else ("matched" if smaller else "mismatched")
            )
            comparisons[block + "/" + treatment] = dict(
                classification=classification,
                time_classification=time_classification,
                space_classification=space_classification,
                time_ranges_separated=faster,
                raw_bytes_reduced=smaller,
                median_wall_reduction_percent=100
                * (1 - median(r["wall_s"] for r in new) / median(r["wall_s"] for r in old)),
                median_byte_reduction_percent=100
                * (
                    1
                    - median(r["raw_bytes"] for r in new) / median(r["raw_bytes"] for r in old)
                ),
                paired_wall_ratios=[n["wall_s"] / o["wall_s"] for o, n in zip(old, new)],
            )
    for result in results:
        if result["status"] != "success":
            continue
        if result["treatment"] == "baseline-csv":
            result["classification"] = "matched"
            result["interpretation"] = "validated control observation"
        elif isinstance(result["repetition"], int):
            result["classification"] = comparisons[
                result["block_id"] + "/" + result["treatment"]
            ]["classification"]
        else:
            result["interpretation"] = (
                "warmup/support observation; insufficient repeats for a timing claim"
            )
    output = dict(
        package=str(package),
        provenance=json.loads((package / "provenance.json").read_text()),
        status_counts=dict(Counter(r["status"] for r in results)),
        summaries=summaries,
        comparisons=comparisons,
        cases=results,
    )
    (package / "results.json").write_text(json.dumps(output, indent=2) + "\n")
    lines = [
        "# Protobuf trace performance observations",
        "",
        "Source: immutable planned matrix, per-case measurements and full content comparisons.",
        "Collection wall time covers launch through exit. Warmups and support cases are excluded from primary summaries.",
        "",
        "| Block | Treatment | n | Wall median [min,max] s | Raw bytes | Bytes/event | Analysis median s |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, stats in summaries.items():
        block, treatment = name.split("/")
        wall = stats["wall_s"]
        lines.append(
            f"| {block} | {treatment} | {stats['n']} | {wall['median']:.4f} [{wall['min']:.4f}, {wall['max']:.4f}] | {stats['raw_bytes']['median']:.0f} | {stats['bytes_per_event']['median']:.2f} | {stats['analysis_s']['median']:.4f} |"
        )
    lines += ["", "## Pre-registered comparisons", ""]
    for name, item in comparisons.items():
        lines.append(
            f"- {name}: `{item['classification']}`; " + json.dumps(item, sort_keys=True)
        )
    lines += [
        "",
        "## Offline costs",
        "",
        "Analysis and optional CSV export are additional wall time, excluded from collection.",
        "| Block | PB analysis / original analysis | PB export median s |",
        "| --- | --- | --- |",
    ]
    for block in ("clos-balanced", "clos-detailed"):
        old = summaries.get(block + "/baseline-csv")
        new = summaries.get(block + "/protobuf")
        if old and new:
            ratio = new["analysis_s"]["median"] / old["analysis_s"]["median"]
            lines.append(f"| {block} | {ratio:.2f}x | {new['export_s']['median']:.4f} |")
    lines += [
        "",
        "## Every planned observation",
        "",
        "| Case | Status | Classification | Collection s | Raw bytes | Reason |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in results:
        lines.append(
            f"| {row['case_id']} | {row['status']} | {row['classification']} | {row.get('wall_s', '')} | {row.get('raw_bytes', '')} | {row.get('reason', '').replace('|', '/')} |"
        )
    lines += [
        "",
        "## Interpretation limits",
        "",
        "Measured on one Linux VMware host. Logical file bytes include schema/manifest and legacy rerouting raw streams; they are not fsync durability or physical disk traffic measurements.",
        "The primary time rule is non-overlap of observed five-run ranges, not a statistical population confidence interval. Small/MPI/hybrid observations have one repeat and cannot establish stable speedups.",
        "MPI GNU-time RSS is a launcher/descendant maximum, not simultaneous total memory across ranks. Existing phase summaries exclude some teardown; the derived gap and external full-process timer retain that cost.",
        "Offline analysis/export are separate costs. No sampling, event-field omission, row sorting or timestamp normalization is allowed to improve results.",
        "Known broader Clos DAG local-vs-MPI canonical and missing known.pcap limitations are recorded separately in doc/implementation/protobuf-trace.md; this experiment does not resolve them.",
    ]
    (package / "report.md").write_text("\n".join(lines) + "\n")
    print(
        json.dumps({"statuses": output["status_counts"], "comparisons": comparisons}, indent=2)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    summarize(args.package.resolve())
