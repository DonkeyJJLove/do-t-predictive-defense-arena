import unittest
from arena.sequential import optimize_adaptive_policy


def probe(pid, outcomes, cost=1):
    return {"probe_id": pid, "costs": {"reads": cost, "cpu": cost}, "outcomes": outcomes}


class AdaptivePolicyTests(unittest.TestCase):
    def setUp(self):
        # Four equally likely states. The target decision is the state family
        # (A vs B); the first observation reveals the within-family subtype,
        # which chooses the useful follow-up sensor.
        self.prior = {"A0": .25, "A1": .25, "B0": .25, "B1": .25}
        self.losses = {"class-A": {h: 0 if h.startswith("A") else 1 for h in self.prior},
                       "class-B": {h: 1 if h.startswith("A") else 0 for h in self.prior}}
        self.scout = probe("scout", {"s0": {"A0": 1, "A1": 0, "B0": 1, "B1": 0},
                                    "s1": {"A0": 0, "A1": 1, "B0": 0, "B1": 1}})
        # Both sensors and the scout have zero marginal class information.
        # Once the scout reveals subtype, either calibrated sensor is 80% accurate.
        self.sensor0 = probe("sensor0", {"z1": {"A0": .8, "A1": .2, "B0": .2, "B1": .8},
                                         "z0": {"A0": .2, "A1": .8, "B0": .8, "B1": .2}})
        self.sensor1 = probe("sensor1", {"z1": {"A0": .2, "A1": .8, "B0": .8, "B1": .2},
                                         "z0": {"A0": .8, "A1": .2, "B0": .2, "B1": .8}})

    def test_exact_adaptive_tree_beats_stop_and_one_step_greedy(self):
        probes = [self.scout, self.sensor0, self.sensor1]
        one_step = optimize_adaptive_policy(prior=self.prior, losses=self.losses,
            probes=probes, resource_budget={"reads": 1, "cpu": 1},
            resource_prices={"reads": .01, "cpu": .0})
        result = optimize_adaptive_policy(prior=self.prior, losses=self.losses,
            probes=probes, resource_budget={"reads": 2, "cpu": 2},
            resource_prices={"reads": .01, "cpu": .0})
        self.assertEqual(one_step["policy"]["kind"], "stop")
        self.assertAlmostEqual(one_step["expected_total_loss"], .5)
        self.assertEqual(result["status"], "OPTIMAL_FOR_DECLARED_FINITE_MODEL")
        self.assertEqual(result["policy"]["kind"], "probe")
        self.assertEqual(result["policy"]["probe_id"], "scout")
        self.assertAlmostEqual(result["terminal_loss_only"], .5)
        self.assertAlmostEqual(result["expected_total_loss"], .22)
        branches = result["policy"]["branches"]
        self.assertIn(branches["s0"]["plan"]["probe_id"], {"sensor0", "sensor1"})
        self.assertIn(branches["s1"]["plan"]["probe_id"], {"sensor0", "sensor1"})

    def test_resource_caps_are_hard_per_dimension(self):
        expensive = probe("expensive", {"yes": {"A0": 1, "A1": 1, "B0": 0, "B1": 0},
                                         "no": {"A0": 0, "A1": 0, "B0": 1, "B1": 1}}, cost=2)
        result = optimize_adaptive_policy(prior=self.prior, losses=self.losses,
            probes=[expensive], resource_budget={"reads": 1, "cpu": 5},
            resource_prices={"reads": 0, "cpu": 0})
        self.assertEqual(result["policy"]["kind"], "stop")

    def test_invalid_probability_model_fails_closed(self):
        invalid = probe("bad", {"yes": {"A0": .7, "A1": 0, "B0": 0, "B1": 0},
                                "no": {"A0": 0, "A1": 0, "B0": 1, "B1": 1}})
        with self.assertRaisesRegex(ValueError, "likelihoods_must_sum_to_one"):
            optimize_adaptive_policy(prior=self.prior, losses=self.losses, probes=[invalid],
                resource_budget={"reads": 2, "cpu": 2}, resource_prices={"reads": 0, "cpu": 0})


if __name__ == "__main__":
    unittest.main()
