"""Local four-seat benchmark. No game history or player data is written.

Run python -B arena.py --help. Use --native to run the game's original
DeepSeek projections, including full deep copies. No network or extra packages.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import copy
import json
from pathlib import Path
import random
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "代码"))
import witch_engine as we
import witch_ai as ai


class FastDeepSeek(ai.DeepSeekStrategy):
    """Benchmark-only copy optimization. Reuse DeepSeek's full scoring and search.

    _resolve_draw only writes to the drawn card, an R55 target, per-round
    collections and (R22) other players' limits/A values. Preserve the same
    pile, RNG state, action order and strategy. Never enabled in the game UI.
    """
    def _for_draw_profile(self, game, p, profile):
        g = copy(game)
        g.log = []
        g.record_replay = False
        g.provider = None
        g.players = game.players.copy()
        cp = copy(p)
        g.players[p.index] = cp
        cp.ace_values = p.ace_values.copy()
        cp.used_bust = p.used_bust.copy()
        cp.boons = [b for b in p.boons if b != "R63"]
        cp.hand = p.hand.copy()
        cp.draw_pile = p.draw_pile.copy()
        for i, card in enumerate(cp.draw_pile):
            if ai._card_profile(card) == profile:
                cp.draw_pile.insert(0, copy(cp.draw_pile.pop(i)))
                break
        else:
            return g, cp
        if "R22" in cp.boons:
            for q in game.players:
                if q is not p:
                    other = copy(q)
                    other.ace_values = q.ace_values.copy()
                    g.players[q.index] = other
        if "R24" in cp.boons or "R55" in cp.boons:
            g.rng = random.Random(0)
            g.rng.setstate(game.rng.getstate())
        if "R55" in cp.boons and "R55" not in cp.used_bust:
            cp.draw_pile[1:] = [copy(c) for c in cp.draw_pile[1:]]
        g._resolve_draw(cp)
        return g, cp


def strategy(label, native):
    if label == "ds":
        return ai.DeepSeekStrategy() if native else FastDeepSeek()
    if label == "v1":
        from witch_gpt_v1 import GPTStrategy as V1
        return V1()
    from witch_gpt import GPTStrategy
    if label.startswith("{"):
        settings = json.loads(label)
        settings.setdefault("adaptive", False)
        return GPTStrategy(**settings)
    return GPTStrategy()


class Match(we.WitchGame):
    def _ai_strategy(self, player):
        return self.policies[player.index]


def play(task):
    seed, labels, native, detail = task
    # Rotate through all four seats on consecutive, independently seeded deals.
    rotation = seed % 4
    labels = labels[-rotation:] + labels[:-rotation]
    kinds = ["deepseek" if t == "ds" else "gpt" for t in labels]
    if native and all(t in ("ds", "gpt") for t in labels):
        game = we.WitchGame(kinds, seed=seed)
    else:
        game = Match(kinds, seed=seed)
        game.policies = [strategy(t, native) for t in labels]
    game.start_game()
    stats = [Counter() for _ in game.players]
    history = []
    while not game.game_over:
        if game.phase == "duel":
            game.resolve_cycle()
        elif game.phase == "shop":
            game.complete_shop_phase()
            for p in game.alive_players():
                stats[p.index].update(buys=p.purchase_count, refresh=p.refresh_count)
        elif game.phase == "round_over":
            game.advance_round()
        else:
            raise RuntimeError(game.phase)
        if game.round_no > 150:
            raise RuntimeError(f"Unexpectedly long game {seed}")
        if game.phase in ("round_over", "game_over"):
            sm = game.round_summary
            if detail:
                history.append([(p.index, p.total_points(), p.limit(), p.extra_points,
                                 p.busted, p.carrots, p.gold, len(p.deck), list(p.boons))
                                for p in game.players if p.index in sm["ranks"]])
            for i, rank in sm["ranks"].items():
                stats[i].update(rounds=1, first=int(rank == 1), bust=int(rank == "bust"),
                                score=sm["scores"][i] if rank != "bust" else 0)
    players = []
    for i in range(4):
        pos = (i + rotation) % 4
        p = game.players[pos]
        players.append(dict(seat=pos, rank=game.final_ranks[pos],
                            share=int(pos in game.winners) / len(game.winners),
                            boons=p.boons, cards=len(p.deck), **stats[pos]))
    return {"seed": seed, "players": players, "rounds": game.round_no,
            **({"history": history} if detail else {})}


def report(results, labels):
    n = len(results)
    summary = []
    for label in dict.fromkeys(labels):
        ii = [i for i, t in enumerate(labels) if t == label]
        entries = [r["players"][i] for r in results for i in ii]
        m = len(entries)
        share = sum(e["share"] for e in entries) / m
        rounds = sum(e["rounds"] for e in entries)
        summary.append(dict(policy=label, seats=len(ii), games=n,
                            outright=sum(e["share"] == 1 for e in entries),
                            tied=sum(0 < e["share"] < 1 for e in entries),
                            win=round(share, 5), rank=round(sum(e["rank"] for e in entries)/m, 3),
                            bust=round(sum(e["bust"] for e in entries) / rounds, 4),
                            first=round(sum(e["first"] for e in entries) / rounds, 4),
                            deck=round(sum(e["cards"] for e in entries)/m, 1)))
    return summary


def scattered_seeds(n, sampling_seed):
    """Eight disjoint seed ranges, balanced seats, independent of the game's RNG.

    The first 32, 64, ... games give the same coverage as the complete panel,
    so a small native check can be compared directly with the fast run.
    """
    if n <= 0 or n % 32:
        raise ValueError("--scatter needs a positive multiple of 32 games")
    rng = random.Random(sampling_seed)
    result = []
    used = set()
    for _ in range(n // 32):
        for group in range(8):
            # 10 million through 2,009,999,999 inclusive.
            for seat in range(4):
                while True:
                    seed = 10_000_000 + group * 250_000_000 + 4 * rng.randrange(62_500_000) + seat
                    if seed not in used:
                        break
                used.add(seed)
                result.append(seed)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seats", nargs=4, default=["gpt", "ds", "ds", "ds"],
                        help="Four names: gpt, v1 (frozen GPT), ds, or a JSON object of GPT settings.")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--scatter", type=int, metavar="SAMPLING_SEED",
                        help="Sample across eight ranges and four seats instead of --start.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--native", action="store_true", help="Original DeepSeek game copies")
    parser.add_argument("--detail", action="store_true", help="Record per-round data")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.games < 1 or args.workers < 1:
        parser.error("positive --games and --workers required")
    if not all(t in ("gpt", "ds", "v1") or t.startswith("{") for t in args.seats):
        parser.error("unknown strategy")
    start = time.perf_counter()
    seeds = (range(args.start, args.start + args.games) if args.scatter is None
             else scattered_seeds(args.games, args.scatter))
    tasks = [(i, args.seats, args.native, args.detail) for i in seeds]
    if args.workers == 1:
        results = list(map(play, tasks))
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(play, tasks, chunksize=max(1, min(12, args.games // (4 * args.workers)))))
    summary = report(results, args.seats)
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    print(f"{len(results)} games, {time.perf_counter()-start:.2f}s", flush=True)
    if args.out:
        args.out.write_text(json.dumps(dict(summary=summary, results=results, native=args.native,
                                            scatter=args.scatter, seats=args.seats), ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
