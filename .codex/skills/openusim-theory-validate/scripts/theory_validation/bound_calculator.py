from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

from .case_loader import (
    infer_algo,
    load_theory_context,
    parse_traffic,
    required_file,
)
from .data_models import DirectedLink, TheoryConfig, TheoryContext, Transfer
from .route_solver import (
    enumerate_candidate_paths,
    isolated_transfer_bound_ns,
    solve_phase_routes,
)


SUPPORTED_ALGOS = {"ar_ring", "ar_nhr", "ar_rhd"}


def infer_workload(requested: str, algo: str) -> str:
    if requested != "auto":
        return requested
    if algo in SUPPORTED_ALGOS:
        return "allreduce"
    return "unknown"


def group_by_phase(transfers: Iterable[Transfer]) -> dict[int, list[Transfer]]:
    phases: dict[int, list[Transfer]] = defaultdict(list)
    for transfer in transfers:
        phases[transfer.phase_id].append(transfer)
    return dict(sorted(phases.items()))


def validate_transfers(transfers: list[Transfer]) -> None:
    task_ids: set[int] = set()
    phase_ids = {transfer.phase_id for transfer in transfers}
    deps_by_phase: dict[int, set[tuple[int, ...]]] = defaultdict(set)
    for transfer in transfers:
        if transfer.task_id in task_ids:
            raise ValueError(f"duplicate taskId in traffic.csv: {transfer.task_id}")
        task_ids.add(transfer.task_id)
        if transfer.bytes <= 0:
            raise ValueError(f"task {transfer.task_id} has non-positive data size")
        if transfer.delay_ns < 0:
            raise ValueError(f"task {transfer.task_id} has negative delay")
        deps_by_phase[transfer.phase_id].add(tuple(sorted(set(transfer.deps))))
        for dependency in transfer.deps:
            if dependency not in phase_ids:
                raise ValueError(f"phase {transfer.phase_id} depends on missing phase {dependency}")
            if dependency == transfer.phase_id:
                raise ValueError(f"phase {transfer.phase_id} depends on itself")
    for phase_id, dependency_sets in deps_by_phase.items():
        if len(dependency_sets) > 1:
            raise ValueError(f"tasks in phase {phase_id} have inconsistent dependOnPhases values")


def infer_bytes_per_rank(
    transfers: list[Transfer], algo: str, override: int | None
) -> tuple[int | None, list[str]]:
    if override is not None:
        return override, []
    participants = sorted({t.source for t in transfers} | {t.dest for t in transfers})
    rank_count = len(participants)
    if rank_count <= 1:
        return None, ["cannot infer bytes_per_rank because fewer than two participants were found"]
    total_wire_bytes = sum(t.bytes for t in transfers)
    phase_count = len({t.phase_id for t in transfers})

    if algo == "ar_ring" and phase_count == 2 * (rank_count - 1):
        return int(round(total_wire_bytes / (2 * (rank_count - 1)))), []

    if algo in {"ar_nhr", "ar_rhd"}:
        return None, [
            f"bytes_per_rank was not inferred for experimental {algo}; use --bytes-per-rank for per-rank bandwidth"
        ]

    return None, [
        "bytes_per_rank could not be inferred; wire bandwidth is still reported from traffic.csv total bytes"
    ]


def support_level(algo: str) -> str:
    if algo == "ar_ring":
        return "verified"
    if algo in {"ar_nhr", "ar_rhd"}:
        return "experimental"
    return "generic-phase-model"


def ring_algorithm_reference(
    algo: str,
    rank_count: int,
    bytes_per_rank: int | None,
    participants: list[int],
    links_by_port: dict[tuple[int, int], DirectedLink],
) -> dict[str, Any]:
    if algo != "ar_ring":
        return {
            "available": False,
            "reason": "algorithm-only reference is registered only for ar_ring",
        }
    if rank_count <= 1 or bytes_per_rank is None:
        return {
            "available": False,
            "reason": "rank_count and bytes_per_rank are required for the Ring formula",
        }
    participant_rates = {
        participant: sum(
            link.bandwidth_bps for (node, _), link in links_by_port.items() if node == participant
        )
        for participant in participants
    }
    if not participant_rates or min(participant_rates.values()) <= 0:
        return {
            "available": False,
            "reason": "participant injection bandwidth could not be derived from topology.csv",
        }
    ideal_bandwidth_bps = min(participant_rates.values())
    completion_ns = (
        2.0 * (rank_count - 1) / rank_count * bytes_per_rank * 8.0 / ideal_bandwidth_bps * 1e9
    )
    return {
        "available": True,
        "role": "sanity-reference-only",
        "formula": "2*(N-1)/N*M*8/B",
        "rank_count": rank_count,
        "bytes_per_rank": bytes_per_rank,
        "ideal_bandwidth_bps": ideal_bandwidth_bps,
        "alpha_ns": 0.0,
        "completion_time_ns": completion_ns,
    }


def compute_theory_from_traffic(
    context: TheoryContext,
    traffic_path: Path,
    config: TheoryConfig,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not traffic_path.exists():
        raise FileNotFoundError(f"required traffic file missing: {traffic_path}")

    transfers = parse_traffic(traffic_path)
    if not transfers:
        raise ValueError(f"traffic.csv contains no transfers: {traffic_path}")
    validate_transfers(transfers)

    algo = infer_algo(context.case_dir, config.algo, traffic_path)
    workload = infer_workload(config.workload, algo)
    participants = sorted({t.source for t in transfers} | {t.dest for t in transfers})
    rank_count = len(participants)
    bytes_per_rank, metadata_warnings = infer_bytes_per_rank(transfers, algo, config.bytes_per_rank)

    phase_results: list[dict[str, Any]] = []
    resource_usage: list[dict[str, Any]] = []
    all_warnings: list[str] = []
    phases = group_by_phase(transfers)

    for phase_id, phase_transfers in phases.items():
        phase_routes: list[tuple[Transfer, list[list[DirectedLink]]]] = []

        for transfer in phase_transfers:
            paths, warnings, route_complete = enumerate_candidate_paths(
                transfer.source,
                transfer.dest,
                context.routes,
                context.links_by_port,
                context.routing_policy,
            )
            task_warnings = [f"task {transfer.task_id}: {warning}" for warning in warnings]
            if not route_complete or not paths:
                detail = "; ".join(task_warnings) or "no complete path was resolved"
                raise ValueError(
                    f"route resolution failed for task {transfer.task_id} "
                    f"({transfer.source}->{transfer.dest}): {detail}"
                )
            all_warnings.extend(task_warnings)
            phase_routes.append((transfer, paths))

        route_solution = solve_phase_routes(phase_routes, context.nodes, config.route_mode)
        link_load_bits = route_solution["link_load_bits"]
        link_objects = route_solution["link_objects"]

        bottleneck_key = None
        bottleneck_time_ns = 0.0
        bottleneck_load_bits = 0.0
        bottleneck_capacity_bps = None
        for key, load_bits in link_load_bits.items():
            link = link_objects[key]
            time_ns = load_bits / link.bandwidth_bps * 1e9 if link.bandwidth_bps > 0 else math.inf
            if time_ns > bottleneck_time_ns:
                bottleneck_time_ns = time_ns
                bottleneck_key = key
                bottleneck_load_bits = load_bits
                bottleneck_capacity_bps = link.bandwidth_bps

        minimum_release_delay_ns = min(
            (transfer.delay_ns for transfer in phase_transfers), default=0.0
        )
        release_delays = {transfer.delay_ns for transfer in phase_transfers}
        if len(release_delays) <= 1:
            individual_release_bound_ns = (
                minimum_release_delay_ns + route_solution["network_bound_ns"]
            )
        else:
            individual_release_bound_ns = max(
                (
                    transfer.delay_ns
                    + isolated_transfer_bound_ns(
                        transfer,
                        paths,
                        context.nodes,
                        config.route_mode,
                    )
                    for transfer, paths in phase_routes
                ),
                default=0.0,
            )
        shared_release_bound_ns = minimum_release_delay_ns + route_solution["network_bound_ns"]
        phase_bound_ns = max(shared_release_bound_ns, individual_release_bound_ns)
        for key in sorted(link_load_bits):
            link = link_objects[key]
            load_bits = link_load_bits[key]
            serialization_bound_ns = (
                load_bits / link.bandwidth_bps * 1e9 if link.bandwidth_bps > 0 else math.inf
            )
            resource_usage.append(
                {
                    "phase_id": phase_id,
                    "link": key,
                    "load_bits": load_bits,
                    "bandwidth_bps": link.bandwidth_bps,
                    "serialization_bound_ns": serialization_bound_ns,
                    "is_bottleneck": key == bottleneck_key,
                }
            )
        phase_results.append(
            {
                "phase_id": phase_id,
                "transfer_count": len(phase_transfers),
                "phase_bytes": sum(t.bytes for t in phase_transfers),
                "lower_bound_ns": phase_bound_ns,
                "link_bound_ns": bottleneck_time_ns,
                "network_bound_ns": route_solution["network_bound_ns"],
                "path_delay_bound_ns": route_solution["path_delay_bound_ns"],
                "link_delay_bound_ns": route_solution["link_delay_bound_ns"],
                "switch_processing_delay_bound_ns": route_solution[
                    "switch_processing_delay_bound_ns"
                ],
                "minimum_release_delay_ns": minimum_release_delay_ns,
                "shared_release_bound_ns": shared_release_bound_ns,
                "individual_release_bound_ns": individual_release_bound_ns,
                "bottleneck_link": bottleneck_key,
                "bottleneck_link_load_bits": bottleneck_load_bits,
                "bottleneck_link_capacity_bps": bottleneck_capacity_bps,
                "dependencies": sorted({dep for t in phase_transfers for dep in t.deps}),
                "route_solver": route_solution["solver"],
                "scipy_used": route_solution["scipy_used"],
                "candidate_path_count": route_solution["candidate_path_count"],
                "multipath_transfer_count": route_solution["multipath_transfer_count"],
            }
        )

    critical_path_ns, phase_finish_ns = compute_critical_path(phase_results)
    total_wire_bytes = sum(t.bytes for t in transfers)
    per_rank_gbps = bandwidth_gbps(bytes_per_rank, critical_path_ns) if bytes_per_rank else None
    aggregate_gbps = (
        bandwidth_gbps(bytes_per_rank * rank_count, critical_path_ns)
        if bytes_per_rank and rank_count
        else None
    )
    wire_gbps = bandwidth_gbps(total_wire_bytes, critical_path_ns)
    bottleneck_phase = max(phase_results, key=lambda item: item["lower_bound_ns"])
    multipath_phase_count = sum(
        1 for phase in phase_results if phase["multipath_transfer_count"] > 0
    )

    if multipath_phase_count and not context.routing_policy.use_packet_spray:
        all_warnings.append(
            "multipath linear programming is an optimistic splittable-flow relaxation; "
            "the configured non-spray routing may attain a slower result"
        )

    assumptions = [
        "full-duplex directed links",
        "use routing_table.csv as static path source",
        "routing metrics and UseShortestPaths select eligible route candidates",
        "routing_table.csv compressed ranges are matched on demand without full matrix expansion",
        "unique paths use direct resource accounting; multipath phases use an optimal splittable-flow linear program",
        "phase-local traffic is concurrent",
        "traffic.csv delay is modeled as a release delay after phase dependencies become ready",
        "phase dependencies come from traffic.csv dependOnPhases",
        "protocol overhead ignored",
        "queueing ignored",
        "flow-control stalls ignored",
        "congestion-control convergence ignored",
        "reduce compute cost ignored",
        "host injection/receive bounds not modeled unless explicitly available",
        "algorithm schedule consistency validation not performed",
    ]

    algorithm_reference = ring_algorithm_reference(
        algo,
        rank_count,
        bytes_per_rank,
        participants,
        context.links_by_port,
    )
    input_coverage = {
        "network_topology": {
            "topology_csv": str(context.case_dir / "topology.csv"),
            "routing_table_csv": str(context.case_dir / "routing_table.csv"),
            "directed_link_count": context.directed_link_count,
        },
        "network_traffic": {
            "traffic_csv": str(traffic_path),
            "transfer_count": len(transfers),
            "phase_count": len(phase_results),
            "total_wire_bytes": total_wire_bytes,
        },
        "hardware_configuration": {
            "network_attribute_txt": str(context.case_dir / "network_attribute.txt"),
            "node_csv": (
                str(context.case_dir / "node.csv") if context.nodes.source_present else None
            ),
            "modeled": [
                "topology.csv bandwidth",
                "topology.csv link delay",
                "node.csv/default switch forward delay",
                "node.csv/default switch allocation delay",
            ],
            "context_only_attribute_count": len(context.attrs),
            **context.nodes.stats(),
        },
        "algorithm_configuration": {
            "workload": workload,
            "algorithm": algo,
            "rank_count": rank_count,
            "bytes_per_rank": bytes_per_rank,
            "schedule_source": str(traffic_path),
            "schedule_validation": "not-performed",
        },
    }

    theory = {
        "case_dir": str(context.case_dir),
        "workload": workload,
        "algo": algo,
        "support_level": support_level(algo),
        "model": "case-driven topology-aware phase",
        "route_mode": config.route_mode,
        "routing_policy": context.routing_policy.as_dict(),
        "multipath_phase_count": multipath_phase_count,
        "scipy_used": any(phase["scipy_used"] for phase in phase_results),
        "preferred_metric": config.metric,
        "rank_count": rank_count,
        "participants": participants,
        "bytes_per_rank": bytes_per_rank,
        "total_wire_bytes": total_wire_bytes,
        "phase_count": len(phase_results),
        "theory_completion_time_lower_bound_ns": critical_path_ns,
        "theory_per_rank_bandwidth_upper_bound_Gbps": per_rank_gbps,
        "theory_aggregate_payload_bandwidth_upper_bound_Gbps": aggregate_gbps,
        "theory_wire_bandwidth_upper_bound_Gbps": wire_gbps,
        "bottleneck_phase": bottleneck_phase["phase_id"],
        "bottleneck_type": "link" if bottleneck_phase.get("bottleneck_link") else "path-delay",
        "bottleneck_resource": bottleneck_phase.get("bottleneck_link"),
        "phase_finish_ns": phase_finish_ns,
        "phase_bounds": phase_results,
        "algorithm_reference": algorithm_reference,
        "input_coverage": input_coverage,
        "assumptions": assumptions,
        "warnings": sorted(set(metadata_warnings + all_warnings)),
        "network_attribute_keys_seen": sorted(context.attrs.keys()),
        **context.routes.stats(),
    }
    return theory, resource_usage


def compute_theory(case_dir: Path, config: TheoryConfig) -> dict[str, Any]:
    context = load_theory_context(case_dir)
    theory, _ = compute_theory_from_traffic(
        context,
        required_file(case_dir, "traffic.csv"),
        config,
    )
    return theory


def bandwidth_gbps(bytes_value: int | float | None, duration_ns: float) -> float | None:
    if bytes_value is None or duration_ns <= 0:
        return None
    return float(bytes_value) * 8.0 / duration_ns


def compute_critical_path(phase_results: list[dict[str, Any]]) -> tuple[float, dict[str, float]]:
    phase_by_id = {int(item["phase_id"]): item for item in phase_results}
    finish: dict[int, float] = {}
    visiting: set[int] = set()

    def phase_finish(phase_id: int) -> float:
        if phase_id in finish:
            return finish[phase_id]
        if phase_id in visiting:
            raise ValueError(f"cycle detected in phase dependencies at phase {phase_id}")
        visiting.add(phase_id)
        phase = phase_by_id[phase_id]
        deps = [dep for dep in phase.get("dependencies", []) if dep in phase_by_id]
        start = max((phase_finish(dep) for dep in deps), default=0.0)
        finish[phase_id] = start + float(phase["lower_bound_ns"])
        visiting.remove(phase_id)
        return finish[phase_id]

    for phase_id in phase_by_id:
        phase_finish(phase_id)
    return max(finish.values(), default=0.0), {str(k): v for k, v in sorted(finish.items())}
