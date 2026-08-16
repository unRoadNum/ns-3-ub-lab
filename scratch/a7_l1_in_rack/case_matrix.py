"""Shared constants for the two-Pod A7 AllReduce case matrix."""

from __future__ import annotations


POD_COUNT = 2
MODULES_PER_POD = 9
NPUS_PER_MODULE = 8
NPUS_PER_POD = MODULES_PER_POD * NPUS_PER_MODULE
PLANE_COUNT = 28
SWITCH_PORT_COUNT = 144
L1_UPLINK_PORTS = SWITCH_PORT_COUNT - NPUS_PER_POD


def recommended_l2_per_plane(pod_count: int) -> int:
    if not 1 <= pod_count <= SWITCH_PORT_COUNT:
        raise ValueError(f"pod_count must be in [1, {SWITCH_PORT_COUNT}]")
    if pod_count == 1:
        return 0
    candidates = (
        count
        for count in range(1, L1_UPLINK_PORTS + 1)
        if L1_UPLINK_PORTS % count == 0
    )
    return next(
        count
        for count in candidates
        if pod_count * (L1_UPLINK_PORTS // count) <= SWITCH_PORT_COUNT
    )


L2_PER_PLANE = recommended_l2_per_plane(POD_COUNT)
PARALLEL_LINKS_PER_L1_L2 = L1_UPLINK_PORTS // L2_PER_PLANE

HOST_COUNT = POD_COUNT * NPUS_PER_POD
RANK_COUNT = HOST_COUNT
L1_START = HOST_COUNT
L1_COUNT = POD_COUNT * PLANE_COUNT
L2_START = L1_START + L1_COUNT
L2_COUNT = PLANE_COUNT * L2_PER_PLANE
TOTAL_NODE_COUNT = L2_START + L2_COUNT

TOPOLOGY_ID = f"a7_l1_in_rack_p{POD_COUNT}"
RANK_MAPPING = "round-robin"
PHASE_DELAY_NS = 0

ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
)
PAYLOADS = (
    ("64KB", 64 * 1024),
    ("256KB", 256 * 1024),
    ("4MB", 4 * 1024 * 1024),
    ("16MB", 16 * 1024 * 1024),
)


def case_id(algorithm: str, payload: str) -> str:
    return f"{TOPOLOGY_ID}__{algorithm}__{payload}"


def expected_case_ids() -> tuple[str, ...]:
    return tuple(
        case_id(algorithm, payload)
        for algorithm in ALGORITHMS
        for payload, _payload_bytes in PAYLOADS
    )
