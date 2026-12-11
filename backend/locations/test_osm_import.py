"""Tests for turning OpenStreetMap walkways into path points and edges."""

import json
import tempfile
from pathlib import Path
from unittest import TestCase

from .osm_import import (
    _format_edge,
    _format_point,
    append_entries,
    build_network,
    edge_features,
    inside,
    new_entries,
    simplify,
)

SQUARE = [(0.0, 0.0), (0.0, 0.001), (0.001, 0.001), (0.001, 0.0)]


def osm(nodes, ways):
    elements = [
        {"type": "node", "id": i, "lat": lat, "lon": lng} for i, (lat, lng) in nodes.items()
    ]
    elements += [
        {"type": "way", "id": 100 + n, "nodes": ids, "tags": tags}
        for n, (ids, tags) in enumerate(ways)
    ]
    return {"elements": elements}


class GeometryTests(TestCase):
    def test_inside(self):
        self.assertTrue(inside((0.0005, 0.0005), SQUARE))
        self.assertFalse(inside((0.002, 0.0005), SQUARE))

    def test_simplify_drops_points_on_a_straight_line_only(self):
        straight = [(0.0, 0.0), (0.0, 0.0001), (0.0, 0.0002)]
        self.assertEqual(simplify(straight), [0, 2])
        bent = [(0.0, 0.0), (0.0001, 0.0001), (0.0, 0.0002)]
        self.assertEqual(simplify(bent), [0, 1, 2])


class FeatureTests(TestCase):
    def test_tags_set_features_and_unknowns_default_to_false(self):
        steps = edge_features({"highway": "steps", "surface": "concrete"})
        self.assertTrue(steps["stairs"] and steps["paved"])
        plain = edge_features({"highway": "footway"})
        self.assertFalse(any(plain[key] for key in ("paved", "stairs", "ramp", "closed")))


class NetworkTests(TestCase):
    def test_keeps_walkways_in_areas_and_joins_pieces_by_road(self):
        nodes = {
            1: (0.0002, 0.0002),
            2: (0.0002, 0.0004),
            3: (0.0002, 0.0006),
            4: (0.0008, 0.0006),
            5: (0.0008, 0.0008),
            6: (0.01, 0.01),
            7: (0.01, 0.011),
        }
        data = osm(
            nodes,
            [
                ([1, 2, 3], {"highway": "footway"}),
                ([4, 5], {"highway": "steps"}),
                ([3, 4], {"highway": "service"}),  # street joining the two pieces
                ([6, 7], {"highway": "footway"}),  # outside every area
                ([1, 5], {"highway": "footway", "access": "private"}),
            ],
        )
        points, edges = build_network(data, {"Area": SQUARE})
        ids = {point_id for point_id, _ in points}
        self.assertEqual(ids, {1, 3, 4, 5})  # 2 lies on a straight line
        self.assertIn({"from": 1, "to": 3}, [{"from": e["from"], "to": e["to"]} for e in edges])
        self.assertEqual(sum(edge["features"]["stairs"] for edge in edges), 1)
        self.assertEqual(len(edges), 3)


class OutputTests(TestCase):
    def test_new_ids_follow_existing_ones_and_append_keeps_old_text(self):
        locations = {"N007?": {"id": "N007?", "coordinates": [0.0, 0.0], "elevation": 0.0}}
        paths = {"E0002": {}}
        new_points, new_paths = new_entries(
            locations,
            paths,
            [(1, (0.0, 0.0)), (2, (0.0, 0.001))],
            [{"from": 1, "to": 2, "distance": 81.5, "features": edge_features({})}],
            [10.0, 11.0],
        )
        self.assertEqual(list(new_points), ["N008", "N009"])
        self.assertEqual(new_paths["E0003"]["from"], "N008")
        self.assertGreater(new_paths["E0003"]["features"]["gradient"], 0)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "locations.json"
            original = '{\n    "N007?": {"id": "N007?", "coordinates": [0, 0], "elevation": 0}\n}\n'
            path.write_text(original, encoding="utf-8")
            append_entries(path, [_format_point(point) for point in new_points.values()])
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith(original[:-3]))
            self.assertIn('"coordinates": [0.0000000, 0.0010000]', text)
            self.assertEqual(set(json.loads(text)), {"N007?", "N008", "N009"})

            edges_path = Path(folder) / "paths.json"
            edges_path.write_text("{}\n", encoding="utf-8")
            append_entries(edges_path, [_format_edge(k, v) for k, v in new_paths.items()])
            self.assertEqual(json.loads(edges_path.read_text(encoding="utf-8")), new_paths)
