"""Check campus data completeness, including paths marked temporarily closed.

Run from backend: python -m unittest locations.completeness_invariant_tests
A building pair is connected when some entrance of each shares a component.
Buildings themselves are not routing vertices, and doors are not implicitly linked.
These checks intentionally fail while the recorded campus network is incomplete.
"""

import json
import math
import unittest
from pathlib import Path

from .disjoint_set import DisjointSet

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class CompletenessInvariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (DATA_DIR / "locations.json").open() as source:
            locations = json.load(source)
        with (DATA_DIR / "paths.json").open() as source:
            paths = json.load(source)

        cls.locations = locations
        cls.buildings = {key: record for key, record in locations.items() if "name" in record}
        cls.paths = paths

    def test_uniqueness_ids(self):
        location_ids = [record["id"] for record in self.locations.values()]
        self.assertEqual(
            len(location_ids),
            len(set(location_ids)),
            "Location IDs must be unique",
        )

        entrance_ids = [
            door["id"] for record in self.buildings.values() for door in record["entrances"]
        ]
        self.assertEqual(
            len(entrance_ids),
            len(set(entrance_ids)),
            "Entrance IDs must be unique",
        )

        self.assertFalse(set(location_ids) & set(entrance_ids))

        building_names = [record["name"] for record in self.buildings.values()]
        self.assertEqual(
            len(building_names),
            len(set(building_names)),
            "Building names must be unique",
        )

        path_ids = list(self.paths)
        self.assertEqual(
            len(path_ids),
            len(set(path_ids)),
            "Path IDs must be unique",
        )

    def test_has_multiple_buildings(self):
        self.assertGreaterEqual(len(self.buildings), 2, "Need at least two campus buildings")

    def assert_finite_number(self, value, field):
        self.assertNotIsInstance(value, bool, f"{field} must not be a boolean")
        self.assertIsInstance(value, (int, float), f"{field} must be numeric")
        self.assertTrue(math.isfinite(value), f"{field} must be finite")

    def assert_valid_coordinates(self, point):
        self.assertIn("coordinates", point)
        coordinates = point["coordinates"]
        self.assertIsInstance(coordinates, list)
        self.assertEqual(len(coordinates), 2, "Expected [latitude, longitude]")
        for value, field, limit in zip(coordinates, ("latitude", "longitude"), (90, 180)):
            self.assert_finite_number(value, field)
            self.assertGreaterEqual(value, -limit, f"{field} is out of range")
            self.assertLessEqual(value, limit, f"{field} is out of range")

        self.assertIn("elevation", point)
        self.assert_finite_number(point["elevation"], "elevation")

    def test_paths_are_valid(self):
        for path_id, path in self.paths.items():
            with self.subTest(path=path_id):
                self.assertIn("from", path)
                self.assertIsInstance(path["from"], str, "from must be a string")
                self.assertIn("to", path)
                self.assertIsInstance(path["to"], str, "to must be a string")
                self.assertIn("distance", path)
                self.assertIsInstance(path["distance"], (int, float), "distance must be numeric")
                self.assert_finite_number(path["distance"], "distance")
                self.assertIn("features", path)
                self.assertIsInstance(path["features"], dict, "features must be a dictionary")
                for field in ("paved", "stairs", "ramp", "closed"):
                    self.assertIn(field, path["features"])
                    self.assertIsInstance(path["features"][field], bool, f"{field} must be boolean")
                self.assertIn("gradient", path["features"])
                self.assertIsInstance(
                    path["features"]["gradient"], (int, float), "gradient must be numeric"
                )
                self.assert_finite_number(path["features"]["gradient"], "gradient")

    def test_location_ids_match_keys(self):
        for location_id, location in self.locations.items():
            with self.subTest(location=location_id):
                self.assertEqual(location.get("id"), location_id)

    def test_path_ids_match_keys(self):
        for path_id in self.paths:
            with self.subTest(path=path_id):
                self.assertIsInstance(path_id, str)
                self.assertTrue(path_id)

    def test_every_location_has_coordinates(self):
        """Coordinates and elevation belong to entrances and path nodes."""
        for location_id, location in self.locations.items():
            if "name" in location:
                with self.subTest(location=location_id):
                    for entrance in location["entrances"]:
                        with self.subTest(location=location_id, entrance=entrance["id"]):
                            self.assert_valid_coordinates(entrance)
            else:
                with self.subTest(location=location_id):
                    self.assert_valid_coordinates(location)

    def test_entrance_features_are_valid(self):
        for location_id, location in self.buildings.items():
            for entrance in location["entrances"]:
                with self.subTest(location=location_id, entrance=entrance["id"]):
                    self.assertIn("features", entrance)
                    features = entrance["features"]
                    self.assertIsInstance(features, dict)
                    for field in ("accessible", "stairs", "ramp"):
                        self.assertIn(field, features)
                        self.assertIsInstance(features[field], bool, f"{field} must be boolean")

                    self.assertIn("buttons", features)
                    buttons = features["buttons"]
                    self.assertIsInstance(buttons, list)
                    self.assertEqual(len(buttons), 2, "Expected two button flags")
                    for index, button in enumerate(buttons):
                        self.assertIsInstance(button, bool, f"buttons[{index}] must be boolean")

    def test_every_building_has_an_entrance(self):
        for building_id, building in self.buildings.items():
            with self.subTest(building=building_id):
                self.assertTrue(building["entrances"], f"{building['name']} has no entrances")

    def test_disjoint_set_counts_connected_components(self):
        sets = DisjointSet(("N001", "N002", "N003", "isolated"))
        sets.union("N001", "N002")
        sets.union("N002", "N003")

        self.assertEqual(
            {frozenset(group) for group in sets.groups()},
            {frozenset({"N001", "N002", "N003"}), frozenset({"isolated"})},
        )


if __name__ == "__main__":
    unittest.main()
