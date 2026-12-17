import itertools
import unittest
from arena.certified_routing import DecisionModel


class CertifiedRoutingTests(unittest.TestCase):
    def test_exact_equivalence_for_all_full_vectors_and_budgets(self):
        for weights in ((98, 1, 1), (60, 20, 20), (1, 1, 1), (0, 0, 1), (1, 2, 3, 10)):
            for threshold in (6, 9, 10):
                model = DecisionModel(weights, 99, 100, threshold, 10)
                for bits in itertools.product((0, 1), repeat=len(weights)):
                    for budget in range(len(weights) + 1):
                        seen = []
                        def read(i):
                            seen.append(i)
                            return bits[i]
                        result = model.certify(read, budget)
                        self.assertEqual(tuple(seen), result['read_ids'])
                        self.assertLessEqual(len(seen), budget)
                        if result['status'] == 'CERTIFIED':
                            self.assertEqual(result['decision'], model.full(bits))
                            # Independently enumerate every possible unread completion.
                            unread = [i for i in range(len(weights)) if i not in seen]
                            for fill in itertools.product((0, 1), repeat=len(unread)):
                                candidate = list(bits)
                                for i, b in zip(unread, fill):
                                    candidate[i] = b
                                self.assertEqual(result['decision'], model.full(candidate))
                        else:
                            self.assertEqual(result['status'], 'UNRESOLVED_BUDGET')
                            self.assertIsNone(result['decision'])
                            self.assertLess(budget, len(weights))

    def test_dominant_route_never_reads_irrelevant_sensors(self):
        model = DecisionModel((1, 98, 1), 99, 100, 9, 10)
        for bit, expected in ((0, 'negative'), (1, 'positive')):
            def read(i):
                self.assertEqual(i, 1)
                return bit
            result = model.certify(read, 1)
            self.assertEqual(result['decision'], expected)
            self.assertEqual(result['read_ids'], (1,))

    def test_missing_source_and_insufficient_budget_are_not_abstentions(self):
        model = DecisionModel((98, 2), 99, 100, 9, 10)
        self.assertEqual(model.certify(lambda _: None)['status'], 'UNRESOLVED_SOURCE')
        self.assertEqual(model.certify(lambda _: 1, 0)['status'], 'UNRESOLVED_BUDGET')
        self.assertIsNone(model.certify(lambda _: None)['decision'])
        with self.assertRaises(ValueError):
            model.certify(lambda _: 1, 3)

    def test_exact_threshold_boundaries(self):
        model = DecisionModel((9, 1), 1, 1, 9, 10)
        self.assertEqual(model.certify(lambda i: 1, 1)['decision'], 'positive')
        self.assertEqual(model.certify(lambda i: 0, 1)['decision'], 'negative')

    def test_rejects_bad_model_and_full_vector(self):
        for weights in ((), (0, 0), (1, -1), (1, True)):
            with self.assertRaises(ValueError):
                DecisionModel(weights, 99, 100, 9, 10)
        with self.assertRaises(ValueError):
            DecisionModel((1, 1), 1, 2, 9, 10)
        with self.assertRaises(ValueError):
            DecisionModel((1, 1), 99, 100, 1, 2)
        with self.assertRaises(ValueError):
            DecisionModel((1, 1), 99, 100, 9, 10).full((1, None))


if __name__ == '__main__':
    unittest.main()
