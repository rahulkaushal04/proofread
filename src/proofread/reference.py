"""The detector in plain Python: the reference the Cypher version is tested against.

Rule, for a P/LP submission on gene G with reported conditions mapped to Mondo classes:
for each condition, walk up the is_a hierarchy and take the nearest ClinGen curation of G (fewest steps; the
condition itself is step 0). Supported at the nearest step wins; else contradicted; else limited; a tie goes to
the lower curation id. A condition that is broader than a supported curation of G (the curated disease sits below
it) counts as supported.
The submission is flagged when no condition resolves to supported and at least one resolves to a weak curation.
"""
from __future__ import annotations

from collections import defaultdict

ORDER = {"supported": 0, "contradicted": 1, "limited": 2}


class Hierarchy:
    def __init__(self, edges):
        self.up = defaultdict(set)
        for child, parent in edges:
            self.up[child].add(parent)
        self._dist = {}

    def distances(self, m):
        """Every ancestor of m (and m) with its fewest is_a steps."""
        if m not in self._dist:
            dist, frontier, step = {m: 0}, [m], 0
            while frontier:
                step += 1
                nxt = []
                for x in frontier:
                    for p in self.up.get(x, ()):
                        if p not in dist:
                            dist[p] = step
                            nxt.append(p)
                frontier = nxt
            self._dist[m] = dist
        return self._dist[m]


def resolve(h: Hierarchy, curations: list[dict], m: str):
    """The deciding curation for one condition: (kind, curation, steps) or None."""
    if any(c["kind"] == "supported" and m in h.distances(c["disease"]) and c["disease"] != m for c in curations):
        return ("supported", None, 0)
    dist = h.distances(m)
    near = [(dist[c["disease"]], ORDER[c["kind"]], c) for c in curations if c["disease"] in dist and c["kind"] in ORDER]
    if not near:
        return None
    steps, _, best = min(near, key=lambda x: (x[0], x[1], x[2]["id"]))  # a tie goes to the lower curation id
    return (best["kind"], best, steps)


def check(h: Hierarchy, curations: list[dict], conditions: set[str]):
    """Finding for one submission: None, or (kind, curation, condition, steps)."""
    found = []
    for m in sorted(conditions):
        r = resolve(h, curations, m)
        if r and r[0] == "supported":
            return None
        if r:
            found.append((ORDER[r[0]], r[2], m, r))
    if not found:
        return None
    _, steps, m, (k, c, _) = min(found)
    return (k, c, m, steps)
