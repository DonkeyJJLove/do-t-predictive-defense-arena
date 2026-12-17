import unittest

from scripts.r21_d1 import arm_metrics, decide, generate_sessions


class R21D1DevelopmentTests(unittest.TestCase):
    def test_seed_reproduces_400_unique_sessions(self):
        first = generate_sessions()
        second = generate_sessions()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 400)
        self.assertEqual(len({row["session_id"] for row in first}), 400)

    def test_observations_do_not_imply_a_resolved_decision_without_reinvestment(self):
        self.assertIsNone(decide([(0.75, 1)]))
        self.assertIsNone(decide([(0.75, 0)]))

    def test_two_agreeing_channels_resolve_and_conflicting_channels_abstain(self):
        self.assertEqual(decide([(0.75, 1), (0.90, 1)]), 1)
        self.assertEqual(decide([(0.75, 0), (0.90, 0)]), 0)
        self.assertIsNone(decide([(0.75, 1), (0.90, 0)]))
        self.assertIsNone(decide([(0.75, 0), (0.90, 1)]))

    def test_collector_round_trip_scores_same_information_identically(self):
        sessions = generate_sessions()
        observations = {row["session_id"]: {"A": row["A"], "B": row["B"]} for row in sessions}
        strong = arm_metrics(sessions, observations, "grouped_planner")
        reinvest = arm_metrics(sessions, observations, "r21_reinvestment")
        otel = arm_metrics(sessions, observations, "otel_full_path")
        self.assertEqual(strong, reinvest)
        self.assertEqual(strong, otel)
        self.assertEqual((strong["correct_resolutions"], strong["wrong_resolutions"], strong["abstentions"]),
                         (272, 7, 121))
        no_reinvest = arm_metrics(sessions, observations, "no_reinvestment")
        self.assertEqual((no_reinvest["correct_resolutions"], no_reinvest["wrong_resolutions"], no_reinvest["abstentions"]),
                         (0, 0, 400))


if __name__ == "__main__":
    unittest.main()
