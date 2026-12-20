"""从已保存的真人对局中独立复现每次封口，不将录像内容提供给 AI。"""
import argparse
from collections import Counter
from pathlib import Path
from benchmark_astra import TerritoryGame, DIRECTIONS
from territory_replay import Replay, recordings
import astra_v5


def transform(cell, n, orient):
    if not cell:
        return None
    x,y = cell
    if orient & 1:
        x=n+1-x
    if orient & 2:
        y=n+1-y
    return (y,x) if orient & 4 else (x,y)


def rotate(action, orient):
    if not action or action==".":
        return None
    if orient & 1:
        action=action.translate(str.maketrans("LR","RL"))
    if orient & 2:
        action=action.translate(str.maketrans("UD","DU"))
    if orient & 4:
        action=action.translate(str.maketrans("UDLR","RLDU"))
    return action


def events(clip, seat):
    g=clip.seek(0).clone()
    for t in range(1,clip.rounds+1):
        i=(t-1)*clip.n
        act={k:a for k,a in enumerate(clip.moves[i:i+clip.n]) if a!="."}
        p=g.players[seat]
        if not p.alive:
            break
        pos=p.piece
        dx,dy=DIRECTIONS.get(act.get(seat),(0,0))
        before=dict(g.board)
        g.begin_round()
        g.resolve_round(act)
        if p.piece!=p.capital or p.piece==(pos[0]+dx,pos[1]+dy):
            continue
        loss=sum(owner==seat and g.board.get(c)==(1-seat,"all") for c,(owner,_) in before.items())
        if loss>=3:
            yield t,loss


def scenario(clip, seat, turn, window, orient):
    start=max(0,turn-window)
    g=clip.seek(start).clone()
    # 冷启动：两个版本均只看局面，不继承旧路线。
    for p in g.players:
        p.capital=transform(p.capital,g.b,orient)
        p.piece=transform(p.piece,g.b,orient)
    g.board={transform(c,g.b,orient):d for c,d in g.board.items()}
    other=1-seat
    actions=[rotate(clip.moves[j*2+other],orient) for j in range(start,turn)]
    return g,actions


def run(g, inputs, seat, old=False):
    p=g.players[seat]
    returns=0
    path=[]
    for cmd in inputs:
        if g.game_over:
            break
        g.begin_round()
        a=astra_v5.choose_astra_action(g,seat,DIRECTIONS) if old else g.choose_ai_action(seat)
        pos=p.piece
        dx,dy=DIRECTIONS.get(a,(0,0))
        path.append(a or ".")
        g.resolve_round({seat:a,1-seat:cmd})
        if p.piece==p.capital and p.piece!=(pos[0]+dx,pos[1]+dy):
            returns+=1
    return (returns, g.land_count(seat)-g.land_count(1-seat), "".join(path))


def check(clip,seat,window,verbose,follow=0):
    if clip.n!=2:
        raise ValueError("仅支持双人局")
    stats=Counter()
    for turn,loss in events(clip,seat):
        tail=min(follow,clip.rounds-turn)
        count=Counter()
        for orient in range(8):
            g,acts=scenario(clip,seat,turn+tail,window+tail,orient)
            a=run(g.clone(),acts,seat,True)
            b=run(g,acts,seat)
            count.update(n=1,old_recall=int(a[0]>0),live_recall=int(b[0]>0),
                         better=int(b[1]>a[1]),worse=int(b[1]<a[1]),change=b[1]-a[1])
            if orient==0 and verbose:
                print('turn',turn,'lost',loss,'old',a,'live',b,flush=True)
        if verbose:
            print('orientations',dict(count))
        stats.update(count)
    print('window',window,'follow',follow,dict(stats),flush=True)
    return stats


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file",nargs="?",type=Path)
    parser.add_argument("--seat",type=int,default=2,choices=(1,2))
    parser.add_argument("--windows",type=int,nargs="+",default=[3,5,8])
    parser.add_argument("--follow",type=int,default=0,help="封口回合后继续跟踪几步")
    parser.add_argument("--verbose",action="store_true")
    args=parser.parse_args()
    if min(args.windows)<1 or args.follow<0:
        parser.error("回溯窗口须为正，跟踪回合数不能为负")
    paths=[args.file] if args.file else recordings()
    if not paths:
        parser.error("无录像")
    r=Replay.load(paths[0])
    r.seek(r.rounds)
    for k in args.windows:
        check(r,args.seat-1,k,args.verbose,args.follow)
