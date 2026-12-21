from contextlib import redirect_stdout
from io import StringIO
import unittest

from benchmark.maps import make_instance
from benchmark.validation import check_trace
from research.blocker_window import solver as original
from research.engineering import window


class EngineeringWindowTests(unittest.TestCase):
    def test_matches_original_windows_with_and_without_walls(self):
        for map_id in ("toyota-env1", "toyota-env2"):
            for fast, raw in ((window.solve, original.k4), (window.k12, original.k12)):
                with self.subTest(map_id=map_id, solver=fast.__name__), redirect_stdout(StringIO()):
                    instance = make_instance(map_id, 90, 100)
                    frames = fast(instance)
                    self.assertEqual(check_trace(instance, frames).status, "solved")
                    self.assertEqual(frames, raw(instance))
