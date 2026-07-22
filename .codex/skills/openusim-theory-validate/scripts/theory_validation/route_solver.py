from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable

from .data_models import DirectedLink, NodeTable, RouteTable, RoutingPolicy, Transfer


MAX_CANDIDATE_PATHS = 4096
FLOW_FRACTION_EPSILON = 1e-9


def enumerate_candidate_paths(
    source: int,
    dest: int,
    routes: RouteTable,
    links_by_port: dict[tuple[int, int], DirectedLink],
    routing_policy: RoutingPolicy,
) -> tuple[list[list[DirectedLink]], list[str], bool]:
    if source == dest:
        return [[]], [], True

    paths: list[list[DirectedLink]] = []
    warnings: list[str] = []
    resolution_failed = False
    max_hops = max(16, len({node for node, _ in links_by_port}) * 4 + 8)

    def walk(
        current: int,
        path: list[DirectedLink],
        visited: set[int],
        incoming_port: int | None,
        destination_port: int,
    ) -> None:
        nonlocal resolution_failed
        if current == dest:
            paths.append(path)
            if len(paths) > MAX_CANDIDATE_PATHS:
                raise ValueError(
                    f"candidate path count exceeds {MAX_CANDIDATE_PATHS} for {source}->{dest}"
                )
            return
        if len(path) >= max_hops:
            warnings.append(f"max hop limit while resolving {source}->{dest}")
            resolution_failed = True
            return
        if current in visited:
            warnings.append(f"route loop while resolving {source}->{dest} at node {current}")
            resolution_failed = True
            return

        if not routes.has_route(current, dest, destination_port):
            warnings.append(
                f"no route row for {current}->{dest} destination port {destination_port} "
                f"while resolving {source}->{dest}"
            )
            resolution_failed = True
            return

        out_ports = routes.candidates(
            current,
            dest,
            destination_port,
            shortest_only=routing_policy.use_shortest_paths,
            excluded_port=incoming_port,
        )
        if not out_ports:
            warnings.append(
                f"no eligible output port for {current}->{dest} after routing-policy filtering"
            )
            resolution_failed = True
            return
        for out_port in out_ports:
            link = links_by_port.get((current, out_port))
            if link is None:
                warnings.append(f"route {current}->{dest} uses missing port {current}:{out_port}")
                resolution_failed = True
                continue
            walk(
                link.dst_node,
                path + [link],
                visited | {current},
                link.dst_port,
                destination_port,
            )

    destination_ports = routes.destination_ports(source, dest)
    if not destination_ports:
        warnings.append(f"no route row for {source}->{dest} while resolving {source}->{dest}")
        resolution_failed = True
    for destination_port in destination_ports:
        walk(source, [], set(), None, destination_port)
    unique: dict[tuple[str, ...], list[DirectedLink]] = {}
    for path in paths:
        unique.setdefault(tuple(link.key for link in path), path)
    if resolution_failed and unique:
        warnings.append(
            f"incomplete multipath coverage for {source}->{dest}; at least one "
            "routing branch did not reach the destination"
        )
    return list(unique.values()), warnings, not resolution_failed


def path_delay_components_ns(
    path: list[DirectedLink], nodes: NodeTable
) -> tuple[float, float, float]:
    link_delay = sum(link.delay_ns for link in path)
    switch_delay = sum(nodes.switch_delay_ns(link.dst_node) for link in path[:-1])
    return link_delay + switch_delay, link_delay, switch_delay


def load_scipy_optimization() -> tuple[Callable[..., Any], Callable[..., Any]]:
    try:
        from scipy.optimize import linprog
        from scipy.sparse import coo_matrix
    except ImportError as error:
        raise RuntimeError(
            "multipath theory calculation requires SciPy; install it with "
            "'python -m pip install -r "
            ".codex/skills/openusim-theory-validate/requirements-multipath.txt'. "
            "Unique/fixed-path cases do not require SciPy."
        ) from error
    return linprog, coo_matrix


def solve_multipath_congestion(
    phase_routes: list[tuple[Transfer, list[list[DirectedLink]]]],
    allowed_paths: list[list[int]],
    linprog: Callable[..., Any],
    coo_matrix: Callable[..., Any],
) -> tuple[float, dict[tuple[int, int], float]]:
    variables: list[tuple[int, int]] = []
    for transfer_index, path_indexes in enumerate(allowed_paths):
        variables.extend((transfer_index, path_index) for path_index in path_indexes)
    duration_index = len(variables)
    variable_index = {key: index for index, key in enumerate(variables)}

    eq_rows: list[int] = []
    eq_cols: list[int] = []
    eq_data: list[float] = []
    for transfer_index, path_indexes in enumerate(allowed_paths):
        for path_index in path_indexes:
            eq_rows.append(transfer_index)
            eq_cols.append(variable_index[(transfer_index, path_index)])
            eq_data.append(1.0)
    a_eq = coo_matrix(
        (eq_data, (eq_rows, eq_cols)),
        shape=(len(phase_routes), duration_index + 1),
    ).tocsr()

    links: dict[str, DirectedLink] = {}
    for transfer_index, path_indexes in enumerate(allowed_paths):
        for path_index in path_indexes:
            for link in phase_routes[transfer_index][1][path_index]:
                links[link.key] = link
    link_rows = {key: index for index, key in enumerate(sorted(links))}
    ub_rows: list[int] = []
    ub_cols: list[int] = []
    ub_data: list[float] = []
    for transfer_index, path_indexes in enumerate(allowed_paths):
        bits = float(phase_routes[transfer_index][0].bytes) * 8.0
        for path_index in path_indexes:
            column = variable_index[(transfer_index, path_index)]
            for link in phase_routes[transfer_index][1][path_index]:
                ub_rows.append(link_rows[link.key])
                ub_cols.append(column)
                ub_data.append(bits)
    for key, row in link_rows.items():
        ub_rows.append(row)
        ub_cols.append(duration_index)
        ub_data.append(-(links[key].bandwidth_bps / 1e9))
    a_ub = coo_matrix(
        (ub_data, (ub_rows, ub_cols)),
        shape=(len(link_rows), duration_index + 1),
    ).tocsr()

    result = linprog(
        [0.0] * duration_index + [1.0],
        A_ub=a_ub,
        b_ub=[0.0] * len(link_rows),
        A_eq=a_eq,
        b_eq=[1.0] * len(phase_routes),
        bounds=[(0.0, 1.0)] * duration_index + [(0.0, None)],
        method="highs",
    )
    if not result.success:
        raise RuntimeError(f"multipath linear program failed: {result.message}")
    fractions = {
        key: max(0.0, float(result.x[index]))
        for key, index in variable_index.items()
        if result.x[index] > FLOW_FRACTION_EPSILON
    }
    return float(result.x[duration_index]), fractions


def solve_phase_routes(
    phase_routes: list[tuple[Transfer, list[list[DirectedLink]]]],
    nodes: NodeTable,
    route_mode: str,
) -> dict[str, Any]:
    candidate_path_count = sum(len(paths) for _, paths in phase_routes)
    multipath_transfer_count = sum(1 for _, paths in phase_routes if len(paths) > 1)
    if multipath_transfer_count and route_mode == "fixed":
        first = next(transfer for transfer, paths in phase_routes if len(paths) > 1)
        raise ValueError(
            f"route-mode=fixed requires one path per transfer, but task {first.task_id} "
            "has multiple eligible paths"
        )

    path_delays = [
        [path_delay_components_ns(path, nodes)[0] for path in paths] for _, paths in phase_routes
    ]
    if not multipath_transfer_count:
        fractions = {(index, 0): 1.0 for index in range(len(phase_routes))}
        solver = "direct-fixed-path"
        scipy_used = False
    else:
        linprog, coo_matrix = load_scipy_optimization()
        best: tuple[float, dict[tuple[int, int], float]] | None = None
        thresholds = sorted({delay for delays in path_delays for delay in delays})
        for threshold in thresholds:
            allowed_paths = [
                [index for index, delay in enumerate(delays) if delay <= threshold]
                for delays in path_delays
            ]
            if any(not indexes for indexes in allowed_paths):
                continue
            congestion_ns, candidate_fractions = solve_multipath_congestion(
                phase_routes,
                allowed_paths,
                linprog,
                coo_matrix,
            )
            active_delay_ns = max(
                path_delays[transfer_index][path_index]
                for transfer_index, path_index in candidate_fractions
            )
            bound_ns = max(congestion_ns, active_delay_ns)
            if best is None or bound_ns < best[0] - 1e-9:
                best = (bound_ns, candidate_fractions)
        if best is None:
            raise RuntimeError("multipath linear program found no feasible route assignment")
        _, fractions = best
        solver = "scipy.optimize.linprog-highs"
        scipy_used = True

    link_load_bits: dict[str, float] = defaultdict(float)
    link_objects: dict[str, DirectedLink] = {}
    active_path_delay_ns = 0.0
    active_link_delay_ns = 0.0
    active_switch_delay_ns = 0.0
    for (transfer_index, path_index), fraction in fractions.items():
        transfer, paths = phase_routes[transfer_index]
        path = paths[path_index]
        total_delay, link_delay, switch_delay = path_delay_components_ns(path, nodes)
        active_path_delay_ns = max(active_path_delay_ns, total_delay)
        active_link_delay_ns = max(active_link_delay_ns, link_delay)
        active_switch_delay_ns = max(active_switch_delay_ns, switch_delay)
        bits = float(transfer.bytes) * 8.0 * fraction
        for link in path:
            link_load_bits[link.key] += bits
            link_objects[link.key] = link

    congestion_ns = max(
        (
            load_bits / link_objects[key].bandwidth_bps * 1e9
            for key, load_bits in link_load_bits.items()
        ),
        default=0.0,
    )
    return {
        "link_load_bits": link_load_bits,
        "link_objects": link_objects,
        "network_bound_ns": max(congestion_ns, active_path_delay_ns),
        "path_delay_bound_ns": active_path_delay_ns,
        "link_delay_bound_ns": active_link_delay_ns,
        "switch_processing_delay_bound_ns": active_switch_delay_ns,
        "solver": solver,
        "scipy_used": scipy_used,
        "candidate_path_count": candidate_path_count,
        "multipath_transfer_count": multipath_transfer_count,
    }


def isolated_transfer_bound_ns(
    transfer: Transfer,
    paths: list[list[DirectedLink]],
    nodes: NodeTable,
    route_mode: str,
) -> float:
    return float(solve_phase_routes([(transfer, paths)], nodes, route_mode)["network_bound_ns"])
