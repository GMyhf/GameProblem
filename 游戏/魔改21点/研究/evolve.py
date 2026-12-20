"""Offline self-play for GPT. No changes to game files, weights or replays.

A generation rotates 4 seats per block. The incumbent and mutated policies
compete in shuffled groups of four on disjoint seeds. The winning settings are
only proposals. Check them on fresh seeds before promoting any to the game.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import time

from arena import play, we
from witch_gpt import GPTStrategy

DEFAULTS = GPTStrategy()


def perturb(parent, rng, scale):
    child = dict(parent)
    weights = parent.get("weights", {}).copy()
    for key in we.ALL_BOONS:
        if rng.random() < .54:
            weights[key] = round(max(-8., min(10., weights.get(key, 0.) +
                                 rng.gauss(0., scale * (2.5 if key in we.EXTRA_BOONS else 1.7)))), 2)
    child["weights"] = weights
    for k, center, width, low, high in (
        ("select", 0., .85, -2.8, 3.5), ("reserve", 0., 1.5, -4., 5.),
        ("risk", 1., 3., 0., 16.), ("engine", 1., 1., -2., 4.),
        ("tempo", 1.8, 1.3, -2., 5.), ("duel", 1., .5, 0., 2.5),
        ("shift", 0., .9, -3., 3.), ("spread", 1., .25, .5, 2.),
        ("failure", 1., .35, .3, 2.), ("health", 16., 5., 5., 30.),
        ("greed", .8, .35, .1, 2.), ("future", .12, .04, .03, .3)):
        if rng.random() < .8:
            baseline = parent.get(k, getattr(DEFAULTS, k, center))
            child[k] = round(max(low, min(high, baseline + rng.gauss(0,scale*width))), 2)
    return child


def evaluate(pool, policies, seed, games, rng):
    n = len(policies)
    labels = [json.dumps(p, separators=(",",":")) for p in policies]
    tasks, groups = [], []
    order = list(range(n))
    for _ in range(games // 4):
        rng.shuffle(order)
        for i in range(0, n, 4):
            group = order[i:i+4]
            for _ in range(4):
                tasks.append((seed + len(tasks), [labels[j] for j in group], False, False))
                groups.append(group)
    scores, wins = [0.] * n, [0.] * n
    for ids, result in zip(groups, pool.map(play, tasks, chunksize=12)):
        for j, p in zip(ids, result["players"]):
            wins[j] += p["share"]
            scores[j] += p["share"] + 0.07*(2.5 - p["rank"]) + 0.013*p["first"]
    return sorted([(scores[j]/games, wins[j]/games, j) for j in range(n)], reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", default="{}", help="Initial GPT settings in JSON")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--start", type=int, default=200000)
    parser.add_argument("--games", type=int, default=320, help="per candidate per generation")
    parser.add_argument("--generations", type=int, default=5)
    parser.add_argument("--population", type=int, default=12)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--verify-games", type=int, default=0,
                        help="Fresh 2 vs 2 games for the last challenger and original parent")
    a = parser.parse_args()
    if a.population < 4 or a.population % 4 or a.games < 4 or a.games % 4 or a.generations < 1:
        parser.error("Use positive multiples of four for --games and --population")
    if a.verify_games < 0 or a.verify_games % 4:
        parser.error("--verify-games must be zero or a positive multiple of four")
    rng = random.Random(a.start)
    root = json.loads(a.parent)
    parents = [root]
    t0 = time.perf_counter()
    history = []
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        for g in range(a.generations):
            policies = parents.copy()
            while len(policies) < a.population:
                policies.append(perturb(rng.choice(parents), rng, 1.0 - 0.5*g/a.generations))
            seed = a.start + a.population*a.games*g//4
            rows = evaluate(pool, policies, seed, a.games, rng)
            parents = [policies[j] for _,_,j in rows[:max(2,a.population//4)]]
            history.append(dict(seed=seed, scores=rows, policies=policies, best=parents[0]))
            a.out.write_text(json.dumps(history), encoding="utf-8")
            print(f"Gen {g+1}: leader {rows[0][2]}, win {rows[0][1]:.3f}, "
                  f"incumbent {next(win for _,win,j in rows if j == 0):.3f}, "
                  f"{time.perf_counter()-t0:.1f}s", flush=True)
        if a.verify_games:
            start = a.start + a.population * a.games * a.generations // 4
            challenger, incumbent = json.dumps(parents[0]), json.dumps(root)
            seats = [challenger, incumbent, challenger, incumbent]
            tasks = [(start+i, seats, False, False) for i in range(a.verify_games)]
            shares = [sum(row["players"][j]["share"] for j in (0, 2))
                      for row in pool.map(play, tasks, chunksize=8)]
            rate = sum(shares) / len(shares)
            history[-1]["verification"] = dict(start=start, games=len(shares),
                                                 challenger_share=rate, parent_share=1-rate)
            a.out.write_text(json.dumps(history), encoding="utf-8")
            print(f"Fresh 2 vs 2, {len(shares)} games: challenger {rate:.2%}, parent {1-rate:.2%}")


if __name__ == "__main__":
    main()
