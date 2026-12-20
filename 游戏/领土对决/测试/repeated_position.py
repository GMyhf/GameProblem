"""在记录下来的同一盘面换掉落后方。双方根据变化后的棋盘重新行动。"""
import argparse
import csv
from pathlib import Path

from stall_lab import Cycles, MODES, DIRECTIONS, astra_v6
from enclosure_check import transform
from territory_replay import Replay


def inspect(clip):
    tracker = Cycles()
    for turn in range(clip.rounds+1):
        tracker.observe(clip.seek(turn))
    return tracker.longest


def branch(original,mode,orient,seat,limit):
    game=original.clone()
    def point(c):
        return transform(c,game.b,orient)
    game.board={point(c):v for c,v in game.board.items()}
    for i,p in enumerate(game.players):
        p.capital,p.piece=point(p.capital),point(p.piece)
        p.kind="ai"
        if i==seat:
            p.ai_mode=mode
        elif not p.ai_mode:
            raise ValueError("须选择对手为 AI 的录像")
    original_board=game.board.copy()
    start=game.round_no
    tracker=Cycles()
    tracker.observe(game)
    initial=game.land_count(seat)-game.temp_count(seat)
    bank=0
    changed=0
    while game.round_no-start<limit and not game.game_over:
        game.begin_round()
        actions={i:game.choose_ai_action(i) if i==seat else astra_v6.choose_astra_action(game,i,DIRECTIONS)
                 for i in game.alive_indices()}
        game.resolve_round(actions)
        tracker.observe(game)
        if not changed and game.board!=original_board:
            changed=game.round_no-start
        if not bank and game.land_count(seat)-game.temp_count(seat)>initial:
            bank=game.round_no-start
    result=("W" if game.winners==[seat] else "L" if seat not in game.winners else "T") if game.game_over else "-"
    return mode,orient,changed,bank,tracker.longest[0],game.round_no-start,result,game.land_count(seat),game.land_count(1-seat)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("path",type=Path)
    p.add_argument("--seat",type=int,choices=(1,2),default=1)
    p.add_argument("--turn",type=int)
    p.add_argument("--limit",type=int,default=60)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    clip=Replay.load(a.path)
    if clip.n!=2:
        p.error("需要双人录像")
    span,period,first,last=inspect(clip)
    print("cycle",span,period,first,last,flush=True)
    origin=clip.seek(a.turn if a.turn is not None else first+period).clone()
    all_rows=[]
    for mode in MODES:
        rows=[branch(origin,mode,o,a.seat-1,a.limit) for o in range(8)]
        all_rows+=rows
        print(mode,"changed",sum(r[2]>0 for r in rows),"banked",sum(r[3]>0 for r in rows),
              "cycle",max(r[4] for r in rows),"won",sum(r[6]=="W" for r in rows),flush=True)
    if a.output:
        with a.output.open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f)
            writer.writerow("mode orientation changed bank span turns result mine rival".split())
            writer.writerows(all_rows)
