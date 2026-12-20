"""混合型对手库、手动推进回归和新旧策略的同布局对照。
只跑引擎，绝不写入游戏录像。命令见自对弈说明.md。
"""
from concurrent.futures import ProcessPoolExecutor
import argparse
import importlib
from itertools import groupby
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "代码"))
from territory_engine import AI_MODE_NAMES, TerritoryGame, DIRECTIONS

STYLES = tuple(k for k in AI_MODE_NAMES if k != "normal")


def push_path(w, h, blocks, rotation=0):
    """逐块推进。复用上一块的边，在最后一个前沿格停留。"""
    route = "R"*w + "U"*h + "L"*w + "D"*h + "R"*w
    for j in range(1, blocks):
        route += "R"*w + ("U" if j%2 else "D")*h + "L"*w + "R"*w
    if rotation & 1:
        route = route.translate(str.maketrans("LR", "RL"))
    if rotation & 2:
        route = route.translate(str.maketrans("UD", "DU"))
    if rotation & 4:
        route = route.translate(str.maketrans("UDLR", "RLDU"))
    return route


def same_edge(game, seat, orientation):
    b = game.b
    game.board.clear()
    for i, player in enumerate(game.players):
        x, y = (b-3 if i == seat else 4), 4
        if orientation & 1:
            x = b+1-x
        if orientation & 2:
            y = b+1-y
        if orientation & 4:
            x, y = y, x
        player.capital = player.piece = x, y
        game.board[x,y] = i, "all"


def match(case):
    candidate, opponent, b, seed, seat, n, script, *limits = case
    def seat_for(mode):
        if mode == "script":
            return {"kind":"human"}
        return {"kind":"ai", "ai_mode":mode if mode in AI_MODE_NAMES else "normal"}
    if opponent == "mixed":
        # 每张地图固定一组不同打法，交换候选者的座位并保持其余座位相对顺序。
        lineup = random.Random(seed*100+b).sample(STYLES,n-1)
        lineup.insert(seat,candidate)
    else:
        lineup = [opponent]*n
        lineup[seat] = candidate
    limit = limits[0] if limits and limits[0] is not None else ((b+9)//10)*100
    g = TerritoryGame(b, limit, [seat_for(m) for m in lineup], random.Random(seed))
    moves = ""
    if script:
        same_edge(g, seat, seed)
        moves = push_path(*script, seed)
    old = {m: importlib.import_module(m).choose_astra_action for m in set(lineup)
           if m not in AI_MODE_NAMES and m != "script"}
    starts = [p.capital for p in g.players]
    adjacent = n == 2 and any(abs(starts[0][j]-starts[1][j]) <= 4 for j in (0,1))
    # 检测原来的双格僵持。只统计落后且双方占地不变的重复段。
    last, run, longest = [], 0, 0
    while not g.game_over:
        r = g.begin_round()
        actions = {}
        for i in g.alive_indices():
            mode = lineup[i]
            if mode == "script":
                actions[i] = moves[r-1] if r <= len(moves) else None
            elif mode in old:
                actions[i] = old[mode](g, i, DIRECTIONS)
            else:
                actions[i] = g.choose_ai_action(i)
        g.resolve_round(actions)
        if script:
            a, d = g.land_count(seat), g.land_count(1-seat)
            state = (g.players[seat].piece, a, d)
            run = run+1 if a < d and len(last)==2 and state==last[0] else 0
            last = last[-1:] + [state]
            longest = max(longest, run)
    scores = [g.land_count(i) for i in range(n)]
    status = "L" if seat not in g.winners else "W" if len(g.winners)==1 else "T"
    diff = scores[seat] - max(scores[:seat]+scores[seat+1:])
    return (opponent, status, b, seed, seat, n, diff, adjacent, longest, scores, g.round_no)


def cases(args):
    if args.suite == "press":
        for b, w, h, k in [(30,3,6,7), (30,3,4,7), (30,4,8,5), (35,5,6,5), (40,6,4,5)]:
            for orientation in range(8):
                for seat in (0,1):
                    yield args.candidate, "script", b, orientation, seat, 2, (w,h,k), args.limit
        return
    for opponent in (["mixed"] if args.suite == "mixed" else args.opponents or STYLES):
        boards = args.boards or ([30,35,40] if args.players==2 else [40,50])
        for j,b in enumerate(boards):
            start = args.start + (j*args.seeds if args.vary_seeds else 0)
            for seed in range(start, start+args.seeds):
                for seat in range(args.players):
                    yield args.candidate, opponent, b, seed, seat, args.players, None, args.limit


def report(rows, verbose):
    for opponent, group in groupby(rows, key=lambda r:r[0]):
        games = []
        for row in group:
            games.append(row)
            if verbose:
                print(*row, flush=True)
        w,t,l = [sum(r[1]==k for r in games) for k in "WTL"]
        same = [r for r in games if r[7]]
        print("SUMMARY",opponent,w,t,l,"avg",round(sum(r[6] for r in games)/len(games),1),
              "edge",sum(r[1]=="W" for r in same),len(same),
              "stall",max(r[8] for r in games),flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate", default="normal")
    p.add_argument("--suite", choices=["league","press","mixed"], default="league")
    p.add_argument("--opponents", nargs="+")
    p.add_argument("--boards", nargs="+", type=int)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--seeds", type=int, default=4)
    p.add_argument("--limit", type=int, help="固定回合上限，默认使用每张地图的最小合法上限")
    p.add_argument("--vary-seeds", action="store_true", help="每种地图大小使用不同的一组布局")
    p.add_argument("--players", type=int, choices=[2,3,4], default=2)
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--workers",type=int, default=1)
    args = p.parse_args()
    if args.workers > 1:
        with ProcessPoolExecutor(args.workers) as pool:
            report(pool.map(match,cases(args)),args.verbose)
    else:
        report(map(match,cases(args)),args.verbose)
