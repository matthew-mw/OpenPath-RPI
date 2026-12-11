"""Connect each building entrance to the nearest point on the walkway network."""

import argparse
import json
import sys
from pathlib import Path

from .edge_calculator import measure_edge
from .geo import haversine_meters
from .graph import LOCATIONS_PATH, PATHS_PATH, load_graph, routing_nodes
from .osm_import import _format_edge, _next_number, append_entries
from .validate_graph import components

# Maximum distance allowed for an automatically generated entrance link.
DEFAULT_MAX_METERS = 15.0


def plan_links(locations, paths, graph, max_meters=DEFAULT_MAX_METERS):
    """Return ({edge id: edge}, [(entrance id, meters to nearest point)] too far away)."""
    # Get the routing nodes and identify the largest connected component.
    points = routing_nodes(graph)
    groups = components(graph)
    network = groups[0] if groups else set()

    # Only walkway points in the main network are eligible link targets.
    targets = [node_id for node_id in network if points[node_id].get("type") == "path"]
    if not targets:
        return {}, []

    # Start numbering after the existing edges to avoid duplicate IDs.
    edge_number = _next_number(paths, "E")
    links, too_far = {}, []

    # Check every entrance belonging to each location.
    for location in locations.values():
        for entrance in location.get("entrances", []):
            # Skip entrances already connected to the main walkway network.
            if entrance["id"] in network:
                continue
            lat, lng = entrance["coordinates"]

            # Find the closest walkway point using geographic distance in meters.
            nearest = min(
                targets,
                key=lambda node_id: haversine_meters(
                    lat, lng, points[node_id]["lat"], points[node_id]["lng"]
                ),
            )

            # Calculate the edge distance and gradient using the shared formulas.
            distance, gradient = measure_edge(locations, entrance["id"], nearest)

            # Record entrances outside the distance limit for manual linking.
            if distance > max_meters:
                too_far.append((entrance["id"], round(distance, 1)))
                continue

            # Build a new edge with the documented default feature values.
            # Door-specific stairs and ramps remain on the entrance itself.
            links[f"E{edge_number:04d}"] = {
                "from": entrance["id"],
                "to": nearest,
                "distance": round(distance, 3),
                "features": {
                    "paved": False,
                    "stairs": False,
                    "ramp": False,
                    "closed": False,
                    "gradient": round(gradient, 3),
                },
            }
            # Reserve a unique ID for the next generated edge.
            edge_number += 1

    # Return the planned edges and entrances requiring manual review.
    return links, too_far


def main(argv):
    # Parse optional input file paths and the maximum linking distance.
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("locations", type=Path, nargs="?", default=LOCATIONS_PATH)
    parser.add_argument("paths", type=Path, nargs="?", default=PATHS_PATH)
    parser.add_argument("--max", type=float, default=DEFAULT_MAX_METERS, help="meters")
    args = parser.parse_args(argv[1:])

    # Load the existing location and edge data, then build the routing graph.
    locations = json.loads(args.locations.read_text(encoding="utf-8"))
    paths = json.loads(args.paths.read_text(encoding="utf-8"))
    graph = load_graph(args.locations, args.paths)

    # Generate and append new edges without replacing the existing entries.
    links, too_far = plan_links(locations, paths, graph, args.max)
    append_entries(args.paths, [_format_edge(key, edge) for key, edge in links.items()])

    # Report each newly linked entrance and the total number of links added.
    for edge_id, edge in links.items():
        print(f"  {edge_id}: {edge['from']} -> {edge['to']}  {edge['distance']} m")
    print(f"Linked {len(links)} entrance(s).")

    # List entrances that were too far away to connect automatically.
    if too_far:
        print(f"\nNo walkway point within {args.max} m (link these by hand):")
        for entrance_id, distance in too_far:
            print(f"  - {entrance_id}: nearest is {distance} m away")
    return 0


# Run the command-line interface only when executed as a script or module.
if __name__ == "__main__":
    sys.exit(main(sys.argv))
