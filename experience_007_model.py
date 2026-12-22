#!/usr/bin/env python3
"""007: numerical model of action-dependent acoustic contingency.

No microphone, playback, network or persistent state. Not a consciousness model.
"""
import argparse
import math
import random
from collections import Counter

ACTIONS = ("silence", "form_a", "form_b", "form_c")


class Contingency:
    """Learn a conditional event probability relative to the silent control."""

    def __init__(self, seed=7):
        self.rng = random.Random(seed)
        self.counts = {a: [0, 0] for a in ACTIONS}

    def observe(self, action, external_event):
        if action not in self.counts or type(external_event) is not bool:
            raise ValueError("Expected known action and a Boolean observation")
        self.counts[action][0] += 1
        self.counts[action][1] += int(external_event)

    def probability(self, action):
        n, k = self.counts[action]
        return (k + 1) / (n + 2)

    def score(self, action):
        return self.probability(action) - self.probability("silence")

    def choose(self):
        # Each decision reserves at least 25% probability for silent controls.
        if self.rng.random() < 0.25:
            return "silence"
        # Positive evidence can favor revisiting a form, but all remain possible.
        weights = [math.exp(3 * self.score(a)) for a in ACTIONS]
        return self.rng.choices(ACTIONS, weights=weights, k=1)[0]


def simulate(mode, learning=True, seed=7, steps=4000):
    model = Contingency(seed)
    environment = random.Random(seed + 1)
    # Artificial event probabilities; chosen by us, not learned from a person.
    chances = dict.fromkeys(ACTIONS, 0.2)
    if mode == "contingent":
        chances["form_b"] = 0.8
    elif mode != "independent":
        raise ValueError("Unknown environment")
    late = Counter()
    for i in range(steps):
        action = model.choose()
        event = environment.random() < chances[action]
        if learning:
            model.observe(action, event)
        if i >= steps // 2:
            late[action] += 1
    return model, late


def self_test():
    model = Contingency()
    assert all(model.score(a) == 0 for a in ACTIONS)
    for _ in range(20):
        model.observe("form_b", True)
        model.observe("silence", False)
    assert model.score("form_b") > model.score("form_a")
    assert model.score("silence") == 0
    try:
        model.observe("form_b", "yes")
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid observation accepted")
    a, counts = simulate("contingent")
    b, repeated = simulate("contingent")
    assert counts == repeated and a.counts == b.counts
    assert a.score("form_b") > 0.4
    assert counts["form_b"] > counts["form_a"]
    _, frozen = simulate("contingent", learning=False)
    _, independent = simulate("independent", learning=False)
    assert frozen == independent
    for mode in ("independent", "contingent"):
        _, result = simulate(mode)
        assert result["silence"] > 0 and sum(result.values()) == 2000
    print("007: numerical model self-test OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    for mode, learning in (("contingent", True), ("independent", True),
                           ("contingent", False)):
        model, counts = simulate(mode, learning)
        total = sum(counts.values())
        print(f"Environment: {mode}; learning: {learning}")
        print("Late action shares:", {a: round(counts[a]/total, 3) for a in ACTIONS})
        if learning:
            print("Estimated event probabilities:",
                  {a: round(model.probability(a), 3) for a in ACTIONS})


if __name__ == "__main__":
    main()
