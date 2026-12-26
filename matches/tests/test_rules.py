import unittest
from itertools import combinations, product

from matches.rules import Offer, choose, fits, split


class PlayMergeRules(unittest.TestCase):
    def test_joint_groups(self):
        self.assertEqual(choose(4, [Offer(1, 3), Offer(2, 2), Offer(3, 2)]), (2, 3))
        self.assertEqual(choose(4, [Offer(12, 4), Offer(10, 3), Offer(11, 1)]), (10, 11))
        self.assertEqual(choose(0, []), ())

    def test_capacity(self):
        self.assertTrue(fits(10, 6, 3))
        self.assertFalse(fits(10, 9, 3))
        self.assertTrue(fits(10, 9, 1))

    def test_reject_bad_input(self):
        for invalid in (0, -2, 2.5, True):
            with self.assertRaises(ValueError):
                fits(10, 6, invalid)
        with self.assertRaises(ValueError):
            choose(4, [Offer(1, 1), Offer(1, 2)])
        with self.assertRaises(ValueError):
            split(100, [(1, 1), (1, 1)])

    def test_money(self):
        self.assertEqual(split(200000, [("h", 6), ("g", 3)]), {"h": 133334, "g": 66666})
        self.assertEqual(
            split(200000, [("h", 6), ("a", 2), ("b", 2)]), {"h": 120000, "a": 40000, "b": 40000}
        )
        for n in range(2, 31):
            for cost in (10000, 199999, 200000, 5000001):
                rows = split(cost, [(i, 1) for i in range(n)])
                self.assertEqual(sum(rows.values()), cost)
                self.assertLessEqual(max(rows.values()) - min(rows.values()), 1)

    def test_optimizer_against_all_subsets(self):
        for sizes in product((1, 2, 3, 4), repeat=4):
            parties = [Offer(i, s) for i, s in enumerate(sizes, 1)]
            for free in range(9):
                options = [
                    (sum(c.size for c in combo), tuple(c.id for c in combo))
                    for k in range(5)
                    for combo in combinations(parties, k)
                    if sum(c.size for c in combo) <= free
                ]
                expected = min(options, key=lambda x: (-x[0], x[1]))[1]
                self.assertEqual(choose(free, parties), expected)


if __name__ == "__main__":
    unittest.main()
