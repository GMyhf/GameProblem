"""Astra 新旧版本实战。逐张地图轮换全部座位，直接用正式引擎结算。
python -B selfplay.py --players 2 3 4 --seeds 3 --workers 4
python -B selfplay.py --boards 30 --seeds 1 --trace 5 --seat 0
python -B selfplay.py --validation --workers 5
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import importlib
import random
import statistics
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "代码"))
from territory_engine import TerritoryGame, DIRECTIONS


def strategy(name):
    if name == "live":
        return lambda g, i: g.choose_ai_action(i)
    decide = importlib.import_module(name).choose_astra_action
    return lambda g, i: decide(g, i, DIRECTIONS)


def play(case):
    candidate, opponent, n, b, limit, seed, seat, trace = case
    seats = [dict(kind="ai", ai_mode="normal") for _ in range(n)]
    g = TerritoryGame(b, limit, seats, random.Random(seed))
    policies = [strategy(opponent)] * n
    policies[seat] = strategy(candidate)
    times = []
    if trace:
        print("starts", [p.capital for p in g.players])
    while not g.game_over:
        g.begin_round()
        actions = {}
        for i in g.alive_indices():
            tick = perf_counter()
            actions[i] = policies[i](g, i)
            if i == seat:
                times.append((perf_counter()-tick)*1000)
        if trace and (g.round_no-1) % trace == 0:
            print(g.round_no, " ".join(
                f"{p.piece}{actions.get(p.index) or '-'} {g.land_count(p.index)}/{g.temp_count(p.index)} "
                f"p{len(p.ai_plan or []) - p.ai_plan_index}" for p in g.players))
        g.resolve_round(actions)
    lands = [g.land_count(i) for i in range(n)]
    status = "L" if seat not in g.winners else "W" if len(g.winners) == 1 else "T"
    diff = lands[seat] - max(lands[:seat]+lands[seat+1:])
    return status, n, b, limit, seed, seat, g.round_no, lands, diff, sum(times), len(times), max(times)


def report(rows, verbose):
    groups = {}
    for row in rows:
        status, n, b, limit, seed, seat, rounds, lands, diff, *_ = row
        if verbose or status != "W":
            print(status, n, b, limit, seed, seat, rounds, lands, flush=True)
        groups.setdefault(n, []).append(row)
    for key, games in groups.items():
        counts = [sum(r[0] == k for r in games) for k in "WTL"]
        mean = statistics.mean(r[8] for r in games)
        ms = sum(r[9] for r in games)/sum(r[10] for r in games)
        print(f"{key}P W/T/L {counts} mean_diff={mean:.1f} ms={ms:.3f} max={max(r[11] for r in games):.2f}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", default="live")
    parser.add_argument("--opponent", default="astra_v1")
    parser.add_argument("--players", type=int, nargs="+", default=[2])
    parser.add_argument("--boards", type=int, nargs="+")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--seeds", type=int, default=4)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--trace", type=int, default=0)
    parser.add_argument("--seat", type=int)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--validation", action="store_true",
                        help="所有合法边长各取三个独立布局，轮换全部座位，默认共 297 局")
    args = parser.parse_args()
    if args.workers < 1 or args.seeds < 1 or args.trace < 0:
        parser.error("进程数和种子数量必须为正，回放间隔不得为负数")
    if args.validation and (args.boards or args.seat is not None or args.limit is not None):
        parser.error("完整验证会自动选择全部边长、座位和各自的最小回合上限")
    cases = []
    for n in ([2, 3, 4] if args.validation else args.players):
        if n not in (2, 3, 4) or (args.seat is not None and not 0 <= args.seat < n):
            parser.error("人数须为 2～4，座位下标从 0 开始且必须小于人数")
        lo = 30 if n == 2 else 40
        boards = range(lo, lo+11) if args.validation else args.boards or [lo, lo+10]
        for b in boards:
            if not lo <= b <= lo+10:
                parser.error(f"{n} 人局的边长须在 {lo}～{lo+10} 之间")
            if args.limit is not None and (args.limit % 100 or not 10*b <= args.limit <= 1000):
                parser.error("回合上限须为 100 的整数倍，至少为边长的十倍且不超过 1000")
            start = n*10000 + b*100 if args.validation else args.start
            for seed in range(start, start+(3 if args.validation else args.seeds)):
                for seat in range(n) if args.seat is None else [args.seat]:
                    cases.append((args.candidate, args.opponent, n, b, args.limit or ((b+9)//10)*100,
                                  seed, seat, args.trace))
    if args.workers == 1:
        report(map(play, cases), args.verbose)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            report(pool.map(play, cases), args.verbose)
