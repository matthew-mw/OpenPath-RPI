"""
Add OpenStreetMap walkways inside the campus areas to locations.json and paths.json.

Run from backend/:
    python -m locations.osm_import ../data/rpi_map.kml ../data/locations.json ../data/paths.json
"""

import argparse
import heapq
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ETG
from pathlib import Path

from .edge_calculator import measure_edge
from .geo import haversine_meters

OSM_MAP_URL = "https://api.openstreetmap.org/api/0.6/map.json?bbox={}"
ELEVATION_URL = "https://api.opentopodata.org/v1/ned10m?locations={}"
USER_AGENT = "OpenPath-RPI campus graph importer"
KML_NS = {"kml": "http://www.opengis.net/kml/2.2"}

WALKWAYS = {"footway", "path", "pedestrian", "steps", "track", "living_street"}
FOOT_ALLOWED = {"yes", "designated", "permissive"}
PAVED = {
    "asphalt",
    "concrete",
    "concrete:plates",
    "concrete:lanes",
    "paved",
    "paving_stones",
    "sett",
    "bricks",
    "brick",
    "metal",
    "wood",
    "rubber",
    "tartan",
}
# Bends smaller than this (meters) are straightened when dropping shape points.
SIMPLIFY_TOLERANCE_M = 1.0
ELEVATION_BATCH = 100


def read_areas(kml_path):
    """Return {area name: [(lat, lng), ...]} for every polygon in the KML."""
    root = ETG.parse(kml_path).getroot()
    areas = {}
    for placemark in root.iterfind(".//kml:Placemark", KML_NS):
        ring = placemark.find(".//kml:Polygon//kml:coordinates", KML_NS)
        if ring is None:
            continue
        name = " ".join(placemark.findtext("kml:name", "", KML_NS).split())
        points = []
        for triple in ring.text.split():
            lng, lat = (float(value) for value in triple.split(",")[:2])
            points.append((lat, lng))
        areas[name] = points
    return areas


def inside(point, polygon):
    """Ray-casting point-in-polygon test on (lat, lng) pairs."""
    lat, lng = point
    result = False
    for (lat1, lng1), (lat2, lng2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (lat1 > lat) != (lat2 > lat):
            crossing = lng1 + (lat - lat1) * (lng2 - lng1) / (lat2 - lat1)
            if lng < crossing:
                result = not result
    return result


def bounding_box(areas, padding=0.0005):
    lats = [lat for polygon in areas.values() for lat, _ in polygon]
    lngs = [lng for polygon in areas.values() for _, lng in polygon]
    return min(lngs) - padding, min(lats) - padding, max(lngs) + padding, max(lats) + padding


def _get_json(url, attempts=4):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(2**attempt)


def fetch_osm(areas):
    bbox = ",".join(f"{value:.7f}" for value in bounding_box(areas))
    return _get_json(OSM_MAP_URL.format(bbox))


def is_walkway(tags):
    """True for ways a pedestrian may use, excluding indoor corridors."""
    if tags.get("indoor") == "yes" or tags.get("highway") == "corridor":
        return False
    if tags.get("foot") == "no":
        return False
    if tags.get("access") in {"no", "private"} and tags.get("foot") not in FOOT_ALLOWED:
        return False
    if tags.get("highway") == "construction":
        return tags.get("construction") in WALKWAYS
    return tags.get("highway") in WALKWAYS or (
        "highway" in tags and tags.get("foot") == "designated"
    )


def edge_features(tags):
    return {
        "paved": tags.get("surface") in PAVED,
        "stairs": tags.get("highway") == "steps",
        "ramp": tags.get("ramp") == "yes" or tags.get("ramp:wheelchair") == "yes",
        "closed": tags.get("highway") == "construction",
        "gradient": 0.0,
    }


def _offset_m(origin, point):
    """Local east/north offset in meters, good enough for campus-sized shapes."""
    lat0, lng0 = origin
    lat, lng = point
    return (
        (lng - lng0) * 111320 * math.cos(math.radians(lat0)),
        (lat - lat0) * 110540,
    )


def _distance_to_segment(point, start, end):
    px, py = _offset_m(start, point)
    ex, ey = _offset_m(start, end)
    length_sq = ex * ex + ey * ey
    t = 0.0 if not length_sq else max(0.0, min(1.0, (px * ex + py * ey) / length_sq))
    return math.hypot(px - t * ex, py - t * ey)


def simplify(points, tolerance=SIMPLIFY_TOLERANCE_M, first=0, last=None):
    """Douglas-Peucker on (lat, lng) points; returns the kept indexes, both ends included."""
    last = len(points) - 1 if last is None else last
    if last - first < 2:
        return [first, last]
    distances = [
        _distance_to_segment(points[index], points[first], points[last])
        for index in range(first + 1, last)
    ]
    farthest = max(range(len(distances)), key=distances.__getitem__)
    # A loop that returns to its start always keeps its farthest point.
    if distances[farthest] <= tolerance and points[first] != points[last]:
        return [first, last]
    split = first + 1 + farthest
    return simplify(points, tolerance, first, split)[:-1] + simplify(points, tolerance, split, last)


def is_walkable_road(tags):
    """Streets a pedestrian may walk along when no separate sidewalk is mapped."""
    if tags.get("highway") in {"motorway", "motorway_link", "trunk", "trunk_link"}:
        return False
    if tags.get("foot") == "no" or tags.get("sidewalk") == "no" and tags.get("foot") is None:
        return False
    if tags.get("access") in {"no", "private"} and tags.get("foot") not in FOOT_ALLOWED:
        return False
    return "highway" in tags and tags.get("area") != "yes"


def _groups(runs):
    """Connected groups of OSM node ids formed by the runs, largest first."""
    neighbors = {}
    for _, run in runs:
        for a, b in zip(run, run[1:]):
            neighbors.setdefault(a, set()).add(b)
            neighbors.setdefault(b, set()).add(a)
    groups, seen = [], set()
    for start in neighbors:
        if start in seen:
            continue
        group, stack = set(), [start]
        while stack:
            current = stack.pop()
            if current not in group:
                group.add(current)
                stack.extend(neighbors[current] - group)
        seen |= group
        groups.append(group)
    return sorted(groups, key=len, reverse=True)


def _shortest_link(start_nodes, goal_nodes, graph, coords, limit_m):
    """Dijkstra from a group to the main network; returns (nodes, tags per step) or None.

    Walkways cost their length; streets cost three times their length, so a
    sidewalk is always preferred when one exists.
    """
    best = {node: 0.0 for node in start_nodes}
    previous = {}
    queue = [(0.0, node) for node in start_nodes]
    heapq.heapify(queue)
    while queue:
        cost, node = heapq.heappop(queue)
        if cost > best.get(node, math.inf) or cost > limit_m * 3:
            continue
        if node in goal_nodes:
            nodes, step_tags = [node], []
            while nodes[-1] in previous:
                parent, tags = previous[nodes[-1]]
                nodes.append(parent)
                step_tags.append(tags)
            return nodes[::-1], step_tags[::-1]
        for neighbor, tags, is_road in graph.get(node, ()):
            step = haversine_meters(*coords[node], *coords[neighbor]) * (3 if is_road else 1)
            if cost + step < best.get(neighbor, math.inf):
                best[neighbor] = cost + step
                previous[neighbor] = (node, tags)
                heapq.heappush(queue, (cost + step, neighbor))
    return None


def _connect(runs, osm, coords, limit_m=400):
    """Join cut-off groups to the largest one along the shortest real OSM way."""
    graph = {}
    for way in osm["elements"]:
        tags = way.get("tags", {})
        if way["type"] != "way":
            continue
        walkway = is_walkway(tags)
        if not walkway and not is_walkable_road(tags):
            continue
        nodes = [node_id for node_id in way["nodes"] if node_id in coords]
        for a, b in zip(nodes, nodes[1:]):
            graph.setdefault(a, []).append((b, tags, not walkway))
            graph.setdefault(b, []).append((a, tags, not walkway))

    groups = _groups(runs)
    if not groups:
        return runs
    main = set(groups[0])
    for group in groups[1:]:
        if group & main:
            continue
        link = _shortest_link(group, main, graph, coords, limit_m)
        if link is None:
            continue
        nodes, step_tags = link
        if len(nodes) > 1:
            # One run per stretch of the same OSM way, so its tags set the edge features.
            current = [nodes[0]]
            for index, tags in enumerate(step_tags):
                if index and tags is not step_tags[index - 1]:
                    runs.append((step_tags[index - 1], current))
                    current = [nodes[index]]
                current.append(nodes[index + 1])
            runs.append((step_tags[-1], current))
        main |= group | set(nodes)
    # Stubs that no OSM way connects (such as a few meters of footway against a
    # building wall) would only be unreachable points, so they are left out.
    return [(tags, run) for tags, run in runs if run[0] in main]


def build_network(osm, areas):
    """Turn OSM ways into ([osm node ids], [edge dicts with OSM endpoints]).

    A way segment is kept when either end lies inside an area, so walkways that
    cross the boundary between two neighbouring areas stay connected. Pieces cut
    off from the rest are then joined along the shortest OSM way, which may be a
    street without a mapped sidewalk or a walkway just outside the areas.
    """
    coords = {
        element["id"]: (element["lat"], element["lon"])
        for element in osm["elements"]
        if element["type"] == "node"
    }
    polygons = list(areas.values())
    in_area = {
        node_id: any(inside(point, polygon) for polygon in polygons)
        for node_id, point in coords.items()
    }

    runs = []  # (tags, [node ids]) for each stretch of a way inside the areas
    for way in osm["elements"]:
        if way["type"] != "way" or not is_walkway(way.get("tags", {})):
            continue
        nodes = [node_id for node_id in way["nodes"] if node_id in coords]
        current = []
        for a, b in zip(nodes, nodes[1:]):
            if in_area[a] or in_area[b]:
                if not current:
                    current = [a]
                current.append(b)
            elif current:
                runs.append((way["tags"], current))
                current = []
        if current:
            runs.append((way["tags"], current))
    runs = _connect(runs, osm, coords)

    # Points that must stay: ends of each run and every point shared by two runs.
    uses = {}
    for _, run in runs:
        for node_id in run:
            uses[node_id] = uses.get(node_id, 0) + 1
    anchors = {node_id for node_id, count in uses.items() if count > 1}
    for _, run in runs:
        anchors.update((run[0], run[-1]))

    edges, seen = [], set()
    for tags, run in runs:
        piece = [run[0]]
        for node_id in run[1:]:
            piece.append(node_id)
            if node_id not in anchors:
                continue
            kept = simplify([coords[point] for point in piece])
            for start, end in zip(kept, kept[1:]):
                a, b = piece[start], piece[end]
                key = frozenset((a, b))
                if a == b or key in seen:
                    continue
                seen.add(key)
                length = sum(
                    haversine_meters(*coords[x], *coords[y])
                    for x, y in zip(piece[start:end], piece[start + 1 : end + 1])
                )
                edges.append(
                    {"from": a, "to": b, "distance": length, "features": edge_features(tags)}
                )
            piece = [node_id]

    used = []
    for edge in edges:
        for end in (edge["from"], edge["to"]):
            if end not in used:
                used.append(end)
    return [(node_id, coords[node_id]) for node_id in used], edges


def fetch_elevations(points):
    """Elevation in meters for each (lat, lng), 100 points per request, 1 per second."""
    elevations = []
    for start in range(0, len(points), ELEVATION_BATCH):
        batch = points[start : start + ELEVATION_BATCH]
        query = urllib.parse.quote("|".join(f"{lat:.7f},{lng:.7f}" for lat, lng in batch), "|,")
        results = _get_json(ELEVATION_URL.format(query))["results"]
        elevations.extend(result["elevation"] for result in results)
        time.sleep(1.1)
    return elevations


def _next_number(ids, prefix):
    numbers = [
        int(match.group(1)) for item in ids if (match := re.fullmatch(prefix + r"(\d+)\??", item))
    ]
    return max(numbers, default=0) + 1


def new_entries(locations, paths, network_nodes, network_edges, elevations):
    """Number the new points and edges after the existing ones.

    Returns (new points, new edges) as dicts in the data files' format; the
    existing data is only read, never changed.
    """
    node_number = _next_number(locations, "N")
    edge_number = _next_number(paths, "E")
    new_ids, new_locations, new_paths = {}, {}, {}
    for (osm_id, (lat, lng)), elevation in zip(network_nodes, elevations):
        node_id = f"N{node_number:03d}"
        node_number += 1
        new_ids[osm_id] = node_id
        new_locations[node_id] = {
            "id": node_id,
            "coordinates": [round(lat, 7), round(lng, 7)],
            "elevation": round(elevation, 2),
        }
    for edge in network_edges:
        edge_id = f"E{edge_number:04d}"
        edge_number += 1
        start, end = new_ids[edge["from"]], new_ids[edge["to"]]
        _, gradient = measure_edge(new_locations, start, end)
        new_paths[edge_id] = {
            "from": start,
            "to": end,
            "distance": round(edge["distance"], 3),
            "features": {**edge["features"], "gradient": round(gradient, 3)},
        }
    return new_locations, new_paths


def _format_point(point):
    lat, lng = point["coordinates"]
    point_id = point["id"]
    return (
        f'    "{point_id}": {{\n'
        f'        "id": "{point_id}",\n'
        f'        "coordinates": [{lat:.7f}, {lng:.7f}],\n'
        f'        "elevation": {point["elevation"]}\n'
        "    }"
    )


def _format_edge(edge_id, edge):
    body = json.dumps(edge, indent=4, ensure_ascii=False).replace("\n", "\n    ")
    return f'    "{edge_id}": {body}'


def append_entries(path, entries):
    """Add entries before the closing brace so existing lines stay byte-for-byte the same."""
    if not entries:
        return
    text = path.read_text(encoding="utf-8").rstrip()
    if not text.endswith("}"):
        raise ValueError(f"{path} does not end with a JSON object")
    body = text[:-1].rstrip()
    separator = "\n" if body.endswith("{") else ",\n"
    path.write_text(body + separator + ",\n".join(entries) + "\n}\n", encoding="utf-8")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kml", type=Path)
    parser.add_argument("locations", type=Path)
    parser.add_argument("paths", type=Path)
    parser.add_argument("--osm-file", type=Path, help="saved OpenStreetMap map.json download")
    args = parser.parse_args(argv[1:])

    areas = read_areas(args.kml)
    if not areas:
        print(f"No polygons found in {args.kml}")
        return 1
    if args.osm_file:
        osm = json.loads(args.osm_file.read_text(encoding="utf-8"))
    else:
        osm = fetch_osm(areas)
    network_nodes, network_edges = build_network(osm, areas)
    elevations = fetch_elevations([point for _, point in network_nodes])

    locations = json.loads(args.locations.read_text(encoding="utf-8"))
    paths = json.loads(args.paths.read_text(encoding="utf-8"))
    new_locations, new_paths = new_entries(
        locations, paths, network_nodes, network_edges, elevations
    )
    clashes = (new_locations.keys() & locations.keys()) | (new_paths.keys() & paths.keys())
    if clashes:
        print(f"New ids already in use: {', '.join(sorted(clashes))}")
        return 1
    append_entries(args.locations, [_format_point(point) for point in new_locations.values()])
    append_entries(args.paths, [_format_edge(key, edge) for key, edge in new_paths.items()])

    print(f"Areas: {', '.join(areas)}")
    print(f"Added {len(network_nodes)} path points and {len(network_edges)} edges.")
    for flag in ("stairs", "ramp", "paved", "closed"):
        count = sum(edge["features"][flag] for edge in network_edges)
        print(f"  {flag}: {count} edge(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
