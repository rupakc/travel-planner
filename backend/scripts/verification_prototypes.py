"""Throwaway prototypes behind docs/Verification-Architecture.md (F17, F19, F20).

Manual only, never CI and never imported by the app. Each check prints one
line; the document quotes these lines. Run:

    python3 backend/scripts/verification_prototypes.py
"""

from __future__ import annotations

import itertools
import random
import time

BASES = ("agent", "estimate", "factor", "published", "observed")  # weakest first
RANK = {b: i for i, b in enumerate(BASES)}


def compare(lo: int, hi: int, unknown: int, limit: int, sure_lo: int) -> str:
    """F19: the first match wins."""
    if sure_lo > limit:
        return "over"
    if lo > limit:
        return "may_be_over"
    if unknown > 0:
        return "cannot_tell"
    if hi <= limit:
        return "within"
    return "depends"


def guarded_totals(cases: int = 20000, seed: int = 7) -> str:
    """A true value inside every range must give a true total that no verdict
    contradicts. Unknown lines have a hidden true value of 0 or more."""
    rnd = random.Random(seed)
    wrong = 0
    for _ in range(cases):
        lo = hi = sure = truth = unknown = 0
        for _ in range(rnd.randint(1, 8)):
            if rnd.random() < 0.15:
                unknown += 1
                truth += rnd.randint(0, 500)
                continue
            a = rnd.randint(0, 900)
            b = a + rnd.choice([0, 0, rnd.randint(0, 400)])
            basis = rnd.choice(BASES)
            lo, hi = lo + a, hi + b
            truth += rnd.randint(a, b)
            if basis == "observed":
                sure += a
        limit = rnd.randint(0, 5000)
        verdict = compare(lo, hi, unknown, limit, sure)
        if verdict in ("over", "may_be_over") and truth <= limit:
            wrong += 1
        if verdict == "within" and truth > limit:
            wrong += 1
    return f"guarded totals: {wrong} wrong verdicts in {cases} random totals"


def smallest(options: list[list[float]], need: float):
    """F20: one option per category (index 0 = no change); fewest changes,
    then the smallest total saving."""
    best = None
    for combo in itertools.product(*[range(len(c)) for c in options]):
        saving = sum(options[i][j] for i, j in enumerate(combo))
        used = sum(1 for j in combo if j)
        if saving >= need - 1e-9 and (best is None or (used, saving) < best):
            best = (used, saving)
    return best


def levers(cases: int = 3000, seed: int = 3) -> str:
    """Categories whose levers are alternatives (as diets are)."""
    rnd = random.Random(seed)
    same = more = solvable = 0
    start = time.perf_counter()
    for _ in range(cases):
        options = [
            [0.0] + sorted(rnd.uniform(0, 80) for _ in range(rnd.randint(0, 4)))
            for _ in range(5)
        ]
        need = rnd.uniform(0, sum(max(c) for c in options))
        best = smallest(options, need)
        if best is None:
            continue
        solvable += 1
        got, used = 0.0, 0
        for saving in sorted((max(c) for c in options), reverse=True):
            if got >= need - 1e-9:
                break
            got, used = got + saving, used + 1
        same += used == best[0]
        more += got > best[1] + 1e-9
    ms = 1000 * (time.perf_counter() - start) / cases
    return (
        f"levers: {solvable} solvable; biggest-first used the same number of changes in {same} "
        f"and cut more than needed in {more}; {ms:.2f} ms per case"
    )


def lever_worst_case() -> str:
    options = [[0.0, 1.0, 2.0, 3.0, 4.0, 5.0]] * 5
    start = time.perf_counter()
    smallest(options, 12.0)
    return f"levers, 7,776 combinations: {1000 * (time.perf_counter() - start):.0f} ms"


def best_day(n, travel, visit, window, start, end, score) -> int:
    """F17: search over sets of stops; index n is the hotel."""
    best: dict[tuple[int, int], int] = {}
    for j in range(n):
        done = max(start + travel[n][j], window[j][0]) + visit[j]
        if done <= window[j][1]:
            best[(1 << j, j)] = done
    for size in range(1, n):
        for (seen, last), done in [
            x for x in best.items() if bin(x[0][0]).count("1") == size
        ]:
            for k in range(n):
                if seen >> k & 1:
                    continue
                finish = max(done + travel[last][k], window[k][0]) + visit[k]
                key = (seen | 1 << k, k)
                if finish <= window[k][1] and finish < best.get(key, 10**9):
                    best[key] = finish
    top = 0
    for (seen, last), done in best.items():
        if done + travel[last][n] <= end:
            top = max(top, sum(score[i] for i in range(n) if seen >> i & 1))
    return top


def every_order(n, travel, visit, window, start, end, score) -> int:
    top = 0
    for size in range(1, n + 1):
        for order in itertools.permutations(range(n), size):
            now, last, ok = start, n, True
            for j in order:
                now = max(now + travel[last][j], window[j][0]) + visit[j]
                last = j
                if now > window[j][1]:
                    ok = False
                    break
            if ok and now + travel[last][n] <= end:
                top = max(top, sum(score[j] for j in order))
    return top


def day_order(days: int = 600, seed: int = 5) -> str:
    rnd = random.Random(seed)

    def day(n: int, wide: bool = False):
        travel = [
            [0 if i == j else rnd.randint(5, 60) for j in range(n + 1)]
            for i in range(n + 1)
        ]
        visit = [20 if wide else rnd.randint(30, 180) for _ in range(n)]
        if wide:
            window = [(0, 5000)] * n
        else:
            window = [
                (o, o + rnd.randint(120, 600))
                for o in (rnd.randint(480, 900) for _ in range(n))
            ]
        return (
            n,
            travel,
            visit,
            window,
            0 if wide else 540,
            5000 if wide else 1320,
            [rnd.randint(1, 10) for _ in range(n)],
        )

    differ = 0
    for _ in range(days):
        d = day(rnd.randint(1, 6))
        differ += best_day(*d) != every_order(*d)
    timings = []
    for n in (10, 12):
        d = day(n, wide=True)
        start = time.perf_counter()
        best_day(*d)
        timings.append(f"{n} stops {1000 * (time.perf_counter() - start):.0f} ms")
    return f"day order: {differ} of {days} days differ from trying every order; nothing pruned: {', '.join(timings)}"


if __name__ == "__main__":
    for line in (guarded_totals(), levers(), lever_worst_case(), day_order()):
        print(line)
