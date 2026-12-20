"""轮换座位的对照实验。v5:模式 表示更新前完全冻结的策略。使用正式引擎，不生成游戏录像。"""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from collections import Counter
from itertools import groupby, combinations
import argparse
import csv
import random
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"代码"))
from territory_engine import TerritoryGame, DIRECTIONS, AI_MODE_NAMES
import astra_v5

OLD = ("normal","advance","press","blockade","steady","expand","hunt","rush","guard","ambush","random")
RIVALS = ("normal","advance","press","hunt","rush","guard","ambush","expand")


def play(case):
    name, rivals, b, t, seed, seat = case
    roster = list(rivals)
    roster.insert(seat,name)
    seats = [dict(kind="ai",ai_mode=m.split(":")[-1]) for m in roster]
    g = TerritoryGame(b,t,seats,random.Random(seed))
    modes = [astra_v5.choose_astra_action if m.startswith("v5:") else None for m in roster]
    edge = g.r==2 and any(abs(g.players[0].capital[j]-g.players[1].capital[j])<=4 for j in (0,1))
    while not g.game_over:
        g.begin_round()
        acts = {i: modes[i](g,i,DIRECTIONS) if modes[i] else g.choose_ai_action(i)
                for i in g.alive_indices()}
        g.resolve_round(acts)
    lands = [g.land_count(i) for i in range(g.r)]
    diff = lands[seat]-max(lands[:seat]+lands[seat+1:])
    status = "L" if seat not in g.winners else "T" if len(g.winners)>1 else "W"
    return (name, "/".join(rivals) if g.r==2 else f"mixed{g.r}",b,t,seed,seat+1,
            "/".join(roster),int(edge),status,diff,g.round_no,int(not g.players[seat].alive),*lands)


def cases(args):
    boards = args.boards or ([30,35,40] if args.players==2 else [40,45,50])
    if args.round_robin:
        # 每个无序对只赛一次系列。两种视角共享同一批实战，避免重复计数。
        for a,bmode in combinations(AI_MODE_NAMES,2):
            for j,b in enumerate(boards):
                for i in range(args.seeds):
                    for seat in (0,1):
                        yield a,(bmode,),b,args.limit or ((b+9)//10)*100,args.start+j*args.seeds+i,seat
        return
    for candidate in args.candidates:
        for opp in (args.opponents if args.players==2 else ("mixed",)):
            for j,b in enumerate(boards):
                for i in range(args.seeds):
                    seed = args.start+j*args.seeds+i
                    rng = random.Random(seed*100+b)
                    rivals = (opp,) if args.players==2 else tuple(rng.sample(args.opponents,args.players-1))
                    for seat in range(args.players):
                        yield candidate,rivals,b,args.limit or ((b+9)//10)*100,seed,seat


def report(rows, outfile):
    output = outfile.open("w",encoding="utf-8-sig",newline="") if outfile else None
    try:
        if output:
            writer = csv.writer(output)
            writer.writerow("候选 对手 边长 回合上限 种子 座位 阵容 同边 结果 分差 结束回合 阵亡 一 二 三 四".split())
        for pair, group in groupby(rows,key=lambda row:row[:2]):
            batch = list(group)
            if output:
                writer.writerows([list(r)+[""]*(16-len(r)) for r in batch])
                output.flush()
            c = Counter(r[8] for r in batch)
            print(*pair,c['W'],c['T'],c['L'],"edge",sum(r[7] and r[8]=='W' for r in batch),
                  sum(r[7] for r in batch),"dead",sum(r[11] for r in batch),
                  "diff",round(sum(r[9] for r in batch)/len(batch),1),flush=True)
    finally:
        if output:
            output.close()


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidates",nargs="+",default=["normal"])
    p.add_argument("--opponents",nargs="+",default=["v5:"+o for o in RIVALS])
    p.add_argument("--boards",type=int,nargs="+")
    p.add_argument("--start",type=int,default=10000)
    p.add_argument("--seeds",type=int,default=3)
    p.add_argument("--limit",type=int)
    p.add_argument("--players",type=int,choices=(2,3,4),default=2)
    p.add_argument("--round-robin",action="store_true",help="当前全部 AI 两两换座")
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    if args.round_robin and args.players!=2:
        p.error("循环赛只支持双人")
    start=time.perf_counter()
    with ProcessPoolExecutor(args.workers) as pool:
        report(pool.map(play,cases(args),chunksize=2),args.output)
    print('elapsed',round(time.perf_counter()-start,1),flush=True)
