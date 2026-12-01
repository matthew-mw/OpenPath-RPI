"""Build the recorded campus graph, including temporarily closed paths."""

import json
from pathlib import Path

import networkx as nx

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class Node:
    def __init__(self, name: str, latitude: float, longitude: float):
        self.name = name
        self.latitude = latitude
        self.longitude = longitude

    def dist(self, other: "Node") -> float:
        """Euclidean distance in coordinate degrees, not meters."""
        return (
            (self.latitude - other.latitude) ** 2 + (self.longitude - other.longitude) ** 2
        ) ** 0.5


def build_graph(locations, paths):
    """Build from validated data; buildings group doors, never connect them."""
    graph = nx.Graph()
    nodes = {}
    endpoints = {}
    for location in locations.values():
        if "name" in location:
            endpoints[location["id"]] = location["name"]
            points = location["entrances"]
        else:
            points = [location]
        for point in points:
            lat, lon = point["coordinates"]
            node = Node(point["id"], lat, lon)
            nodes[node.name] = node
            graph.add_node(node, weight=0, size=0, pos=(lat, lon))

    for path in paths.values():
        origin, destination = nodes[path["from"]], nodes[path["to"]]
        graph.add_edge(origin, destination, weight=origin.dist(destination))
    return graph, endpoints


def landmark_hits(graph, locations):
    """Count distinct other buildings reachable through any pair of doors."""
    routes = dict(nx.all_pairs_dijkstra_path(graph, weight="weight"))
    reachable = {origin.name: {node.name for node in targets} for origin, targets in routes.items()}
    doors = {
        record["id"]: {door["id"] for door in record["entrances"]}
        for record in locations.values()
        if "name" in record
    }
    hits = {}
    for origin, entrances in doors.items():
        reached = set().union(*(reachable[door] for door in entrances))
        hits[origin] = sum(
            bool(reached & destination_doors)
            for destination, destination_doors in doors.items()
            if destination != origin
        )
    return hits


def main():
    with (DATA_DIR / "locations.json").open() as source:
        locations = json.load(source)
    with (DATA_DIR / "paths.json").open() as source:
        paths = json.load(source)
    graph, endpoints = build_graph(locations, paths)
    for landmark, hits in landmark_hits(graph, locations).items():
        print(f"{endpoints[landmark]}: {hits} hits")


if __name__ == "__main__":
    main()
