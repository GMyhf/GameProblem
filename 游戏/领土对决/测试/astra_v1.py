"""Astra 第 1 版。仅供对照，游戏不加载。"""

from collections import deque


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


def plan_loop(game, me, enemies, owned, directions, remaining):
    """枚举矩形的两个绕行方向。已有的边可以直接作为封口，减少暴露时间。"""
    b = game.b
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
            total += 1 if not label else (0 if label[0] == me.index else 1.8)
            row[y] = prev[y] + total

    best = 0
    result = None
    limit = min(remaining, int(b * (2.3 - 0.23 * len(enemies))))
    sizes = [1, 2, 4, 6, 8, 11, 14, 17, 20, 24, 28, 33, 39, 46]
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
                for d in sizes:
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
                            margin = max(3, 0.28 * length)
                            risk *= 0.12 + 0.88 * min(1, gap / margin)
                        value = gain * risk / (length + travel + 5)
                        if value <= best:
                            continue
                        route = []
                        x, y = anchor
                        for vx, vy, count in ((dx, dy, d), (sx, sy, w),
                                              (-dx, -dy, d), (-sx, -sy, max(0, w-base))):
                            for _ in range(count):
                                x, y = x + vx, y + vy
                                route.append((x, y))
                        if any(c in owned for c in route[:-1]):
                            continue
                        best = value
                        result = approach + route, travel
    return result


def choose_astra_action(game, index, directions):
    me = game.players[index]
    pos, cap = me.piece, me.capital
    enemies = [p for p in game.players if p.alive and p.index != index]
    if not enemies or game.game_over:
        return None
    remaining = game.t - game.round_no + 1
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

    # 末回合直接按引擎的真实得分结算，临时格也计分。
    if remaining == 1:
        def final_score(action):
            sim = game.clone()
            sim.resolve_round({index: action})
            others = [sim.land_count(e.index) for e in enemies if sim.players[e.index].alive]
            return (sim.players[index].alive, sim.land_count(index) - max(others, default=-10000),
                    sim.land_count(index))
        return divert_action(me, max([None, *directions], key=final_score))

    # 临时线被碰到前是否来得及封口？同距时要考虑本回合先后手。
    home = min(owned, key=lambda c: distance(pos, c), default=cap) if trail else pos
    back = distance(pos, home)
    danger = float("inf")
    cuts = []
    # 越界可以立刻传送回王城。仅在紧急回防、能显著缩短路程时牺牲临时线。
    x, y = pos
    edge_steps, edge_action = min((x, "L"), (y, "D"), (game.b+1-x, "R"), (game.b+1-y, "U"))
    defense = []
    for e in enemies:
        line = trails[e.index]
        if trail:
            gap = min(distance(e.piece, c) for c in trail)
            danger = min(danger, gap + int(first(e) if gap % 2 else not first(e)))
        if line:
            target = min(line, key=lambda c: distance(c, pos))
            steps = distance(target, pos)
            near_cap = min(distance(c, cap) for c in line)
            # 对方最快封口时间。短于拦截路程时避免追逐即将消失的线。
            bank = min((distance(e.piece, c) for c in lands[e.index]), default=float("inf"))
            if near_cap <= 2 or (near_cap <= game.b//5 and len(line) >= 8):
                defense.append((near_cap, steps, target, bank))
            if steps == 1 or (steps <= max(bank, min(9, len(line)//4))
                              and len(line) >= 6 and steps <= remaining):
                cuts.append((steps == 1, len(line) - 4*steps, target))

    # 已踩中王城时争取尽快转正。若王城在圈内，也要优先完成最后一步。
    if trail and back == 1 and (defense or cuts):
        if any(e.capital in trail or distance(e.capital, pos) <= len(trail) for e in enemies):
            enclosed = game._enclosed_cells(owned.union(trail))
            if any(e.capital in trail or e.capital in enclosed for e in enemies):
                return divert(home)
    if trail and any(e.capital in trail for e in enemies) and (not defense or back == 1):
        return divert(towards(home, True))
    if defense:
        near_cap, steps, target, bank = min(defense)
        # 对方来不及封口时，先收下一步之遥的大圈，避免无谓弃地。
        if back == 1 and len(trail) >= 8 and near_cap > 2 and steps + 2 < bank:
            return divert(home)
        if edge_steps + near_cap + 2 < steps and edge_steps < remaining:
            return divert_action(me, edge_action)
        return divert(towards(target))
    if cuts:
        immediate, _, target = max(cuts)
        if not immediate and back == 1 and len(trail) >= 6:
            return divert(home)
        if immediate or distance(pos, target) < danger:
            return divert(towards(target))
    if game.board.get(cap) != (index, "all"):
        return divert(towards(cap, True))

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
    if trail and (not plan or (danger <= back + 1 and len(plan)-i >= danger)
                  or remaining <= back):
        return divert(towards(home, back == 1))
    if not plan:
        loop = plan_loop(game, me, enemies, owned, directions, remaining)
        if loop:
            path, me.ai_plan_loop_start = loop
            lookup = {delta: a for a, delta in directions.items()}
            plan = [(lookup[(q[0]-p[0], q[1]-p[1])], q)
                    for p, q in zip([pos] + path, path)]
            me.ai_plan = plan
            i = me.ai_plan_index = 0
        else:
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
