"""Tests for linking building entrances to the walkway network."""

import json
import tempfile
from pathlib import Path
from unittest import TestCase

from .graph import load_graph
from .link_entrances import plan_links


def entrance(entrance_id, lat, lng, stairs=False):
    """Create a sample building entrance with default accessibility features."""
    return {
        "id": entrance_id,
        "coordinates": [lat, lng],
        "elevation": 10.0,
        "features": {
            "accessible": True,
            "stairs": stairs,
            "ramp": False,
            "buttons": [False, False],
        },
    }


def walkway(edge_from, edge_to):
    """Create a sample walkway edge connecting two points."""
    return {
        "from": edge_from,
        "to": edge_to,
        "distance": None,
        "features": {
            "paved": True,
            "stairs": False,
            "ramp": False,
            "closed": False,
            "gradient": 0.0,
        },
    }


# Sample buildings and walkway nodes used to test entrance linking.
LOCATIONS = {
    # Building with two unlinked entrances near the walkway network.
    "L01": {
        "id": "L01",
        "name": "Near",
        "entrances": [entrance("L01A", 42.00001, -73.0), entrance("L01B", 42.0, -73.00031, True)],
    },

    # Building with an entrance too far from the walkway network.
    "L02": {"id": "L02", "name": "Far", "entrances": [entrance("L02A", 42.01, -73.0)]},

    # Building with an entrance that is already linked.
    "L03": {"id": "L03", "name": "Linked", "entrances": [entrance("L03A", 42.0, -73.0003)]},

    # Nodes connected to the existing walkway network.
    "N001": {"id": "N001", "coordinates": [42.0, -73.0], "elevation": 11.0},
    "N002": {"id": "N002", "coordinates": [42.0, -73.0001], "elevation": 11.0},
    "N003": {"id": "N003", "coordinates": [42.0, -73.0002], "elevation": 11.0},

    # Disconnected node near L01A that should not be selected.
    "N009": {"id": "N009", "coordinates": [42.00001, -73.00001], "elevation": 11.0},
}

# Existing walkway edges, including a connection to entrance L03A.
PATHS = {
    "E0001": walkway("N001", "N002"),
    "E0002": walkway("N002", "N003"),
    "E0003": walkway("N003", "L03A"),
}


class LinkEntrancesTests(TestCase):
    """Verify entrance linking, edge features, and distance restrictions."""

    def plan(self, max_meters=15.0):
        """Build a temporary graph and generate proposed entrance links."""

        # Use temporary files to avoid modifying actual map data.
        with tempfile.TemporaryDirectory() as folder:
            locations_path, paths_path = Path(folder) / "l.json", Path(folder) / "p.json"

            # Write the sample locations and paths to JSON files.
            locations_path.write_text(json.dumps(LOCATIONS), encoding="utf-8")
            paths_path.write_text(json.dumps(PATHS), encoding="utf-8")

            # Load the sample data into the walkway graph.
            graph = load_graph(locations_path, paths_path)

        # Return proposed links and entrances beyond the maximum distance.
        return plan_links(LOCATIONS, PATHS, graph, max_meters)

    def test_links_unlinked_doors_to_nearest_network_point(self):
        """Check that unlinked entrances connect to the nearest valid network node."""
        links, too_far = self.plan()

        # Organize proposed edges by their originating entrance ID.
        by_door = {edge["from"]: edge for edge in links.values()}

        # N009 is closer to L01A but is not on the walkway network.
        self.assertEqual(by_door["L01A"]["to"], "N001")
        self.assertEqual(by_door["L01B"]["to"], "N003")

        # Already linked entrances should not receive duplicate connections.
        self.assertNotIn("L03A", by_door)

        # Entrances outside the maximum distance should be reported separately.
        self.assertEqual([door for door, _ in too_far], ["L02A"])

        # New edge IDs should continue from the existing edge IDs.
        self.assertEqual(list(links), ["E0004", "E0005"])

    def test_new_edges_use_default_features(self):
        """Check that generated edges have the expected default features."""
        links, _ = self.plan()

        # Verify the features of each newly generated edge.
        for edge in links.values():
            features = edge["features"]

            # New edges should have these features disabled by default.
            self.assertFalse(any(features[key] for key in ("paved", "stairs", "ramp", "closed")))

            # Gradient should be positive because the door is 1 m below the walkway.
            self.assertGreater(features["gradient"], 0)

            # Each generated edge should have a positive calculated distance.
            self.assertGreater(edge["distance"], 0)

    def test_max_distance_is_respected(self):
        """Check that entrances beyond the maximum linking distance are rejected."""

        # Set a distance limit too small for any unlinked entrance.
        links, too_far = self.plan(max_meters=0.5)

        # No new edges should be generated.
        self.assertEqual(links, {})

        # All three unlinked entrances should be reported as too far away.
        self.assertEqual(len(too_far), 3)