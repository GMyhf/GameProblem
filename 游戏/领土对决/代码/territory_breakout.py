"""落后或平分时的破局规划。只在短周期重复、局部受困时调用。"""
from collections import deque

if __package__:
    from .territory_board import geometry, filled
    from .territory_encirclement import cross, step_distance as dist
else:
    from territory_board import geometry, filled
    from territory_encirclement import cross, step_distance as dist


# 走出己方边界后的最长步数，向敌城推进的权重，夺取对方领地的额外收益。
# 随机型沿用当前选中的风格，正在执行的破局路线不随抽签改变。
FLANKS = {
    "normal":   (12, .12, 1.0),
    "counter":  (10, .04, 1.7),
    "advance":  (11, .30, 1.0),
    "press":    (10, .24, 1.4),
    "blockade": ( 9, .34, 1.2),
    "steady":   ( 7, .04,  .6),
    "expand":   (16, .00,  .5),
    "hunt":     ( 9, .10, 1.5),
    "rush":     (12, .38, 1.3),
    "guard":    ( 8, .00,  .8),
    "ambush":   (13, .16, 1.0),
}


def side_route(game, me, enemies, owned, remaining, deficit):
    """比较可达边界上的短圈。每条路按真正的首次封口、净得分及被截风险计价。"""
    b, pos = game.b, me.piece
    limit, push, steal = FLANKS[me.stance]
    goal = min(enemies, key=lambda e:dist(pos, e.capital)).capital
    targets = [e.piece for e in enemies]
    bits, board, border = geometry(b)
    own = sum(bits[c] for c in owned)
    others = sum(bits[c] for c in game.board if c not in owned)
    castles = sum(bits[e.capital] for e in enemies)
    # 同一座位再次遇阻就换出口，避免每次按同样的枚举顺序选中原路。
    recent = {s[0] for s in me.recent[-8:]}
    budget = min(remaining, 10 + min(6, me.attempts*2))
    paths = {pos: ()}
    queue = deque([pos])
    exits = []
    while queue:
        start = queue.popleft()
        walk = paths[start]
        for out in cross(b,start):
            if out in owned:
                if out not in paths and len(walk)+1<budget:
                    paths[out] = walk+(out,)
                    queue.append(out)
                continue
            gap = min(dist(out,t) for t in targets)
            merit = min(gap,8) - .65*len(walk) - 6*(out==me.last_exit) - 3*(out in recent)
            exits.append((merit, start, out, gap))
    exits.sort(reverse=True)
    best, choice = -float("inf"), None
    # 先保留安全出口，也考虑离脚下最近的出口，限制单步计算量。
    for _,start,out,gap in exits[:12]:
        walk = paths[start]
        length = min(limit,remaining-len(walk))
        dx,dy = out[0]-start[0],out[1]-start[1]
        routes = {(out,start)} if length>=2 else {(out,)}
        for depth,width in ((1,1),(1,3),(2,2),(2,4),(3,3),(3,5),(4,4),(4,6),(5,5)):
            if depth+1>length:
                continue
            for sign in (-1,1):
                sx,sy = sign*dy,sign*dx
                x,y=start
                route=[]
                for vx,vy,n in ((dx,dy,depth),(sx,sy,width),(-dx,-dy,depth),(-sx,-sy,width)):
                    for _ in range(n):
                        x,y=x+vx,y+vy
                        if (x,y) not in bits:
                            break
                        route.append((x,y))
                        if (x,y) in owned or len(route)>=length:
                            break
                    if (x,y) in owned or (x,y) not in bits or len(route)>=length:
                        break
                if len(route)>1 and route[-1] in owned:
                    routes.add(tuple(route))
        for route in sorted(routes):
            cost = len(walk)+len(route)
            segment = route[:-1] if route[-1] in owned else route
            wall = own | sum(bits[c] for c in segment)
            gain = (filled(wall,board,border,b+1) if route[-1] in owned else wall) & ~own
            reward = gain.bit_count()+steal*(gain&others).bit_count()
            if gain&castles and route[-1] in owned:
                reward += b*2
            clearance = min(dist(c,t) for c in segment for t in targets)
            # 形势越急，越应当容忍风险。走到出口前对手也可以移动。
            margin = clearance - len(walk)*.45
            need = (.56 if deficit>remaining else .77)*len(route)
            risk = .10 + .90*max(0,min(1,margin/need))**2
            advance = dist(pos,goal) - dist(route[-1],goal)
            if me.stance=="guard":
                advance = dist(pos,me.capital) - dist(route[-1],me.capital)
                weight = .23
            else:
                weight = push
            value = (reward*risk + weight*advance + .15*min(gap,6))/(cost+2)
            if (walk or route)[0] in recent:
                value *= .8
            if out==me.last_exit:
                value -= 1
            if gap<=1:
                value -= 2
            if value>best:
                best,choice=value,(walk+route,out)
    if choice:
        path,me.last_exit=choice
        return (pos,)+path
    return ()


def breakout_step(game, me, enemies, owned, trail, danger, home, remaining, lead, trigger):
    """只在确实有危险时提前收线。无收益的近身追逐不能反复取消换路。"""
    pos=me.piece
    if me.detour and (me.detour[0]!=pos or len(me.detour)<2
                      or me.detour[-1] not in owned and len(me.detour)>2):
        me.detour=()
    if trigger and not me.detour:
        me.attempts+=1
        if trail:
            # 先把脚下的线兑现，避免半途弃线或走进旧路线。
            route=[pos]
            while route[-1]!=home:
                route.append(min(cross(game.b,route[-1]),key=lambda c:dist(c,home)))
            me.detour=tuple(route)
        else:
            me.detour=side_route(game,me,enemies,owned,remaining,-lead)
        me.recent=()
    if not me.detour:
        return None
    nxt=me.detour[1]
    if trail and danger<=len(me.detour)-1 and dist(pos,home)<len(me.detour)-1:
        me.detour=()
        return min(cross(game.b,pos),key=lambda c:dist(c,home))
    if nxt not in owned and any(dist(nxt,e.piece)<=1 for e in enemies):
        if trail:
            me.detour=()
            return min(cross(game.b,pos),key=lambda c:dist(c,home))
    me.detour=me.detour[1:] if len(me.detour)>2 else ()
    return nxt


def finish_step(game, me, enemies, owned, trail, leader, remaining):
    """终局临时地也计分。比较直接得分、抢领先者土地与一至三步内的封口。"""
    bits, board, border = geometry(game.b)
    walls = sum(bits[c] for c in owned) | sum(bits[c] for c in trail)
    rivals = sum(bits[c] for c,v in game.board.items() if v[0]==leader.index)
    kings = sum(bits[e.capital] for e in enemies)
    best = 0
    choice = None
    wave = [(me.piece,0,None)]
    for depth in range(1,min(remaining,3)+1):
        nxt = []
        for pos,extra,first in wave:
            for c in cross(game.b,pos):
                bit = bits[c]
                if bit & extra:
                    continue
                start = first or c
                if c in owned:
                    if trail or extra:
                        gain = filled(walls|extra,board,border,game.b+1) & ~walls
                    else:
                        # 从自家格赶去前线时，别在己方地界原地折返。
                        if c!=me.piece:
                            nxt.append((c,extra,start))
                        continue
                else:
                    if any(dist(e.piece,c)<=1 for e in enemies):
                        continue
                    gain = extra | (bit & ~walls)
                    nxt.append((c,gain,start))
                score = gain.bit_count() + (gain&rivals).bit_count()
                if c in owned and gain&kings:
                    score += game.b**2
                value = score/(depth+.6)
                if value>best:
                    best,choice=value,start
        wave=nxt
    return choice
