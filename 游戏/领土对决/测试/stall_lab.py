"""按出生点换座。比较旧版和现版的胜负、重复局面与连续不变的棋盘。"""
import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
import csv
from itertools import combinations
from pathlib import Path
import random
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"代码"))
from territory_engine import TerritoryGame, DIRECTIONS, AI_MODE_NAMES
import astra_v6

MODES = tuple(AI_MODE_NAMES)
FIELDS = "version roster size limit seed caps result turns scores period first last span frozen".split()


class Cycles:
    """只有全部棋子、逐格归属、标记类型及行动顺序完全相同时才算重复。"""
    def __init__(self, horizon=12):
        self.history = deque(maxlen=horizon)
        self.runs = [0]*(horizon+1)
        self.longest = (0,0,0,0)
        self.frozen = self.same = 0

    def observe(self, g):
        now = tuple(p.piece for p in g.players)
        board = g.board
        if self.history and board == self.history[-1][1]:
            self.same += 1
            self.frozen = max(self.frozen, self.same)
            snapshot = self.history[-1][1]
        else:
            self.same = 0
            snapshot = board.copy()
        for period in range(2, len(self.history)+1, 2):
            positions, old = self.history[-period]
            if positions != now or old != snapshot:
                self.runs[period] = 0
                continue
            self.runs[period] += 1
            span = period+self.runs[period]
            if span >= 3*period and span > self.longest[0]:
                self.longest = span,period,g.round_no-span+1,g.round_no
        self.history.append((now, snapshot))


def simulate(g, version, seed):
    tracker = Cycles()
    tracker.observe(g)
    roster = '/'.join(p.ai_mode or 'human' for p in g.players)
    caps = '/'.join('%d-%d'%p.capital for p in g.players)
    while not g.game_over:
        g.begin_round()
        acts = {i: astra_v6.choose_astra_action(g,i,DIRECTIONS) if version[i]=='6'
                else g.choose_ai_action(i) for i in g.alive_indices()}
        g.resolve_round(acts)
        tracker.observe(g)
    span,period,first,last = tracker.longest
    scores = '/'.join(str(g.land_count(i)) for i in range(g.r))
    winner = g.winners[0]+1 if len(g.winners)==1 else 0
    return version,roster,g.b,g.t,seed,caps,winner,g.round_no,scores,period,first,last,span,tracker.frozen


def run(case):
    modes, b, turns, seed, version = case
    seats = [dict(kind="ai",ai_mode=m) for m in modes]
    return simulate(TerritoryGame(b, turns, seats, random.Random(seed)),version,seed)


def cases(a):
    n = a.players
    for j,b in enumerate(a.boards or ([30,35,40] if n==2 else [40,45,50])):
        for k in range(a.seeds):
            seed = a.start+j*a.seeds+k
            rng = random.Random(seed)
            modes = list(MODES)
            rng.shuffle(modes)
            if a.vs:
                sets = [(m,)+(tuple([rival]) if n==2 else tuple(rng.sample(list(a.opponents or MODES),n-1)))
                        for m in MODES for rival in (a.opponents if a.opponents and n==2 else (m,))]
            elif n==2:
                sets = list(combinations(MODES,2))
            else:
                sets = [modes[i:i+n] for i in range(0,len(modes),n)]
            for table in sets:
                for s in range(n):
                    roster = tuple(table[s:])+tuple(table[:s])
                    version = (a.version+'6'*(n-1)) if a.vs else a.version*n
                    if a.vs and s:
                        version = version[s:]+version[:s]
                    yield roster,b,a.limit or (b+9)//10*100,seed,version


def report(rows):
    counts = defaultdict(Counter)
    for r in rows:
        for i,m in enumerate(r[1].split('/')):
            if '7' in r[0] and r[0][i]!='7':
                continue
            c = counts[m]
            c['games']+=1
            c['wins']+=r[6]==i+1
            c['ties']+=not r[6]
            c['long']+=r[12]>=30
            c['max']=max(c['max'],r[12])
    print('games',len(rows),'cycles>=30',sum(r[12]>=30 for r in rows),
          'max',max(r[12] for r in rows),'board_static_max',max(r[13] for r in rows))
    for m in MODES:
        c=counts[m]
        print(m,c['wins'],c['ties'],c['games']-c['wins']-c['ties'],c['long'],c['max'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version',choices=['6','7'],default='7')
    p.add_argument('--vs',action='store_true',help='同一类型新版对旧版，按座位轮换')
    p.add_argument('--opponents',nargs='+',choices=MODES,help='搭配 --vs 改用指定的冻结对手组')
    p.add_argument('--players',type=int,choices=[2,3,4],default=2)
    p.add_argument('--start',type=int,default=41000)
    p.add_argument('--seeds',type=int,default=1)
    p.add_argument('--limit',type=int)
    p.add_argument('--boards',nargs='+',type=int)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    a=p.parse_args()
    jobs=list(cases(a))
    results=[]
    start=time.perf_counter()
    with a.output.open('w',encoding='utf-8-sig',newline='') as f, ProcessPoolExecutor(a.workers) as pool:
        writer=csv.writer(f)
        writer.writerow(FIELDS)
        for row in pool.map(run,jobs,chunksize=2):
            writer.writerow(row)
            results.append(row)
            if len(results)%24==0:
                print(len(results),len(jobs),round(time.perf_counter()-start,1),flush=True)
                f.flush()
    report(results)
    print('elapsed',round(time.perf_counter()-start,1))
