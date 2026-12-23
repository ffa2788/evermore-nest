"""Demand-planner tests: pmax is a per-spread limit, markers may repeat across spreads."""
import math
import os
import sys
import unittest

from shapely.geometry import box

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

from markeropt import cutplan, realpieces  # noqa: E402


def _rect_pieceset(sizes, w=400.0, h=600.0):
    """Minimal pieceset: one rectangle per size, area growing with size index."""
    ps = {}
    for i, s in enumerate(sizes):
        ps[s] = [dict(name="BODY", poly=box(0, 0, w + 20 * i, h + 30 * i), qty=1)]
    return ps


class SpreadSplitTests(unittest.TestCase):
    def test_plies_at_or_under_pmax_are_one_spread(self):
        self.assertEqual(cutplan.split_spreads(1, 225), [1])
        self.assertEqual(cutplan.split_spreads(200, 225), [200])
        self.assertEqual(cutplan.split_spreads(225, 225), [225])

    def test_269_plies_split_into_spreads_no_larger_than_225(self):
        lays = cutplan.split_spreads(269, 225)
        self.assertEqual(lays, [135, 134])
        self.assertEqual(sum(lays), 269)
        self.assertTrue(all(p <= 225 for p in lays))
        self.assertEqual(len(lays), 2)


class PlannerSpreadTests(unittest.TestCase):
    def setUp(self):
        self.demand = {"M": 1345, "L": 1076, "XL": 538, "2XL": 269}
        self.pmax = 225
        self.width_mm = 70 * 25.4
        self.lmax_mm = 11000.0

    def _solve(self, pieceset, demand=None, pmax=None, eff=0.88, max_bundles=16):
        demand = demand or self.demand
        return cutplan.solve(
            demand, pieceset, self.width_mm, self.lmax_mm, pmax or self.pmax,
            lambda r: eff, over_pct=2.0, under_pct=0.0, max_bundles=max_bundles,
            min_plies=5, time_limit=20,
        )

    def test_pmax_applies_per_spread_not_per_marker(self):
        ps = realpieces.load_pieceset(os.path.join(ROOT, "tukamark", "real_pieces_70.json"))
        sol = self._solve(ps)
        self.assertTrue(sol["markers"])
        for m in sol["markers"]:
            self.assertEqual(sum(m["lays"]), m["total_plies"])
            self.assertTrue(all(p <= self.pmax for p in m["lays"]), m)
            if m["total_plies"] <= self.pmax:
                self.assertEqual(m["lays"], [m["total_plies"]])
            else:
                self.assertGreater(len(m["lays"]), 1)
                self.assertEqual(len(m["lays"]), math.ceil(m["total_plies"] / self.pmax))

    def test_order_mpo_000148913_can_use_one_repeated_scale(self):
        ps = realpieces.load_pieceset(os.path.join(ROOT, "tukamark", "real_pieces_70.json"))
        sol = self._solve(ps)
        self.assertEqual(len(sol["markers"]), 1, sol["markers"])
        m = sol["markers"][0]
        self.assertEqual(m["ratio"], {"M": 5, "L": 4, "XL": 2, "2XL": 1})
        self.assertEqual(m["total_plies"], 269)
        self.assertEqual(m["lays"], [135, 134])
        self.assertEqual(sol["cut"], self.demand)

    def test_marker_with_plies_under_pmax_is_one_spread(self):
        ps = realpieces.load_pieceset(os.path.join(ROOT, "tukamark", "real_pieces_70.json"))
        demand = {"M": 50, "L": 40, "XL": 20, "2XL": 10}  # 10 layers of 5:4:2:1
        sol = self._solve(ps, demand=demand)
        self.assertEqual(len(sol["markers"]), 1)
        m = sol["markers"][0]
        self.assertLessEqual(m["total_plies"], self.pmax)
        self.assertEqual(m["lays"], [m["total_plies"]])

    def test_tiny_residual_not_preferred_when_one_scale_covers_order(self):
        ps = realpieces.load_pieceset(os.path.join(ROOT, "tukamark", "real_pieces_70.json"))
        sol = self._solve(ps)
        tiny = [m for m in sol["markers"] if m["total_plies"] <= 5]
        self.assertEqual(tiny, [], sol["markers"])
        self.assertEqual(len(sol["markers"]), 1)

    def test_reduced_ratio_is_a_candidate_even_when_bundle_cap_is_high(self):
        demand = self.demand
        cands = cutplan.candidates(demand, B=30)
        keys = {tuple(sorted(r.items())) for r in cands}
        self.assertIn(tuple(sorted({"M": 5, "L": 4, "XL": 2, "2XL": 1}.items())), keys)
        red, g = cutplan.reduced_ratio(demand)
        self.assertEqual(g, 269)
        self.assertEqual(red, {"M": 5, "L": 4, "XL": 2, "2XL": 1})

    def test_single_scale_cover_allows_plies_above_pmax(self):
        ratio = {"M": 5, "L": 4, "XL": 2, "2XL": 1}
        self.assertEqual(cutplan.plies_to_cover(ratio, self.demand, over_pct=2.0, under_pct=0.0), 269)
        self.assertGreater(269, self.pmax)

    def test_real_fabric_prefers_single_repeated_scale_when_split_has_tiny_residual(self):
        demand = self.demand
        single = [dict(ratio={"M": 5, "L": 4, "XL": 2, "2XL": 1}, total_plies=269, lays=[135, 134])]
        split = [
            dict(ratio={"M": 6, "L": 4, "XL": 2, "2XL": 1}, total_plies=5, lays=[5]),
            dict(ratio={"M": 3, "L": 3, "XL": 3, "2XL": 2}, total_plies=132, lays=[132]),
            dict(ratio={"M": 9, "L": 7}, total_plies=63, lays=[63]),
            dict(ratio={"M": 8, "L": 5, "XL": 3}, total_plies=44, lays=[44]),
        ]
        # Same fabric: one repeated scale wins because it uses fewer markers and no 5-ply residual.
        self.assertTrue(cutplan.prefer_real_plan(2416.0, single, 0.862, 2416.0, split, 0.862, demand))
        # Clearly lower fabric still wins even if that plan uses more markers.
        self.assertTrue(cutplan.prefer_real_plan(2300.0, split, 0.870, 2416.0, single, 0.886, demand))
        self.assertFalse(cutplan.prefer_real_plan(2416.0, split, 0.862, 2416.0, single, 0.862, demand))


class DummyGeometryPlannerTests(unittest.TestCase):
    def test_repeated_scale_on_simple_rectangles(self):
        demand = {"S": 30, "M": 20}
        ps = _rect_pieceset(["S", "M"], w=200, h=300)
        sol = cutplan.solve(demand, ps, width_mm=800, lmax_mm=5000, pmax=10,
                            eff_fn=lambda r: 0.8, over_pct=0.0, under_pct=0.0,
                            max_bundles=6, min_plies=2, time_limit=10)
        self.assertTrue(sol["markers"])
        for m in sol["markers"]:
            self.assertTrue(all(p <= 10 for p in m["lays"]))
            self.assertEqual(sum(m["lays"]), m["total_plies"])
        # 30:20 = 3:2, ten plies of S3 M2 covers exactly with pmax=10 -> one spread of 10
        # or more plies of a smaller ratio split across spreads. Either way no spread exceeds pmax.
        self.assertGreaterEqual(sol["cut"]["S"], 30)
        self.assertGreaterEqual(sol["cut"]["M"], 20)


if __name__ == "__main__":
    unittest.main()
