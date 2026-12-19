"""Checks the simulator against the plan's identities on random synthetic questions."""
import os
import random
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from equiv import is_equiv  # noqa: E402
from simulate import always_think, cba, dart, full_cost  # noqa: E402


def make_q(rng, i):
    gold = "1"
    pick = lambda p: "1" if rng.random() < p else str(rng.randint(2, 4))
    n_think = rng.choice([100, 300, 700, 1500, 4000])
    drafts = {s: NS(answer=pick(0.5), n_tokens=rng.randint(100, 400), min_span_prob=rng.random(), truncated=False)
              for s in config.DRAFT_SEEDS}
    think = NS(answer=pick(0.7), n_think_tokens=n_think, n_answer_tokens=50, truncated=False)
    probes = {b: NS(b_requested=b, b_actual=b - rng.randint(0, 20), trial_answer=pick(0.6), n_tokens=5,
                    n_generated=32, geo_prob=rng.random(), closed=True)
              for b in config.GRID if b < n_think}
    return NS(id=f"q{i}", gold=gold, level=1, drafts=drafts, think=think, probes=probes, informed=None)


def test_identities():
    rng = random.Random(0)
    qs = [make_q(rng, i) for i in range(2000)]
    for b in config.GRID:
        acc = lambda f, **kw: sum(is_equiv(f(q, **kw)[0], q.gold) for q in qs)
        a_cba, a_dart, a_at = acc(cba, b=b), acc(dart), acc(always_think)
        lhs_dart, lhs_at = a_cba - a_dart, a_cba - a_at
        r1 = r2 = 0
        for q in qs:
            d1, d2 = q.drafts[0], q.drafts[1]
            if not is_equiv(d1.answer, d2.answer):
                continue
            D = is_equiv(d1.answer, q.gold)
            T = is_equiv(q.think.answer, q.gold)
            if b >= q.think.n_think_tokens or b not in q.probes:
                C = False  # whole trace reached without a probe -> a_T returned
            else:
                C = is_equiv(q.probes[b].trial_answer, d1.answer)
            if not C:
                r1 += int(not D and T) - int(D and not T)   # identity 2
            else:
                r2 += int(D and not T) - int(not D and T)   # identity 1
        assert lhs_dart == r1, (b, lhs_dart, r1)
        assert lhs_at == r2, (b, lhs_at, r2)


def test_costs():
    rng = random.Random(1)
    q = make_q(rng, 0)
    q.think.n_think_tokens = 5000
    q.probes = {b: NS(b_requested=b, b_actual=b, trial_answer="9", n_tokens=5, n_generated=32,
                      geo_prob=0.5, closed=True) for b in config.GRID}
    q.drafts[0].answer = q.drafts[1].answer = "1"
    q.probes[512].trial_answer = "1"
    a, tok, tt = cba(q, b=512)
    assert a == "1" and tok == q.drafts[0].n_tokens + q.drafts[1].n_tokens + 5 + 512 and tt == 512
    q.probes[512].trial_answer = "2"
    a, tok, tt = cba(q, b=512)
    assert a == q.think.answer and tok == q.drafts[0].n_tokens + q.drafts[1].n_tokens + 5 + full_cost(q.think)
