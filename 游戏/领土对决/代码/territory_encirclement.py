"""沿现有领土补缺口、预判被包围的风险。只检查本回合已经公开的棋盘。"""
from functools import lru_cache

if __package__:
    from .territory_board import geometry, filled
else:
    from territory_board import geometry, filled


def around(mask, stride):
    return (mask << 1) | (mask >> 1) | (mask << stride) | (mask >> stride)


def step_distance(a, b):
    return abs(a[0]-b[0])+abs(a[1]-b[1])


@lru_cache(maxsize=8192)
def cross(b, cell):
    return tuple((x,y) for x,y in ((cell[0]+1,cell[1]),(cell[0]-1,cell[1]),
                                   (cell[0],cell[1]+1),(cell[0],cell[1]-1))
                 if 1 <= x <= b and 1 <= y <= b)


def exit_step(b, pos, enemy, mine, wall, risk, bits, board, border, stride):
    """从外部空地反向扩散，走向最薄的敌墙。踩掉一格也能让整个区域重连。"""
    outside = board & ~risk
    if not outside:
        return None
    goals = around(outside, stride) & wall
    if not goals:
        return None
    reach = goals
    nearby = cross(b, pos)
    for _ in range(b*2):
        options = [c for c in nearby if bits[c] & reach]
        if options:
            # 最短路中优先凿开敌方格，避开对手下一步能直接触及的位置。
            return max(options, key=lambda c: (step_distance(c,enemy)>1,
                                                bool(wall & bits[c]),bool(mine & bits[c]),
                                                -step_distance(c,enemy)))
        reach |= around(reach,stride) & board
    return None


def predict_trap(b, pos, enemy, mine, wall, depth, threshold):
    """先用整片可达范围排除空旷区域，再逐条检查实际能连续走出的封口。"""
    bits,board,border = geometry(b)
    stride = b+1
    here = bits[pos]
    wave = bits[enemy]
    for _ in range(depth):
        wave = (wave | around(wave,stride)) & board
    envelope = filled(wall|wave,board,border,stride)
    if not here & envelope or (mine & envelope).bit_count() < threshold:
        return None
    current = filled(wall,board,border,stride)
    if here & current and (mine & current).bit_count() >= threshold:
        return exit_step(b,pos,enemy,mine,wall,current,bits,board,border,stride), 0
    if not (envelope & mine & ~wave) and not (here & current):
        return None
    frontier = [(enemy,wall)]
    for d in range(1,depth+1):
        found = None
        next_layer = []
        for start,base in frontier:
            for c in cross(b,start):
                bit = bits[c]
                if bit & (base|here):
                    continue
                test = base|bit
                # 封口至少还要挨着另一段边界，斜角相接也可能隔断四邻接通道。
                if d < depth:
                    next_layer.append((c,test))
                ring = around(bit,stride)
                if not (base & (ring | (ring << 1) | (ring >> 1)) & ~bits[start]):
                    continue
                region = filled(test,board,border,stride)
                if not region & here:
                    continue
                loss = (mine & (region & ~test)).bit_count()
                if loss >= threshold and (not found or loss > found[0]):
                    found = loss,test,region
        if found:
            return exit_step(b,pos,enemy,mine,found[1],found[2],bits,board,border,stride),d
        frontier = next_layer
    return None


def squeeze(b, pos, own, wall, rival_mask, critical, targets, depth, threshold, remaining, risk):
    """用一至数步补齐边界。先按整片可达区筛选，再按真实路径和回程计时。"""
    bits,board,border = geometry(b)
    stride = b+1
    wave = bits[pos]
    for _ in range(depth):
        wave = (wave | around(wave,stride)) & board
    possible = filled(wall|wave,board,border,stride) & ~(wall|wave)
    already = filled(wall,board,border,stride) & ~wall
    if not ((already|possible) & rival_mask):
        return None
    best = None
    frontier = [(pos,wall,None)]
    for n in range(depth+1):
        next_layer = []
        for start,base,first in frontier:
            pocket = (filled(base,board,border,stride) & ~base) if n else already
            loot = pocket & rival_mask
            if loot and (loot & critical or loot.bit_count() >= threshold):
                home = min(own,key=lambda c:step_distance(c,start))
                back = step_distance(start,home)
                cost = n+back
                if 0 < cost <= min(remaining,risk):
                    # 当对方能先碰到新临时线时，放弃尚未成立的围捕。
                    chosen = first or min(cross(b,start),key=lambda c:step_distance(c,home))
                    if n==0 or min(step_distance(e,chosen) for e in targets)>=cost:
                        value = (pocket.bit_count()+loot.bit_count()
                                 + 18*(loot&critical).bit_count())/cost
                        if best is None or value>best[0]:
                            best = value,chosen
            if n < depth:
                for c in cross(b,start):
                    if not (bits[c]&base):
                        next_layer.append((c,base|bits[c],first or c))
        if best and n==0:
            break
        frontier = next_layer
    return best[1] if best else None


def local_tactics(game, me, enemies, lands, trails, danger, remaining, style,
                  horizon=2, minimum=3, attack=2):
    """评估敌方短线围捕和我方补缺口机会，不读取对方的未执行动作。"""
    b = game.b
    pos = me.piece
    own = lands[me.index]
    if not own:
        return None
    close = [p for p in enemies if step_distance(pos,p.piece) <= 14
             or any(step_distance(pos,c)<=5 for c in trails[p.index])]
    if not close:
        return None
    bits, board, border = geometry(b)
    mine = sum(bits[c] for c in own) | sum(bits[c] for c in trails[me.index])
    others = 0
    critical = 0
    threats = []
    for e in close:
        line = trails[e.index]
        wall = sum(bits[c] for c in lands[e.index]) | sum(bits[c] for c in line)
        others |= wall
        critical |= bits[e.piece] | bits[e.capital]
        if len(lands[e.index]) < 8 or not horizon:
            continue
        trap = predict_trap(b,pos,e.piece,mine,wall,horizon,minimum)
        if not trap or trap[0] is None:
            continue
        step, delay = trap
        # 缺口一旦打通，对手再靠近就先把开口转成正式地。仍被围住时不能盲目收线。
        if delay and trails[me.index] and step_distance(pos,e.piece)<=2:
            banks=[c for c in cross(b,pos) if c in own]
            if banks:
                step=max(banks,key=lambda c:step_distance(c,e.piece))
        if line:
            cut = min(line,key=lambda c:step_distance(pos,c))
            reach = step_distance(pos,cut)
            bank = min((step_distance(e.piece,c) for c in lands[e.index]),default=100)
            before = (me.index < e.index) == ((game.round_no+reach-1)%2==1)
            if reach == 1 or (reach <= bank-1+int(before) and reach < danger):
                step = min(cross(b,pos),key=lambda c:(step_distance(c,cut),c not in own))
        threats.append((delay,step))
    if threats:
        return min(threats)[1]
    if attack and len(own)>=8 and (trails[me.index] or any(c not in own for c in cross(b,pos))):
        return squeeze(b,pos,own,mine,others,critical,[e.piece for e in enemies],
                       attack,3,remaining,danger)
    return None


def bridge_route(game, me, enemies, owned, remaining, parent, anchors, aggressive=False):
    """已有边界形成凹口时，从一端连到另一端，只走直线或拐一次弯。

    考虑圈内的敌方棋子、被夺领土和到起点的时间，不要求补出的图形为矩形。
    返回走到起点的路线及其后的实际封口路径。
    """
    b=game.b
    bits,board,border=geometry(b)
    stride=b+1
    own=sum(bits[c] for c in owned)
    other=sum(bits[c] for c,(owner,_) in game.board.items() if owner!=me.index)
    pieces=sum(bits[e.piece] for e in enemies)
    kings=sum(bits[e.capital] for e in enemies)
    best=0
    answer=None
    seen=set()
    cap=8 if aggressive else 6
    for anchor,exits in anchors.items():
        if step_distance(anchor,me.piece)>cap+2:
            continue
        walk=[]
        cur=anchor
        while parent[cur] is not None:
            walk.append(cur)
            cur=parent[cur]
        walk.reverse()
        length=min(cap,remaining-len(walk))
        if length<2:
            continue
        for dx,dy in exits:
            x,y=anchor
            run=[]
            added=0
            for j in range(1,length):
                x,y=x+dx,y+dy
                if (x,y) not in bits or (x,y) in owned:
                    break
                run.append((x,y))
                added |= bits[x,y]
                # 第一段端点朝左右试探，找到最近的返程格。直行也可能直接封口。
                for sx,sy in ((dx,dy),(dy,dx),(-dy,-dx)):
                    if (sx,sy)==(dx,dy) and (x+dx,y+dy) not in owned:
                        continue
                    v,w=x,y
                    mask=added
                    tail=[]
                    for _ in range(length-j):
                        v,w=v+sx,w+sy
                        if (v,w) not in bits:
                            break
                        tail.append((v,w))
                        if (v,w) in owned:
                            break
                        mask |= bits[v,w]
                    if (v,w) not in owned or mask in seen:
                        continue
                    seen.add(mask)
                    result=filled(own|mask,board,border,stride) & ~own
                    pocket=result & ~mask
                    if not (pocket & other or result & kings or
                            (aggressive and (mask & other).bit_count()>=3)):
                        continue
                    cost=len(run)+len(tail)
                    score=(result.bit_count()+(result&other).bit_count()+
                           12*(pocket&pieces).bit_count()+100*(result&kings).bit_count())
                    value=score/(cost+len(walk)+1)
                    if value<=best:
                        continue
                    path=run+tail
                    gap=min(step_distance(c,e.piece) for e in enemies for c in path[:-1])
                    if gap==0 or (gap==1 and cost>2):
                        continue
                    value*=min(1,(gap+1)/(cost+.35*len(walk)))
                    if value>best:
                        best=value
                        answer=walk+path,len(walk)
    return answer if best>=(.85 if aggressive else 1.5) else None
