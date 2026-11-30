"""Road graph, traffic signals, and routing for the live traffic-kit map.

SVG coordinate space: 820 x 460.

Topology (three corridors between source A and sink G):

    C(north)---CF---\
B----BD----D(center)---F----G
    E(south)---EF--/

Signals (stop line at start of edge): gate=AB, north=BC, center=BD.
The south corridor (BE) is unsignalled — an intentional route trade-off.
"""
import math

MAP_WIDTH = 820
MAP_HEIGHT = 460

NODES = {
    "A": (60, 230),
    "B": (230, 230),
    "C": (400, 100),
    "D": (400, 230),
    "E": (400, 360),
    "F": (600, 230),
    "G": (750, 230),
}

EDGES = {
    "AB": ("A", "B"),
    "BC": ("B", "C"),
    "BD": ("B", "D"),
    "BE": ("B", "E"),
    "CF": ("C", "F"),
    "DF": ("D", "F"),
    "EF": ("E", "F"),
    "FG": ("F", "G"),
}

ROUTES = {
    "north": ["AB", "BC", "CF", "FG"],
    "center": ["AB", "BD", "DF", "FG"],
    "south": ["AB", "BE", "EF", "FG"],
}

# signal_id -> edge whose entry is controlled by that signal
SIGNALS = {
    "gate": {"edge": "AB", "label": "Main gate"},
    "north": {"edge": "BC", "label": "North link"},
    "center": {"edge": "BD", "label": "Center link"},
}

DEFAULT_GREEN_SECS = 12
GREEN_MIN, GREEN_MAX = 5, 45
YELLOW_SECS = 3
BASE_SPEED_PX_S = 85.0
EDGE_CAPACITY = 6  # vehicles before congestion bites


def edge_length(edge_id: str) -> float:
    a, b = EDGES[edge_id]
    (x1, y1), (x2, y2) = NODES[a], NODES[b]
    return math.hypot(x2 - x1, y2 - y1)


def point_at(edge_id: str, t: float) -> tuple:
    """Point along edge for t in [0, 1]."""
    a, b = EDGES[edge_id]
    (x1, y1), (x2, y2) = NODES[a], NODES[b]
    t = max(0.0, min(1.0, t))
    return (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)


def edge_speed(edge_id: str, vehicle_count: int) -> float:
    """Free-flow speed derated by congestion (px/s)."""
    factor = 1.0 / (1.0 + 0.4 * max(0, vehicle_count - 1) / EDGE_CAPACITY)
    return BASE_SPEED_PX_S * max(0.3, factor)


def signal_cycle(green_secs: float) -> float:
    return green_secs + YELLOW_SECS + green_secs  # green | yellow | red(green-length)


def signal_state_at(green_secs: float, elapsed: float) -> tuple:
    """Return (state, seconds_left) for elapsed time within the cycle."""
    cyc = signal_cycle(green_secs)
    e = elapsed % cyc
    if e < green_secs:
        return "green", green_secs - e
    if e < green_secs + YELLOW_SECS:
        return "yellow", green_secs + YELLOW_SECS - e
    return "red", cyc - e


def is_stopping_state(state: str) -> bool:
    return state in ("red", "yellow")


def route_eta_secs(route: str, signals_state: dict, counts: dict) -> float:
    """Estimated travel seconds: free-flow + congestion + expected signal wait."""
    total = 0.0
    for edge in ROUTES[route]:
        total += edge_length(edge) / edge_speed(edge, counts.get(edge, 0))
        signal_id = signal_id_for_edge(edge)
        if signal_id:
            sig = signals_state[signal_id]
            cyc = signal_cycle(sig["green"])
            # expectation of wait when arriving at random phase, worst case
            red_fraction = sig["green"] / cyc
            total += red_fraction * (sig["green"] / 2.0)
    return total


def signal_id_for_edge(edge_id: str):
    for sid, cfg in SIGNALS.items():
        if cfg["edge"] == edge_id:
            return sid
    return None


def map_geometry() -> dict:
    """Compact map description for the frontend."""
    return {
        "width": MAP_WIDTH,
        "height": MAP_HEIGHT,
        "nodes": {k: list(v) for k, v in NODES.items()},
        "edges": [{"id": eid, "from": a, "to": b, "len": round(edge_length(eid), 1)}
                  for eid, (a, b) in EDGES.items()],
        "routes": ROUTES,
        "signals": {sid: {"edge": cfg["edge"], "label": cfg["label"]}
                    for sid, cfg in SIGNALS.items()},
    }
