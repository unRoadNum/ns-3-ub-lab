#!/usr/bin/env python3
"""Generate ten EP352 MoE dispatch traffic files for the A6 topology."""

import argparse
import csv
import math
import random
from collections import Counter
from itertools import chain
from pathlib import Path


NPU_COUNT = 352
NPUS_PER_POD = 72
BATCH_SIZES = (8, 16, 32, 64, 256)
TOP_K = 8
# BS256 * Top-8 * 7224 bytes gives 14.109375 MiB per expert on average.
BYTES_PER_ROUTED_TOKEN = 7224
# Fit to the reference peak-to-mean ratio of 29.08 / 14.11.
NORMAL_SIGMA = 68.86529
SEED = 20261128

TRAFFIC_HEADER = (
    "taskId", "sourceNode", "destNode", "dataSize(Byte)", "opType",
    "priority", "delay", "phaseId", "dependOnPhases",
)


def expert_placement():
    # Interleave logical expert IDs across active Pods while keeping NPU 0..351.
    return sorted(range(NPU_COUNT), key=lambda node: (node % NPUS_PER_POD, node // NPUS_PER_POD))


def expert_quotas(distribution, batch_size):
    routes_per_npu = batch_size * TOP_K
    if distribution == "uniform":
        return [routes_per_npu] * NPU_COUNT

    half_experts = NPU_COUNT // 2
    center = (NPU_COUNT - 1) / 2
    weights = [
        math.exp(-0.5 * ((expert - center) / NORMAL_SIGMA) ** 2)
        for expert in range(half_experts)
    ]
    half_routes = half_experts * routes_per_npu
    total_weight = sum(weights)
    targets = [half_routes * weight / total_weight for weight in weights]
    quotas = [math.floor(target) for target in targets]
    by_remainder = sorted(range(half_experts), key=lambda i: targets[i] - quotas[i], reverse=True)
    for expert in by_remainder[:half_routes - sum(quotas)]:
        quotas[expert] += 1
    return quotas + quotas[::-1]


def find_swap(routes, slot, token_start, local_experts, slots_per_npu, rng):
    expert = routes[slot]
    token_experts = set(routes[token_start:token_start + TOP_K])
    token_experts.add(local_experts[slot // slots_per_npu])

    # Random probes cover the usual case. A scan gives a bounded fallback.
    probes = (rng.randrange(len(routes)) for _ in range(64))
    for candidate in chain(probes, range(len(routes))):
        replacement = routes[candidate]
        if replacement in token_experts or expert == local_experts[candidate // slots_per_npu]:
            continue
        other_start = candidate - candidate % TOP_K
        if expert not in routes[other_start:other_start + TOP_K]:
            return candidate
    raise RuntimeError(f"Could not repair expert assignment for token {token_start // TOP_K}")


def token_routes(quotas, placement, batch_size):
    routes = [expert for expert, quota in enumerate(quotas) for _ in range(quota)]
    rng = random.Random(SEED + batch_size)
    rng.shuffle(routes)
    slots_per_npu = batch_size * TOP_K
    local_experts = [0] * NPU_COUNT
    for expert, node in enumerate(placement):
        local_experts[node] = expert

    # Swaps retain both token counts and expert quotas. Exclude local routes so
    # both distributions inject the same number of bytes into the network.
    for token_start in range(0, len(routes), TOP_K):
        local_expert = local_experts[token_start // slots_per_npu]
        seen = {local_expert}
        for slot in range(token_start, token_start + TOP_K):
            if routes[slot] in seen:
                candidate = find_swap(routes, slot, token_start, local_experts, slots_per_npu, rng)
                routes[slot], routes[candidate] = routes[candidate], routes[slot]
            seen.add(routes[slot])
    return routes


def write_traffic(path, placement, routes, batch_size):
    path.parent.mkdir(parents=True, exist_ok=True)
    slots_per_npu = batch_size * TOP_K
    task_id = 0
    cross_pod_tokens = 0
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(TRAFFIC_HEADER)
        for source in range(NPU_COUNT):
            offset = source * slots_per_npu
            destinations = Counter(placement[expert] for expert in routes[offset:offset + slots_per_npu])
            for dest, count in sorted(destinations.items()):
                writer.writerow((task_id, source, dest, count * BYTES_PER_ROUTED_TOKEN, "URMA_WRITE", 7, "10ns", 0, ""))
                task_id += 1
                if source // NPUS_PER_POD != dest // NPUS_PER_POD:
                    cross_pod_tokens += count
    return task_id, cross_pod_tokens


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent)
    output = parser.parse_args().output_dir
    output.mkdir(parents=True, exist_ok=True)

    placement = expert_placement()
    with (output / "expert_placement.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("expertId", "nodeId", "podId"))
        writer.writerows((expert, node, node // NPUS_PER_POD) for expert, node in enumerate(placement))

    with (output / "traffic_summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow((
            "distribution", "batchSizePerNpu", "taskCount", "inputTokens", "routedTokens",
            "totalBytes", "crossPodBytes", "crossPodPercent", "minBytesPerExpert",
            "meanBytesPerExpert", "maxBytesPerExpert", "trafficPath",
        ))
        for distribution in ("uniform", "normal"):
            for batch_size in BATCH_SIZES:
                quotas = expert_quotas(distribution, batch_size)
                routes = token_routes(quotas, placement, batch_size)
                relative_path = Path(distribution) / f"bs{batch_size}" / "traffic.csv"
                task_count, cross_pod_tokens = write_traffic(output / relative_path, placement, routes, batch_size)
                writer.writerow((
                    distribution, batch_size, task_count, NPU_COUNT * batch_size, len(routes),
                    len(routes) * BYTES_PER_ROUTED_TOKEN, cross_pod_tokens * BYTES_PER_ROUTED_TOKEN,
                    f"{100 * cross_pod_tokens / len(routes):.4f}", min(quotas) * BYTES_PER_ROUTED_TOKEN,
                    batch_size * TOP_K * BYTES_PER_ROUTED_TOKEN, max(quotas) * BYTES_PER_ROUTED_TOKEN,
                    relative_path.as_posix(),
                ))


if __name__ == "__main__":
    main()
