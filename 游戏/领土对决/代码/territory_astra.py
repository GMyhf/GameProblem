"""Astra 策略族。各风格只读取公开棋局及己方的决策记录。"""

from collections import deque
from dataclasses import dataclass

if __package__:
    from .territory_board import geometry, filled
    from .territory_encirclement import local_tactics, bridge_route
    from .territory_breakout import breakout_step, finish_step
else:
    from territory_board import geometry, filled
    from territory_encirclement import local_tactics, bridge_route
    from territory_breakout import breakout_step, finish_step


@dataclass(frozen=True)
class Policy:
    """根据场上存活人数选择，不依赖座位类型或对手的私有计划。"""

    safety: float  # 理想敌距占圈地步数的比例
    retreat: int   # 提前多少步寻找更安全的封口
    chase: int     # 按对手轨迹长度增加拦截半径的上限
    pressure: int  # 相对对手最短回程的追击余量
    travel: float  # 穿过己方领地到出发点的时间成本
    opening: float  # 开局第一条边占棋盘边长的软上限
    steal_bonus: float = .80  # 圈走对手一格相对于拿空地的额外收益


POLICIES = {
    # 双人对攻，三人偏好就近扩张，四人缩短起步以免多面受敌。
    2: Policy(.52, 4, 7, 0, 1, .2, .9),
    3: Policy(.50, 5, 8, -1, 1.65, .26, steal_bonus=.30),
    4: Policy(.52, 3, 8, 0, 1.1, .18),
}

# 专项对手也使用相同的封口、回城和胜负规则，区别在于路线及中断条件。
STYLES = {
    "counter": Policy(.57, 3, 8, 1, 1.4, .2, 1.6),
    "steady": Policy(.78, 6, 5, -2, 1.2, .16, .4),
    "expand": Policy(.35, 3, 5, -1, .75, 1, .65),
    "hunt": Policy(.42, 4, 20, 5, 1, .24),
    "rush": Policy(.34, 3, 12, 1, 1, .3, 1.1),
    "guard": Policy(.62, 6, 9, 0, 1.35, .2, .5),
    "ambush": Policy(.46, 4, 12, 0, .9, .25),
    "advance": Policy(.52, 4, 7, 0, 1, .2, .9),
    "press": Policy(.62, 2, 6, 0, 1, .18, 1.2),
    "blockade": Policy(.58, 4, 10, 1, 1, .22),
}

# 向前预判的步数、值得破围的最小损失、主动搜索封口的深度。
TACTICS = {
    "normal": (2,4,1), "counter": (2,2,3), "steady": (1,4,0),
    "advance": (1,4,1), "press": (1,4,1), "blockade": (2,5,1),
    "expand": (2,5,0), "hunt": (1,3,0), "guard": (2,3,2),
    "ambush": (1,4,0), "rush": (1,4,1),
}


def select_style(game, me, enemies):
    """随机型分段换打法，奇袭型等待对手离城；其余沿用本座位的风格。"""
    mode = me.ai_mode
    if mode == "random":
        if not me.stance or (game.round_no >= me.stance_until and not me.detour
                             and not game.temp_count(me.index)):
            me.stance_until = game.round_no + game.rng.randint(28, 64)
            mode = game.rng.choice([s for s in STYLES if s!=me.stance])
        else:
            return me.stance
    elif mode == "ambush":
        if game.round_no < me.stance_until:
            return me.stance
        if any(distance(e.piece, e.capital) >= game.b//3 for e in enemies):
            mode = "rush"
            me.stance_until = game.round_no + game.b//2
    if me.stance and mode != me.stance and not game.temp_count(me.index):
        divert_action(me, None)
    me.stance = mode
    return mode


def advance_path(game, me, target, owned, directions, remaining):
    """从最靠近敌城的己方边界向前修一小块。已占的上一条边可直接封口。"""
    b = game.b
    parent, anchors = frontier(me.piece, owned, directions.values(), b)
    if not anchors:
        return None
    goal = target.capital
    depth, width = {"normal": (6, 6), "press": (6, 6), "rush": (7, 4), "advance": (max(3, b//9), max(5, b//6)),
                    "counter": (4,7), "steady": (4,5), "hunt": (5,5),
                    "expand": (5,6), "guard": (4,6), "ambush": (6,5),
                    "blockade": (max(4, b//8), 4)}[me.stance]
    # 双人长局有充足时间累积前线宽度，缩短单次前伸，降低被截断的代价。
    long_duel = game.player_count == 2 and game.t >= 20*b
    if me.stance == "normal" and long_duel:
        depth, width = 4, 7
    # 交锋后按接敌距离改变地块比例。避免远程突进大圈被刚回城的对手切断。
    separation = distance(me.piece,target.piece)
    if me.stance == "press":
        depth,width = (3,6) if separation<=7 else (5,8)
        # 短局持续压制优先铺宽前沿，长局和临时切换的压制仍按接敌距离收缩。
        if me.ai_mode=="press" and game.player_count==2 and not long_duel:
            depth,width = 4,7
    elif me.stance == "guard":
        depth,width = (3,5) if distance(me.capital,target.piece)<b//3 else (4,7)
    elif me.stance == "expand" and len(owned)>1 and separation<=10:
        depth,width = 4,7
    elif (me.stance == "rush" and not long_duel and separation<=8
          and distance(me.piece,goal)>6):
        depth,width = 4,5
    if (me.stance in ("normal","expand") and len(owned) == 1
            and min(abs(goal[i]-me.capital[i]) for i in (0,1)) > 4):
        # 对角出生时双方远，先利用空窗铺底。对手靠近仍按临时线安全距离提前收口。
        depth = width = max(10, b//3)
    best = None
    for start, exits in anchors.items():
        walk = path_to(parent, start)
        for dx, dy in exits:
            forward = dx*(goal[0]-start[0]) + dy*(goal[1]-start[1])
            if forward <= 0:
                continue
            d = min(depth, forward)
            for sign in (-1, 1):
                sx, sy = dy*sign, dx*sign
                x, y = start
                path = []
                for vx, vy, length in ((dx, dy, d), (sx, sy, width), (-dx, -dy, d), (-sx, -sy, width)):
                    for _ in range(length):
                        x, y = x+vx, y+vy
                        if not (1 <= x <= b and 1 <= y <= b):
                            break
                        path.append((x, y))
                        if (x, y) in owned:
                            break
                    if (x, y) in owned or not (1 <= x <= b and 1 <= y <= b):
                        break
                if (x, y) not in owned or len(path) < 3 or len(walk)+len(path) > remaining:
                    continue
                closest = min(distance(c, goal) for c in path)
                exposed = min(distance(c, target.piece) for c in path)
                value = (forward - 2*closest - .65*len(walk) + min(5, exposed)
                         + .12*len(path) + 1.5*((x, y) != start))
                if me.stance == "normal":
                    # 尽量从脚下出发，封口后站在前沿，减少在己方领地内来回折返。
                    value -= (2.5*len(walk) if long_duel else 3*len(walk) + distance((x,y),goal))
                elif me.stance in ("advance","rush","blockade","hunt","ambush","expand","guard"):
                    value -= 2.5*len(walk) + distance((x,y),goal)
                else:
                    value -= 2.5*len(walk)
                if best is None or value > best[0]:
                    best = value, walk+path, len(walk)
    return best[1:] if best else None


def distance(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def path_to(parent, cell):
    path = []
    while parent[cell] is not None:
        path.append(cell)
        cell = parent[cell]
    return path[::-1]


def frontier(start, owned, steps, b):
    """在连通领地内找近端边界、远端拐角，保存到各起点的最短路。"""
    parent = {start: None}
    queue = deque([start])
    edges = []
    while queue:
        cell = queue.popleft()
        x, y = cell
        exits = []
        for dx, dy in steps:
            other = x + dx, y + dy
            if other in owned:
                if other not in parent:
                    parent[other] = cell
                    queue.append(other)
            elif 1 <= other[0] <= b and 1 <= other[1] <= b:
                exits.append((dx, dy))
        if exits:
            edges.append((cell, exits))
    corners = [edge for edge in edges if len(edge[1]) > 1]
    anchors = dict(edges[:2] + corners[:3])
    if edges:
        for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            cell, exits = max(edges, key=lambda e: dx * e[0][0] + dy * e[0][1])
            anchors[cell] = exits
    return parent, anchors


def pressure_path(game, me, target, owned, directions, remaining):
    """模仿逐块压制，沿同一条通道交替使用上一块的两端。"""
    b = game.b
    parent, _ = frontier(me.piece, owned, directions.values(), b)
    goal = target.capital
    # 以当下可达的最前沿为准，被打断或切掉地块后也能从新的前沿接续。
    front = min(parent, key=lambda c: distance(c, goal))
    axis = int(abs(goal[1]-front[1]) > abs(goal[0]-front[0]))
    forward = 1 if goal[axis] > front[axis] else -1
    dx, dy = (0, forward) if axis else (forward, 0)
    top = max(c[axis]*forward for c in parent)
    width, depth = 8, 5
    choices = []
    for start in parent:
        if start[axis]*forward < top-1:
            continue
        walk = path_to(parent, start)
        for side in (-1,1):
            sx, sy = side*dy, side*dx
            span = 0
            while span < width and (start[0]+sx*(span+1), start[1]+sy*(span+1)) in owned:
                span += 1
            # 已有相邻地块时，出门后只需绕三条边。首块才需走回起点。
            w = span if span >= 2 else width
            d = min(depth, max(1, (goal[axis]-start[axis])*forward))
            if len(walk)+2*d+2*w-min(w,span) > remaining:
                continue
            x,y = start
            path = []
            for vx,vy,length in ((dx,dy,d),(sx,sy,w),(-dx,-dy,d),(-sx,-sy,w)):
                for _ in range(length):
                    x,y = x+vx,y+vy
                    if not (1 <= x <= b and 1 <= y <= b) or (x,y) in owned:
                        break
                    path.append((x,y))
                if not (1 <= x <= b and 1 <= y <= b) or (x,y) in owned:
                    break
            if (x,y) not in owned or not path:
                continue
            path.append((x,y))
            closest = min(distance(c,goal) for c in path)
            danger = min(distance(c,target.piece) for c in path)
            score = 2*w - 2.5*len(walk) - 3*closest + min(4,danger) + 4*(span>=2)
            choices.append((score, walk+path, len(walk)))
    return max(choices, key=lambda row: row[0])[1:] if choices else None


def plan_loop(game, me, enemies, owned, directions, remaining):
    """枚举矩形的两个绕行方向。已有的边可以直接作为封口，减少暴露时间。"""
    b = game.b
    style = me.stance
    policy = STYLES.get(style, POLICIES[len(enemies)+1])
    target = min(enemies, key=lambda e: distance(e.capital, me.piece))
    flank = game.round_no < me.break_until
    long_attack = game.t>=20*b and style in ("rush","ambush")
    if (not flank and (style in ("counter","guard","press") or
                       (len(enemies)==1 and not long_attack)) and len(owned)>=12
            and any(distance(me.piece,e.piece)<=12 for e in enemies)):
        parent, anchors = frontier(me.piece,owned,directions.values(),b)
        capture = bridge_route(game,me,enemies,owned,remaining,parent,anchors,style=="counter")
        if capture:
            return capture
    # 远处压制型交替铺设前沿，靠近敌人后缩短横边，减少在危险地带暴露的时间。
    if style == "press" and not flank and distance(me.piece,target.piece)>12:
        push = pressure_path(game, me, target, owned, directions, remaining)
        if push:
            return push
    if not flank and (style in ("advance","blockade","rush","counter","steady","hunt","press")
                      or style=="guard" and distance(me.capital,target.piece)<b//2
                      or style=="expand" and (len(owned)==1 or distance(me.piece,target.piece)<b//2)):
        push = advance_path(game, me, target, owned, directions, remaining)
        if push:
            return push
    # 同边出生时，改道规划器仍会给两座王城之间的通道加权。
    cx, cy = me.capital
    tx0, ty0 = target.capital
    horizontal = abs(cx-tx0) > abs(cy-ty0)
    corridor = (len(enemies) == 1 and style == "normal" and
                min(abs(cx-tx0), abs(cy-ty0)) <= 4)
    # 四人时两侧各有邻居，先站稳一条前线。三人时若王城周围安全，优先拿空地，
    # 避免两家缠斗给第三家创造机会。减员后按当前存活人数重新判断。
    pressure = (len(enemies) != 2 or min(distance(e.piece, me.capital) for e in enemies) < .42*b)
    if style == "normal" and pressure and game.round_no >= me.break_until:
        # 重复受阻时临时改用面积规划器另辟路线。
        push = advance_path(game, me, target, owned, directions, remaining)
        if push:
            return push
    # 三人局两家都可能靠近，争抢敌方领地也给第三方扩张机会。
    steal_bonus = policy.steal_bonus
    travel_cost = policy.travel
    parent, anchors = frontier(me.piece, owned, directions.values(), b)
    if not anchors:
        return None

    # 前缀和计算矩形收益，夺取敌方土地同时降低对方得分。
    sums = [[0] * (b + 1) for _ in range(b + 1)]
    for x in range(1, b + 1):
        row, prev = sums[x], sums[x - 1]
        total = 0
        for y in range(1, b + 1):
            label = game.board.get((x, y))
            value = 1 if not label else (0 if label[0] == me.index else 1 + steal_bonus)
            if corridor and value:
                along, lateral = ((x-cx)*(1 if tx0>cx else -1), abs(y-cy)) if horizontal else (
                    (y-cy)*(1 if ty0>cy else -1), abs(x-cx))
                if 0 < along <= distance(me.capital, target.capital):
                    value *= 1 + 1.1*max(0, 1-lateral/(b*.34))
            elif style == "guard":
                value *= 1 + 2*max(0, 1-(abs(x-cx)+abs(y-cy))/(b*.45))
            total += value
            row[y] = prev[y] + total

    bits, board, border = geometry(b)
    own_mask = sum(bits[c] for c in owned)
    other_mask = sum(bits[c] for c in game.board if c not in owned)
    cap_mask = sum(bits[e.capital] for e in enemies)
    checked = set()
    best = 0
    result = None
    limit = min(remaining, int(b * (2.3 - 0.23 * len(enemies))))
    if style == "steady":
        limit = min(limit, 16 if len(owned) < 30 else 24)
    elif style == "guard":
        limit = min(limit, b)
    elif style == "expand":
        limit = min(remaining, 3*b)
    sizes = [1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 18, 21, 24, 28, 33, 39, 46]
    for anchor, exits in anchors.items():
        approach = path_to(parent, anchor)
        travel = len(approach)
        if travel + 2 > remaining:
            continue
        ax, ay = anchor
        for dx, dy in exits:
            # 第一条边从己方领地向外延伸，第二条边垂直于第一条。
            depth = (b - ax if dx > 0 else ax - 1) if dx else (b - ay if dy > 0 else ay - 1)
            for sign in (1, -1):
                sx, sy = sign * dy, sign * dx
                width = (b - ax if sx > 0 else ax - 1) if sx else (b - ay if sy > 0 else ay - 1)
                if width < 1:
                    continue
                # 沿地基扫描，回程只需走到最近的连续己方格。
                base = 0
                while base < width and (ax + sx*(base+1), ay + sy*(base+1)) in owned:
                    base += 1
                spans = sorted(({n for n in sizes if n < width} | {width, base}) - {0})
                for d in sorted({s for s in sizes if s <= depth} | {depth}):
                    if d > depth or 2*d + 1 > limit:
                        break
                    fx, fy = ax + dx*d, ay + dy*d
                    if (fx, fy) in owned:
                        break
                    for w in spans:
                        length = 2*d + w + max(0, w-base)
                        if length > limit or length + travel > remaining:
                            break
                        tx, ty = fx + sx*w, fy + sy*w
                        x0, x1 = min(ax, tx), max(ax, tx)
                        y0, y1 = min(ay, ty), max(ay, ty)
                        gain = (sums[x1][y1] - sums[x0-1][y1]
                                - sums[x1][y0-1] + sums[x0-1][y0-1])
                        if gain <= 0:
                            continue
                        risk = 1.0
                        for enemy in enemies:
                            ex, ey = enemy.piece
                            gap = max(x0-ex, ex-x1, 0) + max(y0-ey, ey-y1, 0)
                            cx, cy = enemy.capital
                            if x0 <= cx <= x1 and y0 <= cy <= y1:
                                gain += 2*b if gap > 5 else 0
                            # 不让远处的敌人与近处的敌人产生同样的风险惩罚。
                            margin = max(3, policy.safety * length)
                            risk = min(risk, 0.055 + 0.945 * min(1, gap / margin)**2)
                        value = gain * risk / (length + travel*travel_cost + 5)
                        if len(owned) == 1:
                            value *= min(1, b*policy.opening/d)**1.5
                        if value <= best * .86:
                            continue
                        route = []
                        x, y = anchor
                        for vx, vy, count in ((dx, dy, d), (sx, sy, w),
                                              (-dx, -dy, d), (-sx, -sy, max(0, w-base))):
                            for _ in range(count):
                                x, y = x + vx, y + vy
                                route.append((x, y))
                                if (x, y) in owned:
                                    break
                            if (x, y) in owned:
                                break
                        if len(route) < length:
                            # 凹形边界常常不必绕完矩形。按真正的首次封口点重新计分。
                            key = (anchor, route[0], len(route), route[-1], route[len(route)//2])
                            if key in checked:
                                continue
                            checked.add(key)
                            length_actual = len(route)
                            wall = own_mask | sum(bits[c] for c in route[:-1])
                            new = filled(wall, board, border, b+1) & ~own_mask
                            gain_actual = (new.bit_count() + steal_bonus*(new & other_mask).bit_count()
                                           + 2*b*(new & cap_mask).bit_count())
                            gap = min(distance(c, e.piece) for e in enemies for c in route)
                            safe = 0.055 + 0.945 * min(1, gap / max(3, policy.safety*length_actual))**2
                            value = gain_actual * safe / (length_actual + travel*travel_cost + 5)
                        if value <= best:
                            continue
                        best = value
                        result = approach + route, travel
    if result and (corridor or style == "hunt"):
        route, approach = result
        start = route[approach-1] if approach else me.piece
        if route[-1] == start and len(route) > approach+2:
            # 同一矩形收益相同，先走靠近对手的边，消除方向枚举的偏置。
            first, last = route[approach], route[-2]
            axis = 0 if horizontal else 1
            if abs(last[axis]-target.capital[axis]) < abs(first[axis]-target.capital[axis]):
                route[approach:-1] = reversed(route[approach:-1])
    return result


def return_path(game, me, enemies, owned, trail, home, budget):
    """中途改道后，比较不同封口点和转弯顺序，尽可能把拦截路径围成地。"""
    x, y = pos = me.piece
    back = distance(pos, home)
    if back <= 1 or not owned:
        return [home]
    limit = max(back, min(budget, back+10))
    # 限制候选点数，覆盖离当前棋子最近的边界及四端。
    candidates = [c for c in owned if distance(pos, c) <= limit]
    ends = {home}
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ends.add(max(candidates, key=lambda c: dx*c[0] + dy*c[1] - .1*distance(c, pos)))
    bits, board, border = geometry(game.b)
    walls = sum(bits[c] for c in owned) | sum(bits[c] for c in trail)
    others = sum(bits[c] for c in game.board if game.board[c][0] != me.index)
    capitals = sum(bits[e.capital] for e in enemies)
    best, route = -float("inf"), None
    tested = set()
    for tx, ty in sorted(ends):
        bends = [((tx, y),), ((x, ty),)]
        # 时间允许时，绕到原轨迹外侧再折返，直线也能围出长条领土。
        extension = (limit-distance(pos, (tx, ty)))//2
        if extension > 0:
            for px in (max(1, min(x, tx)-extension), min(game.b, max(x, tx)+extension)):
                if px not in (x, tx) and y != ty:
                    bends.append(((px, y), (px, ty)))
            for py in (max(1, min(y, ty)-extension), min(game.b, max(y, ty)+extension)):
                if py not in (y, ty) and x != tx:
                    bends.append(((x, py), (tx, py)))
        for pivots in bends:
            u, v = pos
            path = []
            extra = 0
            for a, b in (*pivots, (tx, ty)):
                while (u, v) != (a, b):
                    u += (a > u) - (a < u)
                    v += (b > v) - (b < v)
                    path.append((u, v))
                    if (u, v) in owned:
                        break
                    extra |= bits[u, v]
                if (u, v) in owned:
                    break
            key = extra, len(path)
            if key in tested:
                continue
            tested.add(key)
            result = filled(walls | extra, board, border, game.b+1)
            gain = (result & ~walls).bit_count() + (others & result).bit_count()
            risk = min((distance(e.piece, c) for e in enemies for c in path[:-1]), default=100)
            value = gain + 500*(result & capitals).bit_count() - 2.5*len(path)
            value -= max(0, len(path)-risk) * 5
            if value > best:
                best, route = value, path
    return route


def commit(me, path, approach, directions):
    lookup = {delta: a for a, delta in directions.items()}
    me.ai_plan = [(lookup[(q[0]-p[0], q[1]-p[1])], q)
                  for p, q in zip([me.piece] + path, path)]
    me.ai_plan_loop_start = approach
    me.ai_plan_index = 1
    return me.ai_plan[0][0]


def last_move(game, index, enemies, directions):
    """单挑时枚举全部行动组合；多人局按当前局面比较单步净得分。"""
    choices = (None, *directions)

    def evaluate(action):
        margins = []
        for reply in choices if len(enemies) == 1 else (None,):
            sim = game.clone()
            sim.resolve_round({index: action, enemies[0].index: reply})
            if not sim.players[index].alive:
                margins.append(-game.b**2 - 1)
            else:
                rival = max((sim.land_count(e.index) for e in enemies
                             if sim.players[e.index].alive), default=-game.b**2)
                margins.append(sim.land_count(index) - rival)
        # 有保胜走法时绝不冒险；其次比较胜负组合数及平均分差。
        worst = min(margins)
        return (worst > 0, worst >= 0, sum((m > 0)-(m < 0) for m in margins),
                sum(margins), worst, margins[0])

    return max(choices, key=evaluate)


def choose_astra_action(game, index, directions):
    me = game.players[index]
    pos, cap = me.piece, me.capital
    enemies = [p for p in game.players if p.alive and p.index != index]
    if not enemies or game.game_over:
        return None
    alive = len(enemies) + 1
    style = select_style(game, me, enemies)
    policy = STYLES.get(style, POLICIES[alive])
    remaining = game.t - game.round_no + 1
    if me.astra_alive != alive:
        divert_action(me, None)
        me.recent = ()
        me.break_until = 0
        me.detour = ()
        me.last_exit = None
        me.attempts = 0
        me.progress_turn = 0
        me.astra_alive = alive
    if remaining == 1:
        return divert_action(me, last_move(game, index, enemies, directions))
    moves = {(pos[0]+dx, pos[1]+dy): a for a, (dx, dy) in directions.items()}
    legal = [c for c in moves if 1 <= c[0] <= game.b and 1 <= c[1] <= game.b]
    lands = [set() for _ in game.players]
    owned = lands[index]
    trails = [[] for _ in game.players]
    for c, (owner, kind) in game.board.items():
        if kind == "temp":
            trails[owner].append(c)
        else:
            lands[owner].add(c)
    trail = trails[index]
    duel = len(enemies) == 1
    lead = len(owned)+len(trail)-max(len(lands[e.index])+len(trails[e.index]) for e in enemies)
    # 正式领土长期没有增长时，停止反复钻入同一条通道，重新选择有收益的侧翼。
    if not me.progress_turn or len(owned)>=me.peak_land+3:
        me.peak_land, me.progress_turn = len(owned), game.round_no
        me.last_exit, me.attempts = None, 0
    elif (duel and lead <= 0 and not trail and game.round_no-me.progress_turn>=game.b
          and remaining>=10 and game.round_no>=me.break_until):
        me.break_until = game.round_no+game.b//2
        me.peak_land,me.progress_turn = len(owned),game.round_no
        divert_action(me,None)
    state = (pos, len(owned), len(trail),
             tuple((e.piece, len(lands[e.index]), len(trails[e.index])) for e in enemies))
    repeated = me.recent.count(state) >= 2
    stuck = repeated or (lead <= 0 and len(me.recent)>=8
                         and sum(s[0]==pos and s[1]==len(owned) and s[2]==len(trail)
                                 for s in me.recent)>=4)
    if repeated:
        # 反复回防却没有改变局面。暂时退出预警模式，真正的进攻仍会触发防守。
        me.break_until = game.round_no + (game.b if lead <= 0 else 10)
        if lead>0:
            me.recent = ()
        divert_action(me, None)
    me.recent = (*me.recent[-23:], state)
    breakout = game.round_no < me.break_until
    rival = min(enemies, key=lambda e: distance(pos, e.piece))

    def first(enemy):
        return (index < enemy.index) == (game.round_no % 2 == 1)

    def divert(cell):
        return divert_action(me, moves.get(cell))

    def towards(target, safe=False):
        def key(c):
            danger = sum(distance(c, e.piece) <= 1 for e in enemies)
            return (distance(c, target), danger, c not in owned if safe else c in trail,
                    game.board.get(c) is None)
        return min(legal, key=key)

    # 临时线被碰到前是否来得及封口？同距时要考虑本回合先后手。
    home = min(owned, key=lambda c: distance(pos, c), default=cap) if trail else pos
    back = distance(pos, home)
    danger = float("inf")
    cuts = []
    # 越界可以立刻传送回王城。仅在紧急回防、能显著缩短路程时牺牲临时线。
    x, y = pos
    edge_steps, edge_action = min((x, "L"), (y, "D"), (game.b+1-x, "R"), (game.b+1-y, "U"))
    defense = []
    warnings = []
    raids = []
    for e in enemies:
        line = trails[e.index]
        # 对方早已把正式领土修到城下时，不等临时线出现才回防。
        approach = distance(e.piece, cap)
        if approach <= game.b//4 and lands[e.index] and (line or not breakout):
            base = min(distance(c, cap) for c in lands[e.index])
            deadline = approach + base
            if base <= 8 and deadline <= remaining and deadline <= edge_steps + 5:
                if distance(pos, e.piece) >= deadline-2 and distance(pos, cap) >= approach:
                    warnings.append((deadline, e.piece))
        # 在对手回城之前，能否走到王城并把它转正？同时考虑从边界回城。
        d = distance(pos, e.capital)
        if 0 < d <= game.b//3 and owned and d < remaining:
            ex, ey = e.piece
            recall = min(ex, ey, game.b+1-ex, game.b+1-ey)
            bank_dist = min(distance(c, e.capital) for c in owned)
            turns = d + bank_dist
            intercept = distance(e.piece, e.capital)
            # 对手可走出边界直接回城。城门前已有落脚点时，短促突袭优于继续追人。
            extra = 4 if style == "rush" else 0
            if bank_dist<=2 and turns<min(intercept,recall) and turns<=remaining:
                raids.append((turns,e.capital))
            elif turns <= remaining and (turns < recall+min(d, 4)+extra and intercept > turns+1):
                raids.append((turns, e.capital))
        if trail:
            gap = min(distance(e.piece, c) for c in trail)
            danger = min(danger, gap + int(first(e) if gap % 2 else not first(e)))
        if line:
            target = min(line, key=lambda c: distance(c, pos))
            steps = distance(target, pos)
            near_cap = min(distance(c, cap) for c in line)
            # 对方最快封口时间。短于拦截路程时避免追逐即将消失的线。
            bank = min((distance(e.piece, c) for c in lands[e.index]), default=float("inf"))
            radius = game.b//3 if style == "guard" else game.b//5
            if near_cap <= 2 or (near_cap <= radius and (len(line) >= 8
                                  or distance(e.piece, cap) <= 5 or style == "guard")):
                defense.append((near_cap, steps, target, bank))
            reach = max(bank + policy.pressure, min(policy.chase, len(line)//2))
            if duel and style == "normal":
                # 短线封口后常会复用同一条边。多抢一步距离，抢在下一次推进前到达。
                reach += 1
            if style in ("expand", "steady"):
                reach = min(reach, policy.chase)
            if steps == 1 or (steps <= reach and len(line) >= (2 if style == "hunt" else 4) and steps <= remaining):
                cuts.append((steps == 1, len(line) - 4*steps, target))

    # 已踩中王城时争取尽快转正。若王城在圈内，也要优先完成最后一步。
    if trail and back == 1:
        if any(e.capital in trail or distance(e.capital, pos) <= len(trail) for e in enemies):
            enclosed = game._enclosed_cells(owned.union(trail))
            if any(e.capital in trail or e.capital in enclosed for e in enemies):
                return divert(home)
    if trail and any(e.capital in trail for e in enemies) and (not defense or back == 1):
        return divert(towards(home, True))
    # 先兑现必得的截线、保城和击杀，再执行破局路线。接近对方棋子本身不算收益。
    if raids and not defense and not stuck and not me.detour and not any(c[0] for c in cuts):
        cost, castle = min(raids)
        if cost<=4 and cost<danger and cost<min(distance(e.piece,castle) for e in enemies):
            return divert(towards(castle))
    # 收官时不再为回不来的长圈消耗步数。若原计划来得及大幅得分，仍让它完成。
    if (remaining<=7 and lead<=0 and not defense and not cuts and not raids
            and danger>remaining and not me.detour
            and not (trail and me.ai_plan and len(me.ai_plan)-me.ai_plan_index<=remaining)):
        leader = max(enemies,key=lambda e:len(lands[e.index])+len(trails[e.index]))
        step = finish_step(game,me,enemies,owned,trail,leader,remaining)
        if step:
            return divert(step)
    if me.detour or (stuck and lead<=0):
        if (game.board.get(cap)!=(index,"all") or any(c[0] for c in cuts)
                or any(d[0]<=1 and d[3]<=2 for d in defense)):
            me.detour = ()
        else:
            if me.ai_mode=="random" and not me.detour:
                me.stance_until = game.round_no
            step = breakout_step(game,me,enemies,owned,trail,danger,home,
                                 remaining,lead,stuck and lead<=0)
            if step:
                return divert(step)
    # 多家仍在场时，不为单一对手的潜在封口放弃大范围扩张和王城防御。
    if ((duel or style!="normal") and not any(c[0] for c in cuts) and
            not any(d[0]<=2 for d in defense) and game.board.get(cap)==(index,"all")):
        tactical = local_tactics(game,me,enemies,lands,trails,danger,remaining,style,*TACTICS[style])
        if tactical:
            return divert(tactical)
    if defense:
        near_cap, steps, target, bank = min(defense)
        # 对方来不及封口时，先收下一步之遥的大圈，避免无谓弃地。
        if back == 1 and len(trail) >= 8 and near_cap > 2 and steps + 2 < bank:
            return divert(home)
        if warnings and edge_steps + near_cap < steps:
            return divert_action(me, edge_action)
        if edge_steps + near_cap + 2 < steps and edge_steps < remaining:
            return divert_action(me, edge_action)
        return divert(towards(target))
    contact = distance(pos, rival.piece)
    if rival.piece != rival.capital and not trails[rival.index]:
        # 踩到对手所站的正式格也会将其送回王城。后手接近，下一回合先手驱离。
        if contact == 1 or (contact == 2 and not first(rival) and
                            (breakout or distance(cap, rival.piece) <= 5 or style == "hunt")):
            return divert(towards(rival.piece))
    if warnings and not (breakout and not any(trails)):
        _, enemy = min(warnings)
        if style == "normal" and duel:
            if edge_steps + 1 < distance(pos, cap) and edge_steps < distance(pos, enemy):
                return divert_action(me, edge_action)
            return divert(towards(enemy if distance(pos, cap) <= distance(enemy, cap) else cap, True))
        if edge_steps < distance(pos, enemy):
            return divert_action(me, edge_action)
        return divert(towards(enemy))
    if raids:
        turns, castle = min(raids)
        if turns < danger:
            return divert(towards(castle))
    if cuts:
        immediate, _, target = max(cuts)
        if not immediate and back == 1 and len(trail) >= 6:
            return divert(home)
        steps = distance(pos, target)
        finish = len(me.ai_plan)-me.ai_plan_index if trail and me.ai_plan else float("inf")
        if immediate or (steps < danger and not (duel and finish <= min(steps, danger-1))):
            return divert(towards(target))
    if game.board.get(cap) != (index, "all"):
        return divert(towards(cap, True))

    if style == "blockade" and lead > 0 and not trail and (duel or lead>remaining):
        goal = min(enemies, key=lambda e: distance(e.capital, pos)).capital
        if distance(pos, goal) <= 3:
            return divert(pos)
    if style == "press" and lead > 0 and not trail and not breakout:
        if distance(pos, rival.capital) <= 3 and distance(rival.piece, rival.capital) <= 4:
            return divert(pos)
    if (style == "hunt" and not trail and trails[rival.index] and contact <= game.b//3
            and not breakout and (lead>=0 or len(trails[rival.index])>=3)):
        return divert(towards(min(trails[rival.index], key=lambda c: distance(c, pos))))

    # 敌方离城且我方领土已贴近王城时，两步即可完成占领。
    if not trail:
        for e in enemies:
            if e.capital in legal and distance(e.piece, e.capital) > 2:
                return divert(e.capital)

    plan = me.ai_plan
    i = me.ai_plan_index
    if plan and (i >= len(plan) or (i and plan[i-1][1] != pos)
                 or (i < me.ai_plan_loop_start and plan[i][1] not in owned)
                 or (i >= me.ai_plan_loop_start and plan[-1][1] not in owned)):
        plan = me.ai_plan = None
    if remaining < back:
        leader = max(enemies, key=lambda p: len(lands[p.index]) + len(trails[p.index]))

        def swing(c):
            label = game.board.get(c)
            if not label:
                return 1
            if label[0] == index:
                return 0
            return 2 + int(label[0] == leader.index)
        return divert(max(legal, key=swing))
    buffer = policy.retreat
    if style == "normal" and lead < -game.b and remaining < 2*game.b:
        buffer = 2
    if trail and (not plan or (danger <= back + buffer and len(plan)-i > max(back, danger-1))):
        if back < 2:
            return divert(towards(home, True))
        path = return_path(game, me, enemies, owned, trail, home, min(remaining, danger-1))
        return commit(me, path, 0, directions)
    if not plan:
        loop = plan_loop(game, me, enemies, owned, directions, remaining)
        if loop:
            path, approach = loop
            return commit(me, path, approach, directions)
        # 剩余时间不足一圈时，争夺最近的可得分格。
        targets = game._all_cells_set - owned - set(trail)
        if not targets:
            return divert(pos)
        return divert(towards(min(targets, key=lambda c: distance(c, pos))))
    action, next_cell = plan[i]
    if next_cell not in owned and any(distance(next_cell, e.piece) <= 1 for e in enemies):
        if trail:
            return divert(towards(home, True))
        # 沿己方地界绕开受阻的出口，避免原地反复选择同一条路线。
        alternatives = [c for c in legal if c in owned or
                        all(distance(c, e.piece) > 1 for e in enemies)]
        if not alternatives:
            return divert(pos)
        return divert(max(alternatives, key=lambda c: min(distance(c, e.piece) for e in enemies)))
    me.ai_plan_index += 1
    return action


def divert_action(me, action):
    me.ai_plan = None
    me.ai_plan_index = me.ai_plan_loop_start = 0
    return action
