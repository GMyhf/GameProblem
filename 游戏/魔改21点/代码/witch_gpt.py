"""GPT 四人混战策略 V2。只使用公开席位、牌面、剩余牌的组成和自己的商店。"""
from __future__ import annotations

from copy import copy
import math
import random

from witch_engine import (
    SUITS, EXTRA_BOONS, PORTRAIT_RANKS, WitchGame, card_has_suit,
    card_effective_value, is_numeric, is_portrait,
)


def _score(p, remaining=None):
    """按结算前状态检查各条件，按持有顺序改分。没有任何写操作。"""
    h = p.hand
    n = len(h)
    total = current = p.total_points()
    extra = p.extra_points
    hp = p.carrots
    left = len(p.draw_pile) if remaining is None else remaining
    for b in p.boons:
        if b == "R23":
            extra += 2 * (n // 5)
        elif b == "R26" and n >= 15:
            extra += 10
        elif b == "R41" and sum(map(is_portrait, h)) >= 2:
            extra += 3
        elif b == "R46" and n == 3 and {c.rank for c in h} == set(PORTRAIT_RANKS):
            current, hp = 66, min(10, hp + 2)
        elif b == "R54" and total == 21:
            current = 42
        elif b == "R56":
            current -= sum(p.ace_values.get(c.uid, 1) if c.rank == "A" else card_effective_value(c)
                           for c in h if c.rank != "7")
        elif b == "R66":
            extra += left // 3
        elif b == "R73" and WitchGame._all_same_suit(h):
            extra += 6
        elif b == "R81":
            extra += WitchGame._max_distinct_suits(h)
    return current + extra, hp


class _Preview(WitchGame):
    """只模拟一张已知候选牌，复用引擎的触发次序，不读取牌堆顶或对局随机状态。"""
    def __init__(self, policy, game, player):
        self.policy = policy
        self.round_no, self.turn_no = game.round_no, game.turn_no
        self.rng = random.Random(0)
        self.players = []
        self.original = player

    def _log(self, text):
        pass

    def _ask_recall(self, p, card):
        return self.policy.choose_recall(self, p, card)

    def after(self, card):
        # 复制本次抽牌会写入的字段。使用独立空余堆，禁止改写真实卡牌。
        p = copy(self.original)
        p.hand = p.hand.copy()
        p.ace_values = p.ace_values.copy()
        p.used_bust = p.used_bust.copy()
        p.draw_pile = [copy(card)]
        self.players = [p]
        self._resolve_draw(p)
        return p


def _profile(card):
    return card.rank, card.suit, card.enchant or ""


def _top_three(values):
    """无放回三选一时最大效用的精确期望，按排序后的最大下标计数组合。"""
    n = len(values)
    return sum(i * (i - 1) * v for i, v in enumerate(sorted(values))) * 3 / (n * (n-1) * (n-2))


def _opponents(game, p):
    estimates = []
    for q in game.players:
        if q is p or not q.alive or q.busted:
            continue
        score, _ = _score(q)
        if q.stood or not q.draw_pile:
            estimates.append((score, 0, 0))
            continue
        room = max(0, q.limit() - q.total_points())
        rescue = bool(({"R37", "R96", "R55", "R44"} - q.used_bust).intersection(q.boons))
        target = max(score, q.limit() - 2.2 + q.extra_points +
                     (max(0, len(q.draw_pile) - 2) // 3 if "R66" in q.boons else 0))
        if "R35" in q.boons:
            target = max(score, target - 5 * max(0, round((room-1)/12)))
        if "R54" in q.boons and q.total_points() < 21:
            target = max(target, 23 + q.extra_points)
        if "R63" in q.boons and len(q.draw_pile) >= 12:
            target += 1
        estimates.append((target, 1.8 if room < 6 else 2.6, 0.08 if rescue else 0.18))
    return estimates


def _chance(score, opponents):
    probability = 1.0
    for target, sigma, bust in opponents:
        if not sigma:
            if score < target:
                return 0.0
        else:
            probability *= bust + (1 - bust) / (1 + math.exp(min(60., (target - score - 0.5)/sigma)))
    return probability


class GPTStrategy:
    """无跨局状态。每次用公开席位选择参数，避免在不同玩家之间共享可变状态。"""

    def __init__(self, *, weights=None, select=0.2, reserve=-2., risk=1.2,
                 engine=1., tempo=1.8, duel=1.2, shift=0.6, spread=0.9,
                 failure=0.8, health=18., greed=0.5, future=0.14,
                 focus=1., chase=True, scale=1., pace=1.4, scout=1.,
                 reserve_cash=1., join=1., safe=1., tempo_extra=1., grant=1.,
                 bank=1.25, rush=1.4, corner=1.2, plan=.7, money=.35, pressure=0., adaptive=True):
        self.weights = weights or {}
        self.bank, self.rush = bank, rush
        self.corner, self.plan, self.money, self.pressure = corner, plan, money, pressure
        self.scale, self.pace, self.scout = scale, pace, scout
        self.reserve_cash, self.join = reserve_cash, join
        self.safe, self.tempo_extra, self.grant = safe, tempo_extra, grant
        self.select = select
        self.reserve = reserve
        self.risk = risk
        self.engine = engine
        self.tempo = tempo
        self.focus, self.chase = focus, chase
        self.duel, self.shift = duel, shift
        self.spread, self.failure = spread, failure
        self.health, self.greed, self.future = health, greed, future

        # 多名 GPT 同桌时，长期叠加上限和扩充牌库的回报更高。
        # 两套配置都不接触牌堆顺序、对手商店、对局随机状态或种子。
        self._growth = GPTStrategy(
            adaptive=False, pace=.25, rush=.1, bank=0., corner=.15,
            money=.3, plan=.2, tempo=1., tempo_extra=0., reserve_cash=0.,
            weights={"R37": 9, "R36": 1, "R65": 2, "R66": 1, "R61": 1,
                     "R74": 1, "R76": 1, "R71": -1, "R72": 2, "R62": -3},
        ) if adaptive else None

    def _style(self, game, p):
        if self._growth is not None and sum(
            q is not p and q.ai_kind == "gpt" for q in game.players
        ) >= 2:
            return self._growth
        return self

    def _targets(self, game, p):
        estimates = _opponents(game, p)
        if self.duel == 0:
            return estimates
        active = [q for q in game.players if q is not p and q.alive and not q.busted]
        for i, q in enumerate(active):
            goal, spread, fail = estimates[i]
            if not spread:
                continue
            b = q.boons
            n = len(q.draw_pile)
            room = q.limit() - q.total_points()
            turns = min(4.0, max(0., (room - 2)/6.0))
            growth = int("R25" in b)
            if "R36" in b:
                growth += 4 * sum(c.rank in ("8","9","10") for c in q.draw_pile)/n
            if "R74" in b:
                suit = q.suit_choices.get("R74")
                growth += sum(card_has_suit(c, suit) for c in q.draw_pile)/n
            if "R81" in b:
                growth += .45
            if "R82" in b or "R83" in b:
                growth += .55
            if "R37" in b and "R37" not in q.used_bust:
                fail += .13
            # 接近上限的对手往往停牌，避免为追逐虚高的目标而爆牌。
            if room < 3:
                fail *= .5
            if "R54" in b and q.total_points() == 21:
                fail = .01
            goal += self.duel * turns * growth + self.shift
            goal -= self.pressure * (max(0,q.limit()-21)*.25 + .5)
            if room < 4:
                goal = min(goal, _score(q)[0] + room*.35)
            estimates[i] = (max(_score(q)[0], goal), spread*self.spread, min(.7,fail*self.failure))
        return estimates

    def _utility(self, p, opponents, baseline, left, loss, future):
        score, hp = _score(p, left)
        prob = 0. if p.busted else _chance(score, opponents)
        if not p.busted and future and not p.stood and left:
            # 若还可继续抽，按剩余空间估计追分机会，避免必须连抽时过早放弃。
            gap = p.limit() - p.total_points()
            if "R35" in p.boons:
                gap -= 5
            if gap > 0:
                reach = score + max(1., gap - 2.1)
                if "R54" in p.boons and p.total_points() < 21 <= p.limit():
                    reach = max(reach, 42 + p.extra_points)
                k = min(0.94, self.future * gap)
                if "R63" in p.boons and left >= 12:
                    k = min(0.98, k * 1.55)
                prob += k * max(0., _chance(reach, opponents) - prob)
        value = self.health * (hp - baseline.carrots) + (self.health * loss + (200 if hp <= loss else 0)) * prob
        if baseline.carrots <= loss < hp:
            value += 200
        if "R99" not in p.boons:
            value += (p.gold - baseline.gold) * (self.greed + self.money * 2.5)
            value += (0 if p.busted else 1.25 + 1.5 * prob)
            if not p.busted and "R43" in p.boons:
                value += 1.4 * sum(map(is_portrait, p.hand))
        if not p.busted and "R99" not in p.boons and loss <= 2:
            value += self.safe * (1.5 + int(sum(t > score for t,_,_ in opponents) <= 1))
            value += self.money * (sum(1 for t,_,_ in opponents if score >= t) * .9)
        if "R37" in p.used_bust and "R37" not in baseline.used_bust and hp > baseline.carrots:
            value += 4.5 * self.grant
        value += (1.8+self.grant) * (p.perm_limit_mod - baseline.perm_limit_mod)
        if not p.busted:
            value += 0.022 * score
        return value

    def _evaluate(self, game, p, cards, left):
        threats = self._targets(game, p)
        loss = game._loss_for(game.round_no)
        now = self._utility(p, threats, p, left, loss, False)
        window = _Preview(self, game, p)
        # 按牌面去重以节省推演，最后按实际张数加权。排序使预测与暗牌顺序无关。
        cache = {}
        for card in sorted(cards, key=_profile):
            k = _profile(card)
            if k not in cache:
                after = window.after(card)
                value = self._utility(after, threats, p, left - 1 + len(after.draw_pile),
                                      loss, game.turn_no < 29)
                if after.busted:
                    value -= self.risk * 0.45
                cache[k] = value
        return now, [cache[_profile(c)] for c in cards]

    def choose_action(self, game, p):
        n = len(p.draw_pile)
        if not n or p.stood or p.busted:
            return "stand"
        others = [q for q in game.players if q is not p and q.alive and not q.busted]
        if not others:
            return "stand"
        if all(q.stood or not q.draw_pile for q in others):
            best = max(_score(q)[0] for q in others)
            if _score(p)[0] >= best:
                return "stand"
        now, values = self._style(game, p)._evaluate(game, p, p.draw_pile, n)
        ev = _top_three(values) if "R63" in p.boons and n >= 12 else math.fsum(values) / n
        if self.chase and p.carrots <= game._loss_for(game.round_no):
            # 已停牌的对手必胜时，停牌会被淘汰，保留连抽追分机会。
            if any(q.stood and _score(q)[0] > _score(p)[0] for q in others):
                return "draw"
        return "draw" if ev > now + 0.001 else "stand"

    def choose_view_card(self, game, p, cards):
        if not cards:
            return 0
        # 引擎已将展示的三张暂时移出牌堆。
        _, values = self._style(game, p)._evaluate(game, p, cards, len(p.draw_pile) + len(cards))
        return max(range(len(cards)), key=values.__getitem__)

    def choose_recall(self, game, p, card):
        # 此时抽牌祝福及裁军已生效，牌面和歌利亚、虚张声势尚未结算。
        cap = p.limit() - (5 if "R35" in p.boons else 0)
        n = sum(c.rank == "A" for c in p.hand)
        base = p.points_base + (0 if card.rank == "A" else card_effective_value(card)) + n
        # 歌利亚通常在 A 调整之后才加点。若虚张声势随后降上限，A 会再调整。
        total = base + 10 * min(n, max(0, (p.limit() - base) // 10))
        for bid in p.boons:
            if bid == "R32" and is_numeric(card):
                total += 10
                base += 10
            elif bid == "R35":
                total = base + 10 * min(n, max(0, (cap - base) // 10))
        if total > cap:
            # 所有救援按第一次超限的快照判定，复生与暴君可以叠加。
            unused = set(p.boons) - p.used_bust
            over = total - cap
            rescued = over if "R96" in unused else total
            if "R55" in unused and total <= 24:
                rescued = 21
            rescue_cap = cap + 2 * ("R37" in unused) + 10 * ("R44" in unused and over >= 9)
            return rescued > rescue_cap
        if "R54" in p.boons and p.total_points() == 21 and total != 21:
            return True
        return False

    def choose_suit(self, game, p, bid):
        def score(s):
            match = sum(card_has_suit(c, s) for c in p.deck)
            synergy = sum(1 for t in p.suit_choices.values() if t == s)
            if bid == "R72":
                # 汇聚奖励获得的新牌；更看重已有的指定花色与未来联动。
                synergy *= 3
                if self.focus and any(o and o.kind == "add_pack" and o.key == s for o in p.shop_slots):
                    synergy += 1.5
            for b, suit in zip(("R84", "R85", "R86", "R87"), ("heart","spade","diamond","club")):
                if b in p.boons and s == suit:
                    synergy += 2
            return match + 2 * synergy
        return max(SUITS, key=score)

    def _card(self, p, c):
        b = p.boons
        rank = c.rank
        ace = rank == "A"
        face = is_portrait(c)
        size = 1 if ace else card_effective_value(c)
        value = 4.8 if ace else 1.8 - 0.16 * size
        if "R35" in b or "R95" in b:
            value = (4.5 if ace else 0.42 * size)
        if "R32" in b and is_numeric(c):
            value += 1.6 if size <= 6 else 0.2
        if "R36" in b and is_numeric(c) and size >= 8:
            value += 2.4 + self.focus * 1.6 + self.join * 1.5
        if "R27" in b and is_numeric(c) and size < 5:
            value += 1.0
        if face:
            value += sum(v for key,v in (("R41",1.6),("R42",2.1),("R43",2.2),("R45",2.1),
                                         ("R46",1.4),("R47",1.5)) if key in b)
        if "R54" in b:
            value += 1.9 if ace else (0.8 if size == 10 or rank == "7" else 0)
        if "R56" in b:
            value += 10 if rank == "7" else -8
        if rank == "7":
            value += sum(k in b for k in ("R51","R52","R53","R55"))
        for key,score in (("R76",3.2),("R74",1.6),("R71",0.5)):
            if key in p.suit_choices and card_has_suit(c, p.suit_choices[key]):
                value += score
        for k,s in (("R84","heart"),("R85","spade"),("R86","diamond"),("R87","club")):
            if k in b and card_has_suit(c,s):
                value += 1.4
        if "R82" in b:
            value += sum(card_has_suit(c,t) for t in ("heart","diamond"))
        if "R83" in b:
            value += sum(card_has_suit(c,t) for t in ("spade","club"))
        if any(t in b for t in ("R73","R75","R77")):
            suit = max(SUITS, key=lambda t: sum(card_has_suit(d,t) for d in p.deck))
            value += 2.0 if card_has_suit(c,suit) else -1.5
        if c.enchant == "gold" and "R99" not in b:
            value += 2.8 + self.focus * 0.7
        if c.enchant == "kingdom":
            value += 2.5
        if c.enchant == "recall":
            value += 0.4 if ace else 2.0
        if c.enchant == "colorful":
            value += 1.3 if "R81" in b else 0.3
        if self.focus and "R74" in p.suit_choices and card_has_suit(c,p.suit_choices["R74"]):
            value += 1.1 * self.focus
        if "R76" in b and card_has_suit(c,p.suit_choices.get("R76")):
            value += self.join * 2.
        return value

    def choose_add_pack_card(self, game, p, cards):
        if not cards:
            return None
        suit = p.suit_choices.get("R72")
        def value(c):
            return self._card(p, c) + (10 if suit and card_has_suit(c, suit) else 0)
        i = max(range(len(cards)), key=lambda j: value(cards[j]))
        growth = any(b in p.boons for b in ("R61","R62","R65","R66"))
        if value(cards[i]) < 1.0 and not growth:
            return None
        return i

    def choose_operation(self, game, p, cards, options):
        best, answer = 0.01, (None,None)
        for i, card in enumerate(cards):
            current = self._card(p, card)
            for op in options:
                if op == "delete":
                    if len(p.deck) < 6 or any(b in p.boons for b in ("R63","R65","R66")):
                        continue
                    gain = 1.5 - current
                else:
                    new = copy(card)
                    if op == "to_A":
                        new.rank = "A"
                    elif op == "to_7":
                        new.rank = "7"
                    elif op.startswith("to_"):
                        new.suit = op[3:]
                    elif op.startswith("enchant_"):
                        new.enchant = op[8:]
                    gain = self._card(p, new) - current
                if gain > best:
                    best, answer = gain, (i, op)
        return answer

    def choose_delete_cards(self, game, p, cards, count, reason):
        return sorted(range(len(cards)), key=lambda i: self._card(p, cards[i]))[:count]

    # 自博弈筛出的购买优先级，非胜率。稀有联动按实际牌库、轮次和生存压力调整。
    BASE = {
        "R21": 3.1, "R22": -5.0, "R23": 3.6, "R24": 4.0, "R25": 10.1, "R26": 0.1, "R27": 2.3,
        "R31": 18.0, "R32": 2.4, "R33": 3.5, "R34": 2.6, "R35": 2.8, "R36": 12.5, "R37": 15.0,
        "R41": 2.4, "R42": 0.9, "R43": 3.1, "R44": 3.6, "R45": 1.8, "R46": 0.8, "R47": 1.8,
        "R51": 1.2, "R52": 1.2, "R53": 0.6, "R54": 4.1, "R55": 4.4, "R56": -5.0,
        "R61": 4.7, "R62": 3.6, "R63": 5.1, "R64": 3.5, "R65": 11.7, "R66": 6.4,
        "R71": 8.1, "R72": 12.0, "R73": 1.7, "R74": 9.1, "R75": 0.0, "R76": 11.0, "R77": 4.5,
        "R81": 5.2, "R82": 3.2, "R83": 3.2, "R84": 1.7, "R85": 1.7, "R86": 2.0, "R87": 1.8,
        "R91": 4.0, "R92": 3.4, "R93": 3.8, "R94": 2.0,
        "R95": 1.5, "R96": 9.2, "R98": 8.8, "R99": 11.5,
    }

    def _boon(self, game, p, key):
        b = set(p.boons)
        n = len(p.deck)
        loss = game._loss_for(game.round_no)
        urgent = p.carrots <= loss
        age = max(0, game.round_no - 2)
        v = self.BASE[key] + self.weights.get(key, 0)
        if key == "R37":
            v -= 3.0 if p.carrots <= loss - 1 else 0.
        if key == "R31":
            v -= min(5., 0.85 * age) + 1.5 * urgent
        if key in ("R33","R93","R94","R71"):
            v -= min(2., age * .4) + 2 * urgent
        if key in ("R65","R66"):
            v += max(-1., (n-12)*0.32) + (2.7 if "R61" in b else 0)
        if key in ("R72","R62","R24","R61","R65","R66","R76","R63"):
            v += self.engine - 1
        if key == "R76":
            match = max(sum(card_has_suit(c,s) for c in p.deck) for s in SUITS)
            v += match - 4.5 + 1.8 * ("R72" in b)
        if key in ("R61","R62","R24","R72"):
            for pair, bonus in (({"R24","R62"}, 7.), ({"R61","R62"}, 8.),
                                ({"R24","R61"}, 3.), ({"R61","R72"}, 9.),
                                ({"R24","R72"}, 6.), ({"R62","R72"}, 4.)):
                if key in pair and (pair - {key}) <= b:
                    v += bonus
            if key == "R61":
                v += 3 * len(b & {"R65","R66","R76","R63"})
            if key == "R62":
                v -= 4.5 * urgent + 1.5 * (game.round_no > 4)
            if key == "R72":
                v -= 2.5 * urgent
        if key == "R63":
            v += 5.0 * ("R54" in b) + min(3.0,(n-13)*.4)
            if n < 12 and urgent and p.gold < 12-n+3:
                v -= 6.0
        if key == "R64" and n < 12:
            return -10.
        if key == "R54" and "R63" in b:
            v += 6.
        if key == "R35":
            v -= 2.4 * len(b & {"R24","R62","R65","R72","R76","R25"})
        if key == "R36":
            v += min(3., sum(c.rank in ("8","9","10") for c in p.deck) - 2.5)
        if key in ("R41","R43","R45","R46","R47","R42"):
            portraits = sum(map(is_portrait, p.deck))
            v += max(0, portraits/n - .22) * 9 if n else 0
            v += 1.5 * len(b & {"R41","R43","R45","R47"})
            if key == "R42" and portraits >= n-2:
                v += portraits
        if key in ("R73","R74","R75","R77"):
            match = max(sum(card_has_suit(c,s) for c in p.deck) for s in SUITS)
            v += max(0.,match/max(1,n)-.4)*8
            if key == "R75" and match == n and n:
                v += 4.
        if key == "R98":
            v += 3. * bool(b & {"R72","R61","R62"}) - 4 * urgent - 6 * ("R99" in b)
        if key == "R99":
            v -= (4. if p.carrots > 6 and game.round_no <= 5 else 0.)
        # 恰有本轮损血量时，复生的 1 点回复能争取下一轮。
        if key == "R37" and p.carrots >= loss:
            v += 6.
        if key in ("R25","R36","R65"):
            v += self.scout * 1.4
        if key in ("R61","R62") and "R72" not in b:
            v -= self.scout * (1 if key == "R61" else 4)
        if key == "R72":
            v += self.join * (2 * ("R76" in b) + 3 * ("R24" in b) - 1)
        if key == "R91":
            v += self.pace * 3.
        if key == "R74":
            v += self.join * (1.5 if "R72" in b or "R76" in b else -.5)
        if key == "R24":
            v += self.join * (4 if "R72" in b else 0)
        if key == "R63" and n >= 14:
            v += self.scale * (2. if "R36" in b else 1.)
        if key == "R37":
            v += self.plan * (6 if p.carrots >= loss else -6)
        if key in ("R72","R71"):
            v -= self.plan * min(6, age * 1.4)
        if key in ("R91", "R23"):
            v += self.rush * (2 if not age else 3)
        if key in ("R25","R36","R65","R76"):
            v += self.plan * 2
        if key in ("R75","R77","R55","R81"):
            v -= self.plan*1.5
        if key == "R99":
            v += self.corner*5
        if key == "R95" and {"R24","R62"} <= b:
            v += 2
        return v

    def _pack(self, p, offer):
        b = set(p.boons)
        key = offer.key
        if offer.kind == "op_pack":
            if key == "change":
                return 2.6 if "R76" in b else (1.6 if b & {"R75","R73","R77"} else 0.)
            return 2.4 if key == "random" else 2.6
        suit = p.suit_choices.get("R72")
        val = 0.5 + 1.5 * (key == "enhanced") + 0.7 * (key == "small")
        if suit:
            val += 5 if suit == key else (1.7 if key not in SUITS else 0.)
        if key == p.suit_choices.get("R76"):
            val += 2.
        if key == "portrait" and b & {"R41","R43","R45","R47"}:
            val += 1.6
        if key == "big" and b & {"R36","R35","R54"}:
            val += 1.
        if key in SUITS and "R54" in b:
            val += 0.7
        if "R63" in b and len(p.deck) < 17:
            val += 3.5
        val += len(b & {"R62","R65","R66","R76","R98"}) * 1.15
        if self.focus:
            if "R72" in b and key == suit:
                val += 5.0
            if "R36" in b and key == "big":
                val += 3.0
            if key == "enhanced":
                val += .9
        if "R61" in b:
            val *= 1.5
        if b.intersection({"R65","R66","R62","R98"}):
            val += self.scale * 1.9
        if key in ("big","small","enhanced","portrait") and "R72" in b:
            val += self.join * 2
        if key in (p.suit_choices.get("R76"),p.suit_choices.get("R74")):
            val += self.join * 1.8
        return val

    def play_shop(self, game, p):
        self._style(game, p)._shop(game, p)

    def _shop(self, game, p):
        # 先锁定最佳备选，刷新只在买得起目标时进行。把多余金币换成成长。
        loss = game._loss_for(game.round_no)
        urgent = p.carrots <= loss
        for _ in range(28):
            if p.purchase_count >= 15:
                return
            full = p.base_count() == 4
            frozen = "R99" in p.boons
            done = p.extra_count() == 2 or frozen and p.gold < (10 if full else 3)
            min_price = (6 if p.discount_available and not p.extra_count() else 10) if full else (
                3 if p.discount_available else 6)
            cost = game.refresh_cost(p)
            offers = []
            packs = []
            for i, o in enumerate(p.shop_slots):
                if not o:
                    continue
                price = game.offer_price(p, o)
                if o.kind == "boon":
                    if (o.key in EXTRA_BOONS) == full and not done and o.key not in p.boons:
                        val = self._boon(game,p,o.key)
                        if o.key == "R36":
                            val += 2 * ("R31" in p.boons) - 1.7 * (len(p.deck) < 11 and
                                   not any(c.rank in ("8","9","10") for c in p.deck))
                        if o.key == "R24":
                            val += 3.0 * ("R72" in p.boons)
                        if o.key == "R74":
                            val += 2 * ("R76" in p.boons)
                        if o.key == "R61" and "R62" in p.boons:
                            val -= 3
                        if o.key == "R99" and (urgent or game.round_no > 5):
                            val += 6
                        offers.append((val, i, price))
                    elif o.locked:
                        game.toggle_lock(p.index,i)
                elif price <= p.gold:
                    val = self._pack(p, o)
                    if o.kind == "add_pack":
                        if o.key == "big" and "R36" in p.boons:
                            val += 3.4
                        if "R74" in p.boons and o.key == p.suit_choices.get("R74"):
                            val += 1.6
                        if "R65" in p.boons and (len(p.deck)%5 >= 4 - int("R61" in p.boons)):
                            val += 1.5
                    packs.append((val, i, price))
            val, idx, price = max(offers, default=(-100.,-1,0))
            pv, pi, pc = max(packs, default=(-100.,-1,0))
            floor = (5.0 if full else 5.7) + self.select
            if not full and not p.discount_available:
                floor += 1.9
            if p.base_count() == 3:
                floor -= 0.7
            if game.round_no >= 4:
                floor -= min(2.0, (game.round_no-3)*.55)
            if urgent:
                floor -= 3
            if full and idx >= 0 and p.shop_slots[idx].key == "R95":
                floor = max(floor, 5.)
            if not full and game.round_no >= 4:
                floor -= self.rush * 1.1
            lock = idx >= 0 and val >= min(floor, 5.8)
            can_pay = idx >= 0 and p.gold >= price
            reroll = (not done and p.gold >= cost + min_price and (not full or game.round_no > 2)
                      and cost <= (1 if full and not urgent else 2))
            # 高成长祝福尽快购买；普通候选在首次免费或低价刷新时留作兜底。
            buy_now = can_pay and (val >= floor or (not reroll and p.discount_available and val >= 4.0))
            # 同轮买两张普通祝福需要 3 + 6 金，跨过这道门槛前优先保住购买力。
            quota = 11.7 + self.tempo - 1.8 * cost
            if not full and p.gold >= 9 and p.discount_available and p.gold - cost < 9:
                quota -= self.pace * 5.
            if not full and p.gold >= 9 and p.discount_available and cost > 0:
                quota -= self.rush * 2
            if not full and price == 6 and game.round_no <= 3:
                quota += self.plan * .8
            if buy_now and (full or not reroll or val >= quota or
                            (game.round_no == 2 and p.gold >= 9 and val >= 8.8)):
                if game.buy_offer(p.index,idx):
                    continue
            for v, j, _ in offers:
                if p.shop_slots[j].locked != (lock and j == idx):
                    game.toggle_lock(p.index, j)
            carry = 0 if urgent or done or frozen else max(0, int(self.reserve + (2 if full else 1)))
            if lock and not can_pay and not urgent:
                carry = max(carry, min_price - (4 if game.round_no < 6 else 6))
            if self.focus and pi >= 0 and pv >= 7 and pc == 1 and "R72" in p.boons:
                if p.shop_slots[pi].key == p.suit_choices.get("R72") and not (idx >= 0 and
                        p.shop_slots[idx].key in ("R61", "R98") and buy_now):
                    if game.buy_offer(p.index,pi):
                        continue
            # 前期为下一轮留钱，濒临淘汰时立即把钱转为战力。
            if not urgent and not done:
                if not full and pc == 2 and game.round_no <= 4:
                    carry = max(carry, self.reserve_cash*3)
                if full and not p.extra_count() and game.round_no <= 5:
                    carry = max(carry, self.tempo_extra*2)
            if not urgent and not frozen and not done:
                if not full and game.round_no < 5:
                    carry = max(carry, self.bank*(3 if pv < 4. else 1))
                if full and not p.extra_count():
                    carry = max(carry, self.corner * (4 if pv < 6. else 1))
            if not buy_now and pi >= 0 and pv >= 3.3 and p.gold >= pc + carry:
                if game.buy_offer(p.index,pi):
                    continue
            if reroll and full and not urgent and cost > 0 and p.gold < cost+min_price+1 and not can_pay:
                reroll = self.corner >= 1
            if reroll:
                if game.refresh_shop(p.index):
                    continue
            if buy_now and game.buy_offer(p.index,idx):
                continue
            if pi >= 0 and p.gold >= pc + carry and pv >= (0.1 if urgent else 1.25):
                if game.buy_offer(p.index,pi):
                    continue
            if not done and cost == 0 and not can_pay and (not lock or val < 12):
                if game.refresh_shop(p.index):
                    continue
            if game.round_no < 3 or p.gold < carry + cost + 1:
                return
            if cost == 0 or done or urgent or frozen or ("R72" in p.boons and cost <= 2) or (
                    p.gold >= 4 + cost + carry and ("R98" in p.boons or p.refresh_count < 3)):
                if game.refresh_shop(p.index):
                    continue
            return
