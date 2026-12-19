"""Exercise the geometry, not the outcome of a particular solver run."""
import json
from pathlib import Path
import unittest

import numpy as np

from harness.queries import query, resolve_query
from soft_body.aperture import lace_threading


SQUARE = [[-1., -1., 0.], [1., -1., 0.], [1., 1., 0.], [-1., 1., 0.]]
SPAN = [[0, 3]]


def section(path, loop=SQUARE):
    return lace_threading(loop, path, SPAN)["cuts"][0]


class PassageTests(unittest.TestCase):
    def setUp(self):
        f = Path(__file__).resolve().parents[1] / "examples" / "lace_threading.json"
        self.example = json.loads(f.read_text())

    def test_cli_example(self):
        self.assertEqual(resolve_query("lace_threading")["interface"], "cli_query")
        r = query("lace_threading", self.example)
        self.assertTrue(r["agreement"])
        self.assertEqual([s["signed_passages"] for s in r["cuts"]], [2, 2])
        first, last = r["cuts"][0]["hits"]
        self.assertAlmostEqual(last["distance_to_tip_m"], .015)
        self.assertAlmostEqual(first["material_index"], .5)
        self.assertEqual(r["provenance"], self.example["provenance"])
        json.dumps(r, allow_nan=False)

    def test_direction_and_internal_fan_center(self):
        path = [[0., 0., -2.], [0., 0., 1.]]
        for ring, line, count in ((SQUARE, path, 1), (SQUARE, path[::-1], -1),
                                  (SQUARE[::-1], path, -1), (SQUARE[::-1], path[::-1], 1)):
            r = section(line, ring)
            self.assertEqual(r["signed_passages"], count)
            self.assertEqual(len(r["hits"]), 1)

    def test_shared_vertex_is_counted_once(self):
        r = section([[.2, -.15, -1.], [.2, -.15, 0.], [.2, -.15, 1.]])
        self.assertEqual(r["hits"], [dict(sign=1, material_index=1., distance_to_tip_m=1.)])

    def test_closed_input(self):
        r = lace_threading(SQUARE + SQUARE[:1], [[0., 0., -1.], [0., 0., 1.]], [[0, 4]])
        self.assertEqual(r["cuts"][0]["closing_chord_m"], 0.)
        self.assertEqual(r["cuts"][0]["signed_passages"], 1)
        self.assertIsNone(r["agreement"])

    def test_path_can_return(self):
        r = section([[0., 0., -1.], [0., 0., 1.], [.2, .1, 1.], [.2, .1, -1.]])
        self.assertEqual(r["signed_passages"], 0)
        self.assertEqual([e["sign"] for e in r["hits"]], [1, -1])

    def test_rigid_change_of_frame(self):
        a = self.example["arguments"]
        before = lace_threading(**a)
        r = np.array([[.8, 0, .6], [.6, 0, -.8], [0, 1., 0]])
        for key in ("loop_m", "through_m"):
            a[key] = np.asarray(a[key]) @ r.T + [.08, -.035, .204]
        after = lace_threading(**a)
        for x, y in zip(before["cuts"], after["cuts"]):
            self.assertEqual(x["signed_passages"], y["signed_passages"])
            np.testing.assert_allclose([v["material_index"] for v in x["hits"]],
                                       [v["material_index"] for v in y["hits"]])

    def test_ambiguous_passage_is_not_zero(self):
        r = lace_threading(SQUARE, [[0., 0., 0.], [0., 0., 1.]], [[0, 3], [1, 3]])
        self.assertEqual(r["status"], "unresolved")
        self.assertIsNone(r["agreement"])
        for p in ([[0., 0., 0.], [0., 0., 1.]],
                  [[-.1, 0., 0.], [.1, 0., 0.]],
                  [[-.5, .1, 1.], [-.5, .1, 0.], [-.5, .1, 1.]],
                  [[-1., 0., -1.], [-1., 0., 1.]],
                  [[1., .6, 0.], [1., .6, 1.]]):
            cut = section(p)
            self.assertIsNone(cut["signed_passages"])
            self.assertFalse(cut["hits"])
            self.assertTrue(cut["unresolved"])

    def test_closure_dependence(self):
        # A sample just outside the small triangle still crosses the square.
        r = lace_threading(SQUARE, [[-.7, .4, -1.], [-.7, .4, 1.]], [[0, 2], [0, 3]])
        self.assertFalse(r["agreement"])
        self.assertEqual([s["signed_passages"] for s in r["cuts"]], [0, 1])

    def test_full_strand_prevents_false_negative(self):
        for i in (1, 30, 150):
            z = np.arange(154) - i - .5
            path = np.stack([np.zeros_like(z), np.zeros_like(z), z], axis=1)
            m = section(path)
            self.assertAlmostEqual(m["hits"][0]["material_index"], i + .5)
            self.assertEqual(m["signed_passages"], 1)
        self.assertEqual(section(path[151:])["signed_passages"], 0)

    def test_no_overlap_or_zero_area(self):
        p = [[0., 0., -1.], [0., 0., 1.]]
        self.assertEqual(section(np.asarray(p) + [3., 0., 0.])["hits"], [])
        degenerate = [[x, 0., 0.] for x in range(4)]
        self.assertIsNone(section(p, degenerate)["signed_passages"])

    def test_reject_invalid_inputs(self):
        path = [[0., 0., -1.], [0., 0., 1.]]
        for spans in ([], [0, 3], [[-1, 2]], [[0, 4]], [[1, 2]], [[2, 1]],
                      [[0, 3.5]], [[0., 3.]], [[0, 3], [0, 3]]):
            with self.assertRaises(ValueError):
                lace_threading(SQUARE, path, spans)
        for tol in (-1., float("nan"), [0.]):
            with self.assertRaises(ValueError):
                lace_threading(SQUARE, path, SPAN, tolerance_m=tol)
        with self.assertRaises(ValueError):
            section(path + path[-1:])
        with self.assertRaises(ValueError):
            section([[0., 0., np.nan], path[-1]])
