#!/usr/bin/env python3
"""Generate a routing-derived DeepSeek-V4-style MegaMoE case for ns-3-UB.

The generator models the network-visible part of expert parallelism.  Each
source rank owns a set of input tokens, routes every token to ``top_k``
distinct experts, and aggregates those token assignments into variable-size
Dispatch and Combine transfers between source and expert-owner ranks.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from copy import deepcopy
from collections import Counter, defaultdict
from pathlib import Path
from typing import Mapping, Sequence


TRAFFIC_HEADER = [
    "taskId",
    "sourceNode",
    "destNode",
    "dataSize(Byte)",
    "opType",
    "priority",
    "delay",
    "phaseId",
    "dependOnPhases",
]
# Compatibility name used by the original fixed-template generator.
HEADER = TRAFFIC_HEADER

ROUTING_DISTRIBUTIONS = ("uniform-random", "power-law", "lognormal")

# Keep the small profile subset used by this generator local and deterministic.
# The full source profiles live in the serving-sim repository, but generated
# cases must remain runnable without an installation of that repository.
HARDWARE_PROFILES: dict[str, dict[str, object]] = {
    "950DT": {
        "profile_id": "950DT",
        "compute": {"cube_tflops": {"bf16": 486}},
        "memory": {"hbm": {"bandwidth_tb_per_s": 4}},
        "source": {"kind": "builtin", "description": "Ascend 950DT profile"},
    },
    "950PR": {
        "profile_id": "950PR",
        "compute": {"cube_tflops": {"bf16": 432}},
        "memory": {"hbm": {"bandwidth_tb_per_s": 1.6}},
        "source": {"kind": "builtin", "description": "Ascend 950PR profile"},
    },
}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse generator arguments.

    ``--dispatch-bytes`` and ``--combine-bytes`` are retained as aliases for
    older examples.  In the routing-derived model they mean the payload bytes
    represented by one routed token; Dispatch and Combine therefore conserve
    bytes by construction.
    """

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="case output directory")
    parser.add_argument("--ranks", type=int, default=4, help="number of active UBPU ranks")
    parser.add_argument("--experts", type=int, default=8, help="number of routed experts")
    parser.add_argument(
        "--tokens-per-rank",
        type=int,
        default=None,
        help="input tokens owned by each source rank (default: 8, or blocks*token-block-size)",
    )
    parser.add_argument(
        "--top-k",
        "--topk",
        dest="top_k",
        type=int,
        default=2,
        help="distinct experts selected by each token",
    )
    parser.add_argument(
        "--token-block-size",
        type=int,
        default=1,
        help="number of source-rank tokens represented by one dispatch block",
    )
    parser.add_argument("--seed", type=int, default=0, help="routing RNG seed")
    parser.add_argument(
        "--routing-distribution",
        "--distribution",
        dest="routing_distribution",
        choices=ROUTING_DISTRIBUTIONS,
        default="uniform-random",
        help="expert sampling distribution; balanced routing is intentionally unsupported",
    )
    parser.add_argument(
        "--token-bytes",
        "--dispatch-bytes",
        "--combine-bytes",
        dest="token_bytes",
        type=int,
        default=None,
        help="payload bytes represented by one routed token (default: hidden-size*dtype-bytes)",
    )
    parser.add_argument("--link-bandwidth", default="400Gbps")
    parser.add_argument("--link-delay", default="10ns")
    parser.add_argument("--priority", type=int, default=7)
    parser.add_argument("--delay", default="0ns")

    parser.add_argument(
        "--experts-per-wave",
        "--wave-size",
        dest="experts_per_wave",
        type=int,
        default=1,
        help="local experts grouped into one compute wave (default: 1)",
    )
    parser.add_argument("--hidden-size", type=int, default=7168)
    parser.add_argument("--intermediate-size", type=int, default=3072)
    parser.add_argument("--dtype-bytes", type=int, default=2)
    parser.add_argument("--compute-utilization", type=float, default=1.0)
    parser.add_argument("--hbm-utilization", type=float, default=1.0)
    parser.add_argument(
        "--hardware-profile",
        "--profile",
        dest="hardware_profile",
        default=None,
        help="950DT, 950PR, or a JSON profile path (default: 950DT)",
    )

    # Kept as accepted compatibility options for callers of the old fixed
    # five-stage generator.  Their values are recorded in generator.json.
    parser.add_argument("--blocks", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--l1-flops", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--act-flops", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--l2-flops", type=int, default=None, help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def args() -> argparse.Namespace:
    """Compatibility wrapper for callers that imported the old ``args`` helper."""

    return parse_args()


def compute_ns(flops: int, profile: Mapping[str, object]) -> int:
    """Compatibility helper returning compute-bound BF16 roofline time."""

    compute = profile.get("compute", {})
    if not isinstance(compute, Mapping):
        raise ValueError("hardware profile.compute must be an object")
    key = "cube_tflops" if "cube_tflops" in compute else "cube_plus_vector_tflops"
    tflops = _profile_number(compute, (key, "bf16"))
    if flops < 0:
        raise ValueError("compute FLOPs must be non-negative")
    return max(1, math.ceil(flops / (tflops * 1000.0)))


def _profile_number(profile: Mapping[str, object], path: Sequence[str]) -> float:
    value: object = profile
    for key in path:
        if not isinstance(value, Mapping) or key not in value:
            raise ValueError(f"hardware profile missing {'/'.join(path)}")
        value = value[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"hardware profile {'/'.join(path)} must be numeric")
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"hardware profile {'/'.join(path)} must be positive")
    return value


def _load_hardware_profile(
    profile_spec: str | Path | Mapping[str, object] | None,
) -> tuple[dict[str, object], str]:
    """Load a built-in or JSON profile and return it with provenance."""

    if profile_spec is None:
        profile_name = "950DT"
        return deepcopy(HARDWARE_PROFILES[profile_name]), f"builtin:{profile_name}"
    if isinstance(profile_spec, Mapping):
        return deepcopy(dict(profile_spec)), "provided-mapping"
    profile_text = str(profile_spec)
    profile_name = Path(profile_text).stem
    if profile_text in HARDWARE_PROFILES:
        return deepcopy(HARDWARE_PROFILES[profile_text]), f"builtin:{profile_text}"
    if profile_name in HARDWARE_PROFILES and not Path(profile_text).exists():
        return deepcopy(HARDWARE_PROFILES[profile_name]), f"builtin:{profile_name}"
    profile_path = Path(profile_text)
    try:
        with profile_path.open(encoding="utf-8") as file:
            loaded = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot load hardware profile {profile_text!r}: {error}") from error
    if not isinstance(loaded, Mapping):
        raise ValueError("hardware profile JSON must contain an object")
    return deepcopy(dict(loaded)), str(profile_path.resolve())


def roofline_duration_ns(
    flops: int,
    hbm_bytes: int,
    profile: Mapping[str, object],
    *,
    compute_utilization: float = 1.0,
    hbm_utilization: float = 1.0,
) -> int:
    """Return ``ceil(max(FLOPs/TFLOPS, HBM bytes/bandwidth))`` in ns."""

    if flops < 0 or hbm_bytes < 0:
        raise ValueError("roofline FLOPs and HBM bytes must be non-negative")
    if not 0 < compute_utilization <= 1:
        raise ValueError("--compute-utilization must satisfy 0 < value <= 1")
    if not 0 < hbm_utilization <= 1:
        raise ValueError("--hbm-utilization must satisfy 0 < value <= 1")
    tflops = _profile_number(profile, ("compute", "cube_tflops", "bf16"))
    bandwidth_tb_per_s = _profile_number(profile, ("memory", "hbm", "bandwidth_tb_per_s"))
    compute_ns_value = flops / (tflops * compute_utilization * 1000.0)
    hbm_ns_value = hbm_bytes / (bandwidth_tb_per_s * hbm_utilization * 1000.0)
    return max(1, math.ceil(max(compute_ns_value, hbm_ns_value)))


def _roofline_components(
    flops: int,
    hbm_bytes: int,
    profile: Mapping[str, object],
    compute_utilization: float,
    hbm_utilization: float,
) -> dict[str, object]:
    tflops = _profile_number(profile, ("compute", "cube_tflops", "bf16"))
    bandwidth_tb_per_s = _profile_number(profile, ("memory", "hbm", "bandwidth_tb_per_s"))
    compute_ns_value = flops / (tflops * compute_utilization * 1000.0)
    hbm_ns_value = hbm_bytes / (bandwidth_tb_per_s * hbm_utilization * 1000.0)
    return {
        "flops": flops,
        "hbm_bytes": hbm_bytes,
        "compute_bound_ns": compute_ns_value,
        "hbm_bound_ns": hbm_ns_value,
        "duration_ns": max(1, math.ceil(max(compute_ns_value, hbm_ns_value))),
        "bottleneck": "compute" if compute_ns_value >= hbm_ns_value else "hbm",
    }


def expert_owner(expert_id: int, experts: int, ranks: int) -> int:
    """Return the deterministic contiguous, near-even expert owner rank."""

    # Assign ``divmod(experts, ranks)`` sized contiguous intervals, with the
    # first ``experts % ranks`` ranks receiving one extra expert.  When there
    # are more ranks than experts, the first experts ranks own one expert each
    # and the remaining ranks are intentionally empty.
    base, remainder = divmod(experts, ranks)
    large_rank_span = base + 1
    if expert_id < remainder * large_rank_span:
        return expert_id // large_rank_span
    return remainder + (expert_id - remainder * large_rank_span) // max(base, 1)


def expert_owners(experts: int, ranks: int) -> list[int]:
    return [expert_owner(expert_id, experts, ranks) for expert_id in range(experts)]


def experts_by_rank(experts: int, ranks: int) -> list[list[int]]:
    owners = expert_owners(experts, ranks)
    result = [[] for _ in range(ranks)]
    for expert_id, rank in enumerate(owners):
        result[rank].append(expert_id)
    return result


def _weighted_sample_without_replacement(
    rng: random.Random, weights: Sequence[float], count: int
) -> list[int]:
    """Sample distinct indexes using positive weights and one RNG stream."""

    if count == len(weights):
        return list(range(len(weights)))
    keys = []
    for index, weight in enumerate(weights):
        if not math.isfinite(weight) or weight <= 0:
            raise ValueError("routing weights must be finite and positive")
        # Efraimidis-Spirakis keys, expressed in log space to avoid underflow.
        draw = max(rng.random(), float.fromhex("0x0.0000000000001p-1022"))
        keys.append((math.log(draw) / weight, index))
    keys.sort(reverse=True)
    return [index for _, index in keys[:count]]


def sample_top_k(
    rng: random.Random,
    experts: int,
    top_k: int,
    distribution: str,
    *,
    lognormal_weights: Sequence[float] | None = None,
) -> list[int]:
    """Sample one token's expert IDs with no replacement."""

    if distribution == "uniform-random":
        return rng.sample(range(experts), top_k)
    if distribution == "power-law":
        weights = [1.0 / ((expert_id + 1) ** 1.0) for expert_id in range(experts)]
        return _weighted_sample_without_replacement(rng, weights, top_k)
    if distribution == "lognormal":
        if lognormal_weights is None:
            lognormal_weights = [rng.lognormvariate(0.0, 1.0) for _ in range(experts)]
        return _weighted_sample_without_replacement(rng, lognormal_weights, top_k)
    raise ValueError(
        f"unsupported routing distribution {distribution!r}; "
        f"choose one of {', '.join(ROUTING_DISTRIBUTIONS)}"
    )


def generate_routing(
    ranks: int,
    experts: int,
    tokens_per_rank: int,
    top_k: int,
    distribution: str,
    seed: int,
) -> list[list[list[int]]]:
    """Generate ``routing[source_rank][token_index] -> expert IDs``."""

    if distribution not in ROUTING_DISTRIBUTIONS:
        raise ValueError(
            f"unsupported routing distribution {distribution!r}; "
            f"balanced routing is unsupported; choose {', '.join(ROUTING_DISTRIBUTIONS)}"
        )
    rng = random.Random(seed)
    lognormal_weights = None
    if distribution == "lognormal":
        # A single seeded expert prior gives a stable skew shared by all source
        # ranks and keeps the distribution an explicit workload property.
        lognormal_weights = [rng.lognormvariate(0.0, 1.0) for _ in range(experts)]
    return [
        [
            sample_top_k(
                rng,
                experts,
                top_k,
                distribution,
                lognormal_weights=lognormal_weights,
            )
            for _ in range(tokens_per_rank)
        ]
        for _ in range(ranks)
    ]


def _block_ranges(tokens_per_rank: int, token_block_size: int) -> list[tuple[int, int]]:
    return [
        (start, min(start + token_block_size, tokens_per_rank))
        for start in range(0, tokens_per_rank, token_block_size)
    ]


def _pair_counts(
    routing: Sequence[Sequence[Sequence[int]]],
    owners: Sequence[int],
    source_rank: int,
    start: int,
    end: int,
) -> Counter[tuple[int, int]]:
    counts: Counter[tuple[int, int]] = Counter()
    for token_experts in routing[source_rank][start:end]:
        for expert_id in token_experts:
            counts[(source_rank, owners[expert_id])] += 1
    return counts


def _write_topology(output: Path, ranks: int, bandwidth: str, delay: str) -> None:
    peer_ports = {
        node: {
            peer: port
            for port, peer in enumerate(peer for peer in range(ranks) if peer != node)
        }
        for node in range(ranks)
    }
    output.mkdir(parents=True, exist_ok=True)
    with (output / "node.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["nodeId", "nodeType", "portNum", "allocationDelay", "forwardDelay", "systemId"]
        )
        writer.writerow([f"0..{ranks - 1}", "DEVICE", max(0, ranks - 1), "0ns", "1ns", 0])
    with (output / "topology.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["nodeId1", "portId1", "nodeId2", "portId2", "bandwidth", "delay"])
        for source in range(ranks):
            for destination in range(source + 1, ranks):
                writer.writerow(
                    [
                        source,
                        peer_ports[source][destination],
                        destination,
                        peer_ports[destination][source],
                        bandwidth,
                        delay,
                    ]
                )
    with (output / "routing_table.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"])
        for source in range(ranks):
            for destination in range(ranks):
                if source == destination:
                    continue
                writer.writerow(
                    [
                        source,
                        destination,
                        peer_ports[destination][source],
                        peer_ports[source][destination],
                        1,
                    ]
                )


def generate_topology(output: Path, ranks: int, bandwidth: str, delay: str) -> None:
    """Compatibility wrapper retained for the old topology helper API."""

    _write_topology(output, ranks, bandwidth, delay)


def _write_network_attributes(output: Path) -> None:
    (output / "network_attribute.txt").write_text(
        'default ns3::UbApp::TransportMode "RTP"\n'
        'default ns3::UbApp::EnableMultiPath "false"\n'
        'global UB_TRACE_ENABLE "true"\n'
        'global UB_TASK_TRACE_ENABLE "true"\n'
        'global UB_PARSE_TRACE_ENABLE "false"\n',
        encoding="utf-8",
    )


def _serialize_pair_counts(counts: Mapping[tuple[int, int], int]) -> dict[str, int]:
    return {
        f"{source}->{destination}": count
        for (source, destination), count in sorted(counts.items())
    }


def generate_case(
    output: Path,
    *,
    ranks: int,
    experts: int,
    tokens_per_rank: int,
    top_k: int,
    token_block_size: int,
    seed: int,
    routing_distribution: str,
    token_bytes: int | None = None,
    experts_per_wave: int = 1,
    hidden_size: int = 7168,
    intermediate_size: int = 3072,
    dtype_bytes: int = 2,
    compute_utilization: float = 1.0,
    hbm_utilization: float = 1.0,
    hardware_profile: str | Path | Mapping[str, object] | None = None,
    link_bandwidth: str = "400Gbps",
    link_delay: str = "10ns",
    priority: int = 7,
    delay: str = "0ns",
    legacy_options: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Generate all case artifacts and return the JSON-serializable metadata."""

    if ranks < 1:
        raise ValueError("--ranks must be positive")
    if experts < 1:
        raise ValueError("--experts must be positive")
    if tokens_per_rank < 1:
        raise ValueError("--tokens-per-rank must be positive")
    if token_block_size < 1:
        raise ValueError("--token-block-size must be positive")
    if experts_per_wave < 1:
        raise ValueError("--experts-per-wave must be positive")
    if experts_per_wave > experts:
        raise ValueError("--experts-per-wave must be no greater than --experts")
    if hidden_size < 1:
        raise ValueError("--hidden-size must be positive")
    if intermediate_size < 1:
        raise ValueError("--intermediate-size must be positive")
    if dtype_bytes < 1:
        raise ValueError("--dtype-bytes must be positive")
    if not 1 <= top_k <= experts:
        raise ValueError("--top-k must satisfy 1 <= top-k <= experts")
    if not 0 <= priority <= 7:
        raise ValueError("--priority must be in the range 0..7")
    if token_bytes is not None and token_bytes < 1:
        raise ValueError("--token-bytes must be positive")
    if not 0 < compute_utilization <= 1:
        raise ValueError("--compute-utilization must satisfy 0 < value <= 1")
    if not 0 < hbm_utilization <= 1:
        raise ValueError("--hbm-utilization must satisfy 0 < value <= 1")
    if routing_distribution not in ROUTING_DISTRIBUTIONS:
        raise ValueError(
            f"unsupported routing distribution {routing_distribution!r}; "
            f"balanced routing is unsupported; choose {', '.join(ROUTING_DISTRIBUTIONS)}"
        )

    profile, profile_provenance = _load_hardware_profile(hardware_profile)
    # ``token_bytes`` remains a compatibility override.  New cases derive
    # activation payload size from the explicit model dtype and hidden size.
    token_payload_bytes = token_bytes if token_bytes is not None else hidden_size * dtype_bytes

    block_ranges = _block_ranges(tokens_per_rank, token_block_size)
    block_count = len(block_ranges)
    if ranks * block_count * max(experts, 1) * 8 > 0xFFFFFFFF:
        raise ValueError("routing blocks produce more phase IDs than traffic.csv supports")
    output.mkdir(parents=True, exist_ok=True)
    _write_topology(output, ranks, link_bandwidth, link_delay)
    _write_network_attributes(output)

    owners = expert_owners(experts, ranks)
    owner_expert_lists = experts_by_rank(experts, ranks)
    if experts_per_wave > max(len(local_experts) for local_experts in owner_expert_lists):
        raise ValueError("--experts-per-wave must be no greater than the largest local expert count")
    routing = generate_routing(
        ranks, experts, tokens_per_rank, top_k, routing_distribution, seed
    )
    expert_counts = [0] * experts
    for source_routes in routing:
        for token_experts in source_routes:
            if len(token_experts) != len(set(token_experts)):
                raise AssertionError("top-k routing unexpectedly contains duplicate experts")
            for expert_id in token_experts:
                expert_counts[expert_id] += 1

    rows: list[list[object]] = []
    phase_metadata: list[dict[str, object]] = []
    compute_tasks: list[dict[str, object]] = []
    owner_local_blocks: list[dict[str, object]] = []
    dispatch_counts_by_block: list[dict[str, int]] = []
    combine_counts_by_block: list[dict[str, int]] = []
    local_assignment_count = 0
    remote_assignment_count = 0
    task_id = 0
    next_phase_id = 0

    def allocate_phase() -> int:
        nonlocal next_phase_id
        if next_phase_id > 0xFFFFFFFF:
            raise ValueError("generated phase IDs exceed traffic.csv uint32 range")
        phase_id = next_phase_id
        next_phase_id += 1
        return phase_id

    def add_row(
        source: int,
        destination: int,
        data_size: int,
        op_type: str,
        phase_id: int,
        dependencies: Sequence[int],
    ) -> int:
        nonlocal task_id
        if data_size < 0 or data_size > 0xFFFFFFFF:
            raise ValueError("traffic dataSize exceeds the uint32 range")
        rows.append(
            [
                task_id,
                source,
                destination,
                max(1, int(data_size)),
                op_type,
                priority,
                delay,
                phase_id,
                " ".join(str(item) for item in dependencies),
            ]
        )
        task_id += 1
        return task_id - 1

    def add_compute(
        *,
        source: int,
        phase_id: int,
        dependencies: Sequence[int],
        kind: str,
        block_id: int,
        owner_rank: int | None,
        wave_id: int | None,
        token_expert_count: int,
        flops: int,
        hbm_bytes: int,
    ) -> int:
        roofline = _roofline_components(
            flops, hbm_bytes, profile, compute_utilization, hbm_utilization
        )
        compute_task_id = add_row(source, source, int(roofline["duration_ns"]), "COMPUTE", phase_id, dependencies)
        record = {
            "task_id": compute_task_id,
            "kind": kind,
            "phase_id": phase_id,
            "block_id": block_id,
            "owner_rank": owner_rank,
            "source_rank": source,
            "wave_id": wave_id,
            "token_expert_count": token_expert_count,
            "flops": flops,
            "hbm_bytes": hbm_bytes,
            "duration_ns": roofline["duration_ns"],
            "roofline": roofline,
        }
        compute_tasks.append(record)
        return compute_task_id

    # Every owner-local token block is split by expert wave.  Dispatch phases
    # have no dependencies, so a later wave can communicate while the current
    # wave is in L1/L2.  L1/L2/Combine are phase-level edges because the ns-3
    # loader implements dependencies as all-of barriers.
    for source_rank in range(ranks):
        for block_index, (start, end) in enumerate(block_ranges):
            block_id = source_rank * block_count + block_index
            pair_counts = _pair_counts(routing, owners, source_rank, start, end)
            dispatch_counts_by_block.append(_serialize_pair_counts(pair_counts))

            combine_counts = Counter(
                {
                    (destination, source): count
                    for (source, destination), count in pair_counts.items()
                }
            )
            combine_counts_by_block.append(_serialize_pair_counts(combine_counts))

            block_local = pair_counts.get((source_rank, source_rank), 0)
            block_total = sum(pair_counts.values())
            local_assignment_count += block_local
            remote_assignment_count += block_total - block_local
            block_combine_phases: list[int] = []
            for owner_rank, local_experts in enumerate(owner_expert_lists):
                if not local_experts:
                    continue
                expert_to_wave = {
                    expert_id: index // experts_per_wave
                    for index, expert_id in enumerate(local_experts)
                }
                wave_counts: dict[int, Counter[int]] = defaultdict(Counter)
                for token_experts in routing[source_rank][start:end]:
                    for expert_id in token_experts:
                        if owners[expert_id] == owner_rank:
                            wave_counts[expert_to_wave[expert_id]][expert_id] += 1

                previous_l2_phase: int | None = None
                for wave_id in range((len(local_experts) + experts_per_wave - 1) // experts_per_wave):
                    expert_counts_for_wave = wave_counts.get(wave_id, Counter())
                    token_expert_count = sum(expert_counts_for_wave.values())
                    # Keep sparse routing phases runnable.  A zero-count wave
                    # gets no L1/L2 work and therefore cannot impose a false
                    # cross-wave barrier on a later non-empty wave.
                    if token_expert_count == 0:
                        continue
                    # Local ownership has no network transfer, but still needs
                    # a concrete phase row so the all-of phase loader can index
                    # and complete it. LOCAL_READY is zero-cost bookkeeping;
                    # unlike COMPUTE it does not consume the UBPU slot.
                    dispatch_phase = allocate_phase()
                    l1_phase = allocate_phase()
                    l2_phase = allocate_phase()
                    combine_phase = allocate_phase()
                    l1_dependencies = [dispatch_phase]
                    if previous_l2_phase is not None:
                        l1_dependencies.append(previous_l2_phase)

                    dispatch_task_ids = []
                    pair_count = sum(
                        count
                        for expert_id, count in expert_counts_for_wave.items()
                        if owners[expert_id] == owner_rank
                    )
                    if owner_rank != source_rank:
                        dispatch_task_ids.append(
                            add_row(
                                source_rank,
                                owner_rank,
                                pair_count * token_payload_bytes,
                                "URMA_WRITE",
                                dispatch_phase,
                                [],
                            )
                        )
                    else:
                        dispatch_task_ids.append(
                            add_row(
                                source_rank,
                                source_rank,
                                1,
                                "LOCAL_READY",
                                dispatch_phase,
                                [],
                            )
                        )
                    phase_metadata.append(
                        {
                            "phase_id": dispatch_phase,
                            "kind": "dispatch",
                            "block_id": block_id,
                            "source_rank": source_rank,
                            "owner_rank": owner_rank,
                            "token_start": start,
                            "token_count": end - start,
                            "token_expert_count": token_expert_count,
                            "expert_ids": sorted(expert_counts_for_wave),
                            "expert_counts": dict(sorted(expert_counts_for_wave.items())),
                            "depends_on": [],
                            "wave_id": wave_id,
                            "task_ids": dispatch_task_ids,
                            "network": owner_rank != source_rank,
                            "materialization": "network-task"
                            if owner_rank != source_rank
                            else "local-ready-task",
                        }
                    )

                    l1_flops = token_expert_count * 4 * hidden_size * intermediate_size
                    l1_hbm_bytes = token_expert_count * (hidden_size + intermediate_size) * dtype_bytes
                    add_compute(
                        source=owner_rank,
                        phase_id=l1_phase,
                        dependencies=l1_dependencies,
                        kind="l1",
                        block_id=block_id,
                        owner_rank=owner_rank,
                        wave_id=wave_id,
                        token_expert_count=token_expert_count,
                        flops=l1_flops,
                        hbm_bytes=l1_hbm_bytes,
                    )
                    phase_metadata.append(
                        {
                            "phase_id": l1_phase,
                            "kind": "l1",
                            "block_id": block_id,
                            "source_rank": source_rank,
                            "owner_rank": owner_rank,
                            "wave_id": wave_id,
                            "depends_on": l1_dependencies,
                            "token_expert_count": token_expert_count,
                            "flops": l1_flops,
                            "hbm_bytes": l1_hbm_bytes,
                            "epilogue": "ACT fused into L1 epilogue; no standalone network task",
                        }
                    )

                    l2_flops = token_expert_count * 2 * hidden_size * intermediate_size
                    l2_hbm_bytes = token_expert_count * (intermediate_size + hidden_size) * dtype_bytes
                    add_compute(
                        source=owner_rank,
                        phase_id=l2_phase,
                        dependencies=[l1_phase],
                        kind="l2",
                        block_id=block_id,
                        owner_rank=owner_rank,
                        wave_id=wave_id,
                        token_expert_count=token_expert_count,
                        flops=l2_flops,
                        hbm_bytes=l2_hbm_bytes,
                    )
                    phase_metadata.append(
                        {
                            "phase_id": l2_phase,
                            "kind": "l2",
                            "block_id": block_id,
                            "source_rank": source_rank,
                            "owner_rank": owner_rank,
                            "wave_id": wave_id,
                            "depends_on": [l1_phase],
                            "token_expert_count": token_expert_count,
                            "flops": l2_flops,
                            "hbm_bytes": l2_hbm_bytes,
                            "epilogue": "L2 output is ready for Combine",
                        }
                    )
                    combine_task_ids = []
                    if owner_rank != source_rank:
                        combine_count = pair_count
                        combine_task_ids = [
                            add_row(
                                owner_rank,
                                source_rank,
                                combine_count * token_payload_bytes,
                                "URMA_WRITE",
                                combine_phase,
                                [l2_phase],
                            )
                        ]
                    else:
                        combine_task_ids = [
                            add_row(
                                source_rank,
                                source_rank,
                                1,
                                "LOCAL_READY",
                                combine_phase,
                                [l2_phase],
                            )
                        ]
                    phase_metadata.append(
                        {
                            "phase_id": combine_phase,
                            "kind": "combine",
                            "block_id": block_id,
                            "source_rank": source_rank,
                            "owner_rank": owner_rank,
                            "wave_id": wave_id,
                            "depends_on": [l2_phase],
                            "token_expert_count": token_expert_count,
                            "bytes": pair_count * token_payload_bytes,
                            "task_ids": combine_task_ids,
                            "network": owner_rank != source_rank,
                            "materialization": "network-task"
                            if owner_rank != source_rank
                            else "local-ready-task",
                        }
                    )
                    block_combine_phases.append(combine_phase)
                    owner_local_blocks.append(
                        {
                            "block_id": block_id,
                            "source_rank": source_rank,
                            "owner_rank": owner_rank,
                            "wave_id": wave_id,
                            "expert_ids": sorted(expert_counts_for_wave),
                            "token_expert_count": token_expert_count,
                            "dispatch_phase": dispatch_phase,
                            "l1_phase": l1_phase,
                            "l2_phase": l2_phase,
                            "combine_phase": combine_phase,
                            "dispatch_bytes": pair_count * token_payload_bytes,
                            "combine_bytes": pair_count * token_payload_bytes,
                            "network": owner_rank != source_rank,
                        }
                    )
                    previous_l2_phase = l2_phase

            reduce_phase = allocate_phase()
            reduce_flops = (end - start) * top_k * hidden_size * 2
            reduce_hbm_bytes = (end - start) * (top_k + 1) * hidden_size * dtype_bytes
            reduce_dependencies = block_combine_phases
            # Every owner wave has a Combine phase. For local ownership that
            # phase is a LOCAL_READY task depending on L2, so the source-side
            # reduction has one clear dependency per owner wave without
            # duplicate local-L2 edges.
            add_compute(
                source=source_rank,
                phase_id=reduce_phase,
                dependencies=reduce_dependencies,
                kind="combine_reduce",
                block_id=block_id,
                owner_rank=None,
                wave_id=None,
                token_expert_count=(end - start) * top_k,
                flops=reduce_flops,
                hbm_bytes=reduce_hbm_bytes,
            )
            phase_metadata.append(
                {
                    "phase_id": reduce_phase,
                    "kind": "combine_reduce",
                    "block_id": block_id,
                    "source_rank": source_rank,
                    "wave_id": None,
                    "depends_on": reduce_dependencies,
                    "token_count": end - start,
                    "top_k": top_k,
                    "flops": reduce_flops,
                    "hbm_bytes": reduce_hbm_bytes,
                }
            )

    traffic_path = output / "traffic.csv"
    with traffic_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(TRAFFIC_HEADER)
        writer.writerows(rows)

    logical_assignment_count = ranks * tokens_per_rank * top_k
    metadata: dict[str, object] = {
        "generator": "dsv4-megamoe",
        "generator_version": 3,
        "ranks": ranks,
        "experts": experts,
        "tokens_per_rank": tokens_per_rank,
        "total_tokens": ranks * tokens_per_rank,
        "top_k": top_k,
        "token_block_size": token_block_size,
        "token_block_count_per_rank": block_count,
        "seed": seed,
        "routing_distribution": routing_distribution,
        "token_bytes": token_payload_bytes,
        "token_payload_bytes": token_payload_bytes,
        "hidden_size": hidden_size,
        "intermediate_size": intermediate_size,
        "dtype_bytes": dtype_bytes,
        "experts_per_wave": experts_per_wave,
        "compute_utilization": compute_utilization,
        "hbm_utilization": hbm_utilization,
        "expert_owner_by_id": owners,
        "experts_by_rank": experts_by_rank(experts, ranks),
        "expert_counts": expert_counts,
        "routing": routing,
        "dispatch_counts_by_block": dispatch_counts_by_block,
        "combine_counts_by_block": combine_counts_by_block,
        "local_assignment_count": local_assignment_count,
        "remote_assignment_count": remote_assignment_count,
        "logical_assignment_count": logical_assignment_count,
        "logical_payload_bytes": logical_assignment_count * token_payload_bytes,
        "dispatch_remote_bytes": remote_assignment_count * token_payload_bytes,
        "combine_remote_bytes": remote_assignment_count * token_payload_bytes,
        "payload_conservation": True,
        "include_local_in_traffic": False,
        "traffic_rows": len(rows),
        "phase_contract": {
            "version": 2,
            "scope": "source-rank token block and owner-local expert wave",
            "dispatch": "one independent phase per owner-local block wave; remote uses URMA_WRITE and local uses LOCAL_READY",
            "l1": "COMPUTE phase depends on its Dispatch and previous wave L2 for the same owner",
            "act": "L1 epilogue metadata only; ACT is not a standalone network task",
            "l2": "COMPUTE phase depends on corresponding L1",
            "combine": "remote transfer depends on corresponding L2; local combine uses LOCAL_READY",
            "combine_reduce": "source-local COMPUTE depends on all block Combine/L2 phases",
            "next_wave_dispatch": "independent from previous wave compute and may start early",
            "phase_metadata": phase_metadata,
        },
        "owner_local_blocks": owner_local_blocks,
        "compute_tasks": compute_tasks,
        "roofline": {
            "profile": profile,
            "profile_provenance": profile_provenance,
            "throughput_units": {"cube_tflops_bf16": "TFLOP/s", "hbm_bandwidth": "TB/s"},
            "duration_units": "ns",
            "formula": "ceil(max(FLOPs/(cube_tflops_bf16*compute_utilization*1000), HBM_bytes/(hbm_TB_per_s*hbm_utilization*1000)))",
            "activation_accounting": {
                "dtype_bytes": dtype_bytes,
                "l1_hbm_bytes_per_token_expert": f"({hidden_size}+{intermediate_size})*dtype_bytes",
                "l2_hbm_bytes_per_token_expert": f"({intermediate_size}+{hidden_size})*dtype_bytes",
                "combine_reduce_hbm_bytes_per_token": f"(top_k+1)*{hidden_size}*dtype_bytes",
            },
        },
        "topology": {
            "kind": "fully-connected-device",
            "link_bandwidth": link_bandwidth,
            "link_delay": link_delay,
            "routing": "direct shortest owner-rank paths; no ring collective",
        },
    }
    if legacy_options:
        metadata["legacy_options"] = {
            key: str(value) if isinstance(value, Path) else value
            for key, value in legacy_options.items()
        }
    (output / "generator.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return metadata


def _resolve_tokens_per_rank(arguments: argparse.Namespace) -> int:
    if arguments.tokens_per_rank is not None:
        return arguments.tokens_per_rank
    if arguments.blocks is not None:
        if arguments.blocks < 1:
            raise ValueError("--blocks must be positive")
        return arguments.blocks * arguments.token_block_size
    return 8


def main(argv: Sequence[str] | None = None) -> int:
    arguments = parse_args(argv)
    try:
        tokens_per_rank = _resolve_tokens_per_rank(arguments)
        legacy_options = {
            name: getattr(arguments, name)
            for name in ("blocks", "l1_flops", "act_flops", "l2_flops", "hardware_profile")
            if getattr(arguments, name) is not None
        }
        metadata = generate_case(
            arguments.output,
            ranks=arguments.ranks,
            experts=arguments.experts,
            tokens_per_rank=tokens_per_rank,
            top_k=arguments.top_k,
            token_block_size=arguments.token_block_size,
            seed=arguments.seed,
            routing_distribution=arguments.routing_distribution,
            token_bytes=arguments.token_bytes,
            experts_per_wave=arguments.experts_per_wave,
            hidden_size=arguments.hidden_size,
            intermediate_size=arguments.intermediate_size,
            dtype_bytes=arguments.dtype_bytes,
            compute_utilization=arguments.compute_utilization,
            hbm_utilization=arguments.hbm_utilization,
            hardware_profile=arguments.hardware_profile,
            link_bandwidth=arguments.link_bandwidth,
            link_delay=arguments.link_delay,
            priority=arguments.priority,
            delay=arguments.delay,
            legacy_options=legacy_options,
        )
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
    print(f"generated {metadata['traffic_rows']} traffic tasks in {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
