"""Build a supplementary right-censored ranking sensitivity view.

The strict measured analysis remains authoritative. This view only replaces the
one unavailable completion time with a documented lower bound from the durable
safety-stop log and labels all inferred relations accordingly.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path


PACKAGE_DIR = Path(__file__).resolve().parent
ANALYSIS_DIR = PACKAGE_DIR / "analysis"
STRICT_JSON = ANALYSIS_DIR / "ranking_comparison.json"

ALGORITHMS = ["ar_fullmesh", "ar_ring", "ar_nhr", "ar_nhr_oneshot", "ar_rhd"]
TARGET_BLOCK = "ring32__4MB"
TARGET_CASE_ID = "ring32__ar_fullmesh__4MB"
TARGET_ALGORITHM = "ar_fullmesh"

# The durable attempt log ends at 89.859700 s with no task completion.
CENSOR_TIME_S = 89.8597
CENSOR_TIME_US = int(round(CENSOR_TIME_S * 1_000_000))
CENSOR_RECORD = (
    "execution-attempts/ring32__ar_fullmesh__4MB/attempt-01/execution-record.json"
)
CENSOR_LOG = "execution-attempts/ring32__ar_fullmesh__4MB/attempt-01/console.log"


def relation(left: float, right: float) -> int:
    return -1 if left < right else 1 if left > right else 0


def grouped_order(values: dict[str, float], ordered_algorithms: list[str]) -> str:
    groups: list[list[str]] = []
    for algorithm in sorted(ordered_algorithms, key=lambda name: values[name]):
        if groups and values[groups[-1][0]] == values[algorithm]:
            groups[-1].append(algorithm)
        else:
            groups.append([algorithm])
    return " < ".join("=".join(group) for group in groups)


def measured_values(block: dict) -> dict[str, float]:
    return {
        algorithm: float(record["metric"])
        for algorithm, record in block["cases"].items()
        if record.get("complete") and record.get("metric") is not None
    }


def censored_relation(
    left: str, right: str, values: dict[str, float]
) -> tuple[int | None, str]:
    """Return relation and evidence basis for a target-vs-peer comparison.

    A censored completion time T > C proves that a measured peer M is faster
    only when M < C. If M >= C, the pair remains unknown and is not scored.
    """

    if left != TARGET_ALGORITHM and right != TARGET_ALGORITHM:
        return relation(values[left], values[right]), "measured"

    peer = right if left == TARGET_ALGORITHM else left
    peer_value = values.get(peer)
    if peer_value is None or peer_value >= CENSOR_TIME_US:
        return None, "unknown_from_lower_bound"
    if left == TARGET_ALGORITHM:
        return 1, "inferred_from_lower_bound"
    return -1, "inferred_from_lower_bound"


def sensitivity_order(block: dict, values: dict[str, float]) -> tuple[str | None, bool]:
    if block["block_id"] != TARGET_BLOCK:
        return block.get("actual_order") or None, bool(block.get("actual_order"))

    measured_algorithms = [algorithm for algorithm in ALGORITHMS if algorithm in values]
    if len(measured_algorithms) != len(ALGORITHMS) - 1:
        return None, False
    if any(values[algorithm] >= CENSOR_TIME_US for algorithm in measured_algorithms):
        return None, False
    measured_order = grouped_order(values, measured_algorithms)
    return f"{measured_order} < {TARGET_ALGORITHM}(>{CENSOR_TIME_US}us)", True


def build_block(block: dict) -> dict:
    values = measured_values(block)
    strict_pairs = {(
        pair["left"],
        pair["right"],
    ): pair for pair in block["pairwise"]}

    pairwise = []
    matched = 0
    mismatched = 0
    comparable = 0
    inferred = 0
    unknown = 0
    for left, right in (
        (pair["left"], pair["right"])
        for pair in block["pairwise"]
    ):
        strict_pair = strict_pairs[(left, right)]
        if block["block_id"] == TARGET_BLOCK:
            actual_relation, basis = censored_relation(left, right, values)
        else:
            actual_relation = strict_pair["actual_relation"]
            basis = "measured" if actual_relation is not None else "unknown"
        match = None if actual_relation is None else actual_relation == strict_pair["ten_relation_1ns"]
        if match is not None:
            comparable += 1
            matched += int(match)
            mismatched += int(not match)
        if basis == "inferred_from_lower_bound":
            inferred += 1
        if actual_relation is None:
            unknown += 1
        pairwise.append(
            {
                "left": left,
                "right": right,
                "ten_relation_1ns": strict_pair["ten_relation_1ns"],
                "strict_actual_relation": strict_pair["actual_relation"],
                "strict_match": strict_pair["match"],
                "sensitivity_actual_relation": actual_relation,
                "sensitivity_match": match,
                "relation_basis": basis,
            }
        )

    order, order_certified = sensitivity_order(block, values)
    sensitivity_status = block["status"]
    if block["block_id"] == TARGET_BLOCK:
        sensitivity_status = "right_censored_mismatched" if mismatched else "right_censored_matched"

    result = {
        "block_id": block["block_id"],
        "topology": block["topology"],
        "payload_label": block["payload_label"],
        "payload_bytes": block["payload_bytes"],
        "strict_status": block["status"],
        "sensitivity_status": sensitivity_status,
        "ten_order_1ns": block["ten_order_1ns"],
        "strict_actual_order": block.get("actual_order"),
        "actual_order_right_censored": order,
        "censored_order_certified": order_certified,
        "strict_comparable_pairs": block["comparable_pairs"],
        "strict_matched_pairs": block["matched_pairs"],
        "strict_mismatched_pairs": block["mismatched_pairs"],
        "sensitivity_comparable_pairs": comparable,
        "sensitivity_matched_pairs": matched,
        "sensitivity_mismatched_pairs": mismatched,
        "inferred_pairs": inferred,
        "unknown_pairs": unknown,
        "censored_case_id": TARGET_CASE_ID if block["block_id"] == TARGET_BLOCK else None,
        "censor_lower_bound_us": CENSOR_TIME_US if block["block_id"] == TARGET_BLOCK else None,
        "pairwise": pairwise,
    }
    return result


def write_csv(blocks: list[dict]) -> None:
    fieldnames = [
        "block_id",
        "topology",
        "payload_label",
        "payload_bytes",
        "strict_status",
        "sensitivity_status",
        "ten_order_1ns",
        "strict_actual_order",
        "actual_order_right_censored",
        "censored_order_certified",
        "strict_comparable_pairs",
        "strict_matched_pairs",
        "strict_mismatched_pairs",
        "sensitivity_comparable_pairs",
        "sensitivity_matched_pairs",
        "sensitivity_mismatched_pairs",
        "inferred_pairs",
        "unknown_pairs",
        "censored_case_id",
        "censor_lower_bound_us",
    ]
    with (ANALYSIS_DIR / "right_censored_ranking_comparison.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for block in blocks:
            writer.writerow({field: block.get(field) for field in fieldnames})


def write_report(document: dict, blocks: list[dict]) -> None:
    aggregate = document["aggregate"]
    lines = [
        "# Right-Censored Ranking Sensitivity",
        "",
        "This is a supplementary sensitivity view. The strict measured result in `analysis/ranking_report.md` is unchanged and remains primary.",
        "",
        "## Censoring rule",
        "",
        f"- target case: `{TARGET_CASE_ID}`",
        f"- durable stop evidence: `{CENSOR_RECORD}` and `{CENSOR_LOG}`",
        f"- observed simulation time: `{CENSOR_TIME_S}s`",
        f"- right-censored statement: `T_{TARGET_CASE_ID} > {CENSOR_TIME_S}s = {CENSOR_TIME_US}us`",
        "- the log reports no task completion through the censoring time; no exact completion time is imputed",
        "- a censored-vs-measured pair is scored only when the measured completion time is below the censor lower bound",
        "",
        "## Aggregate",
        "",
        f"- sensitivity pairwise agreement: **{aggregate['matched_pairs']}/{aggregate['comparable_pairs']} = {aggregate['agreement_rate_percent']:.2f}%**",
        f"- sensitivity mismatches: `{aggregate['mismatched_pairs']}`",
        f"- measured relations: `{aggregate['measured_pairs']}`; lower-bound-inferred relations: `{aggregate['inferred_pairs']}`; unknown relations: `{aggregate['unknown_pairs']}`",
        "- this percentage is not a measured completion-time result and must not replace the strict primary rate",
        "",
        "## Block comparison",
        "",
        "| block | strict status | sensitivity status | TEN order | right-censored actual order | matched | mismatched | inferred |",
        "|---|---|---|---|---|---:|---:|---:|",
    ]
    for block in blocks:
        lines.append(
            f"| `{block['block_id']}` | `{block['strict_status']}` | `{block['sensitivity_status']}` | "
            f"`{block['ten_order_1ns']}` | `{block['actual_order_right_censored'] or 'unavailable'}` | "
            f"{block['sensitivity_matched_pairs']}/{block['sensitivity_comparable_pairs']} | "
            f"{block['sensitivity_mismatched_pairs']} | {block['inferred_pairs']} |"
        )
    lines.extend(
        [
            "",
            "For `ring32__4MB`, the lower bound is far above the four completed peers, so the censored `ar_fullmesh` is certified to be slower than each peer for this ordering comparison. Its exact completion time remains unknown.",
            "",
            "The right-censored view is a sensitivity analysis only. It does not change the primary strict result, does not turn the stopped case into a completed case, and does not claim TEN absolute-time accuracy.",
        ]
    )
    (ANALYSIS_DIR / "right_censored_ranking_report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def main() -> int:
    blocks = json.loads(STRICT_JSON.read_text(encoding="utf-8"))
    sensitivity_blocks = [build_block(block) for block in blocks]
    comparable = sum(block["sensitivity_comparable_pairs"] for block in sensitivity_blocks)
    matched = sum(block["sensitivity_matched_pairs"] for block in sensitivity_blocks)
    mismatched = sum(block["sensitivity_mismatched_pairs"] for block in sensitivity_blocks)
    inferred = sum(block["inferred_pairs"] for block in sensitivity_blocks)
    unknown = sum(block["unknown_pairs"] for block in sensitivity_blocks)
    measured = comparable - inferred
    document = {
        "view": "right-censored-sensitivity",
        "primary_view": "strict-measured",
        "censoring": {
            "case_id": TARGET_CASE_ID,
            "algorithm": TARGET_ALGORITHM,
            "observed_simulation_time_s": CENSOR_TIME_S,
            "lower_bound_us": CENSOR_TIME_US,
            "lower_bound_statement": f"T_{TARGET_CASE_ID} > {CENSOR_TIME_S}s",
            "task_completion_observed": False,
            "execution_record": CENSOR_RECORD,
            "console_log": CENSOR_LOG,
        },
        "aggregate": {
            "block_count": len(sensitivity_blocks),
            "possible_pairs": len(sensitivity_blocks) * 10,
            "comparable_pairs": comparable,
            "matched_pairs": matched,
            "mismatched_pairs": mismatched,
            "agreement_rate_percent": 100.0 * matched / comparable if comparable else None,
            "measured_pairs": measured,
            "inferred_pairs": inferred,
            "unknown_pairs": unknown,
        },
        "blocks": sensitivity_blocks,
    }
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    (ANALYSIS_DIR / "right_censored_ranking_comparison.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    write_csv(sensitivity_blocks)
    write_report(document, sensitivity_blocks)
    print(json.dumps(document["aggregate"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
