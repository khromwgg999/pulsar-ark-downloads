"""Deterministic shortest-path routing over explicit, server-known jump lanes."""
from heapq import heappush, heappop
from dataclasses import dataclass


@dataclass(frozen=True)
class Lane:
    start: str
    end: str
    cost: int
    enabled: bool = True


def shortest_route(lanes, start, end, *, allowed=None):
    graph = {}
    for lane in lanes:
        if not isinstance(lane, Lane) or type(lane.cost) is not int or not 0 < lane.cost <= 10**12:
            raise ValueError('invalid lane')
        if lane.enabled and (allowed is None or lane.start in allowed and lane.end in allowed):
            graph.setdefault(lane.start, []).append((lane.end,lane.cost))
    if allowed is not None and (start not in allowed or end not in allowed):
        return None
    if start == end:
        return (0, (start,))
    best = {start: 0}
    predecessor = {}
    q = [(0,start)]
    while q:
        cost, node = heappop(q)
        if best[node] != cost:
            continue
        if node == end:
            path = [end]
            while path[-1] != start:
                path.append(predecessor[path[-1]])
            return cost, tuple(reversed(path))
        for other, weight in sorted(graph.get(node, ())):
            new = cost + weight
            if new < best.get(other, float('inf')):
                best[other] = new
                predecessor[other] = node
                heappush(q,(new,other))
    return None
