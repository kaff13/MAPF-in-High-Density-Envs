"""Regression cases for independent goal access policies."""

import unittest

from benchmark.maps import GridMap, Instance
from benchmark.validation import check_trace
from lab.solvers import STRATEGIES, plan


def corner(y=2, extra=(), flip=False):
    def transform(cells):
        return tuple((3 - x, 3 - y) for x, y in cells) if flip else cells

    grid = GridMap("corner", 4, 4, frozenset(), transform(((0, 0), (1, 0))))
    starts = transform(((0, y), (1, 0), (0, 0)) + extra)
    return Instance("corner", grid, starts, 30, 0)


class AccessTests(unittest.TestCase):
    def run_case(self, case, name, status="solved", ticks=15, **options):
        frames, stats = plan(case, **(STRATEGIES[name] | {"ticks": ticks} | options))
        check = check_trace(case, frames)
        self.assertEqual(check.status, status, (name, check.detail, stats))
        self.assertLessEqual(len(frames) - 1, ticks)
        return frames, stats

    def test_prevention_and_recovery_independent(self):
        for flip in (False, True):
            case = corner(flip=flip)
            self.run_case(case, "wave_visits", "unsolved")
            self.run_case(case, "ahead", "unsolved")
            for prefix in ("", "ahead_"):
                early, stats = self.run_case(case, prefix + "protect")
                self.assertEqual((stats["protected_goals"], stats["unsealed"]), (1, 0))
                late, stats = self.run_case(case, prefix + "unseal")
                self.assertEqual((stats["protected_goals"], stats["unsealed"]), (0, 1))
                self.assertLess(len(early), len(late))

    def test_already_sealed_and_atomic_budget(self):
        case = corner(1)
        self.run_case(case, "protect", "unsolved")
        short, stats = self.run_case(case, "unseal", "unsolved", ticks=4)
        self.assertTrue(all(tuple(frame) == case.starts for frame in short))
        self.assertEqual(stats["maneuver_ticks"], 0)
        _, stats = self.run_case(case, "unseal", ticks=5)
        self.assertEqual(stats["maneuver_ticks"], 5)

    def test_stage_two_vacancies_before_the_maneuver(self):
        case = corner(1, ((1, 1), (0, 2)))
        _, stats = self.run_case(case, "unseal", ticks=7)
        self.assertEqual(stats["maneuver_ticks"], 7)
        self.run_case(case, "unseal", ticks=6, status="unsolved")

    def test_access_duo_chooses_shorter_or_only_solution(self):
        for case in (corner(), corner(1)):
            selected, stats = self.run_case(case, "access_duo")
            a, _ = self.run_case(case, "ahead_unseal")
            b, _ = plan(case, **(STRATEGIES["protect"] | dict(ticks=15)))
            valid = check_trace(case, b).status == "solved"
            self.assertEqual(selected, min((a, b), key=len) if valid else a)
            self.assertEqual(stats["first_ticks"], len(a) - 1)
            self.assertEqual(stats["second_ticks"], len(b) - 1 if valid else -1)
            self.assertEqual(stats["chose_second"], valid and len(b) < len(a))

    def test_only_one_vacancy(self):
        occupied = set(corner(1).starts) | {(3, 3)}
        case = corner(
            1, tuple((x, y) for x in range(4) for y in range(4) if (x, y) not in occupied)
        )
        _, stats = self.run_case(case, "ahead_protect", "unsolved", unseal=True)
        self.assertEqual((stats["protected_goals"], stats["unsealed"]), (0, 0))
        self.assertEqual(stats["lookahead"], 8)

    def test_reject_incompatible_settings(self):
        for option in (
            dict(protect=True),
            dict(unseal=True),
            dict(access_duo=True),
            dict(prefetch=True, adaptive=True),
        ):
            with self.assertRaises(ValueError):
                plan(corner(), **option)
