"""《魔改21点》本地 AI 策略。GPT 的抽牌和构筑逻辑在 witch_gpt.py。

DeepSeek 使用基于完整局面信息的实时期望值策略：
对下一次抽牌的每个可能结果做真实规则推演，比较“停牌”与“抽牌”的期望收益；
商店阶段按牌库、已有祝福、剩余轮次与联动关系估值。
"""

from __future__ import annotations

from collections import Counter
import math

from witch_gpt import GPTStrategy

from witch_engine import (
    BUST_BOONS_ORDER,
    BOON_CATEGORY_BY_ID,
    EXTRA_BOONS,
    SUITS,
    Card,
    card_effective_value,
    card_has_suit,
    is_numeric,
    is_portrait,
    is_seven,
)


_RESCUE_VALUE = {"R37": 13.0, "R96": 16.0, "R55": 11.0, "R44": 8.0}

_BOON_BASE = {
    "R21": 5.4, "R22": 1.0, "R23": 5.8, "R24": 5.3, "R25": 6.6, "R26": 3.7, "R27": 6.0,
    "R31": 9.2, "R32": 9.2, "R33": 7.8, "R34": 1.9, "R35": 8.2, "R36": 5.6, "R37": 9.8,
    "R41": 6.6, "R42": 5.2, "R43": 7.0, "R44": 7.6, "R45": 6.4, "R46": 5.9, "R47": 6.8,
    "R51": 5.6, "R52": 6.0, "R53": 5.2, "R54": 8.0, "R55": 8.8, "R56": 4.7,
    "R61": 8.4, "R62": 5.2, "R63": 5.2, "R64": 8.0, "R65": 7.4, "R66": 4.4,
    "R71": 5.0, "R72": 5.2, "R74": 5.2, "R73": 5.8, "R75": 5.0, "R76": 5.4, "R77": 4.6,
    "R81": 5.4, "R82": 4.8, "R83": 4.8, "R84": 4.4, "R85": 4.4, "R86": 4.6, "R87": 4.6,
    "R91": 8.6, "R92": 8.2, "R93": 6.6, "R94": 6.6,
    "R95": 4.7, "R96": 9.4, "R98": 4.8, "R99": 8.8,
}

_SLOW_BOONS = {
    "R31", "R33", "R51", "R53", "R61", "R71", "R81", "R93", "R94", "R99",
}
_PORTRAIT_BOONS = {"R41", "R42", "R43", "R45", "R46", "R47"}
_SEVEN_BOONS = {"R51", "R52", "R53", "R54", "R55", "R56"}
_SUIT_BOONS = {
    "R71", "R72", "R73", "R74", "R75", "R76", "R77",
    "R81", "R82", "R83", "R84", "R85", "R86", "R87",
}
_DRAW_DEPENDENT = {
    "R25", "R27", "R45", "R47", "R52", "R56", "R63",
}
_CARD_VOLUME = {"R31", "R43", "R61", "R64", "R65", "R24", "R21", "R23"}


def _point_value(card: Card) -> int:
    return 11 if card.rank == "A" else card_effective_value(card)


def _card_profile(card: Card) -> tuple:
    return (card.rank, card.suit, card.enchant, card.value_mod, card.temporary, card.copied)


def _life_utility(carrots: int) -> float:
    if carrots <= 0:
        return -700.0
    return 55.0 + 20.0 * carrots


def _round_loss(round_no: int) -> int:
    return 1 if round_no == 1 else (2 if round_no <= 3 else 3)


def _projected_score(game, p) -> int:
    """按结算类祝福和当前手牌/牌库估计停牌后的最终点数。"""
    total = p.total_points()
    extra = p.extra_points
    for bid in p.boons:
        if bid == "R23":
            extra += (len(p.hand) // 5) * 2
        elif bid == "R26" and len(p.hand) >= 15:
            extra += 10
        elif bid == "R41" and sum(1 for c in p.hand if is_portrait(c)) >= 2:
            extra += 3
        elif bid == "R46" and len(p.hand) == 3 and sorted(c.rank for c in p.hand) == ["J", "K", "Q"]:
            total = 66
        elif bid == "R54" and total == 21:
            total = 42
        elif bid == "R66":
            extra += len(p.draw_pile) // 3
        elif bid == "R73" and p.hand and game._all_same_suit(p.hand):
            extra += 6
        elif bid == "R81":
            extra += game._max_distinct_suits(p.hand)
    return total + extra


class DeepSeekStrategy:
    """面向完整局面的启发式期望值 AI。"""

    def __init__(self) -> None:
        # 搜索/评估的少量可调参数；保持独立，方便后续持续调优。
        self.threat_sigma = 2.8
        self.avoid_bust_weight = 1.0
        self.gold_weight = 1.0
        self.perm_limit_weight = 0.7
        self.lookahead_depth = 2

    # ------------------------------------------------------------------
    # 对局决策
    # ------------------------------------------------------------------
    def choose_action(self, game, p) -> str:
        if not p.draw_pile or p.stood or p.busted:
            return "stand"
        threat, active_count = self._threat(game, p)
        baseline_perm = p.perm_limit_mod
        stand_value = self._state_value(game, p, threat, active_count, baseline_perm)
        draw_value = self._expected_draw_value(
            game, p, threat, active_count, baseline_perm, depth=self.lookahead_depth
        )
        if draw_value > stand_value + 0.05:
            return "draw"
        return "stand"

    @staticmethod
    def _threat(game, p):
        """估计其余玩家本轮可能达到的最高最终点数。"""
        best = None
        active_count = 0
        for q in game.players:
            if q is p or not q.alive or q.busted:
                continue
            base = _projected_score(game, q)
            if not q.stood:
                active_count += 1
                soft_total = min(q.limit(), max(18.0, 20.0 + 0.30 * max(0, q.limit() - 21)))
                gain = max(0.0, soft_total - q.total_points())
                base = min(max(base, q.limit() + max(base - q.total_points(), 0)), base + gain)
            if best is None or base > best:
                best = base
        return best, active_count

    def _win_probability(self, score: int, threat: float | None, active_count: int) -> float:
        if threat is None:
            return 1.0
        if active_count == 0:
            return 1.0 if score >= threat else 0.0
        # 多个对手尚未停牌时，最高分的不确定性更大一些。
        sigma = self.threat_sigma
        return 1.0 / (1.0 + math.exp(-(score - threat) / sigma))

    def _state_value(self, game, p, threat, active_count, baseline_perm) -> float:
        loss = _round_loss(game.round_no)
        carrots = max(0, p.carrots)
        rescue_value = sum(
            _RESCUE_VALUE.get(bid, 0.0) for bid in p.boons if bid not in p.used_bust
        )
        if p.busted:
            carrots_after = max(0, carrots - loss)
            gold_reward = game._gold_for(game.round_no, "bust") if carrots_after > 0 else 0
            value = _life_utility(carrots_after)
            if carrots_after > 0:
                value += self.gold_weight * (p.gold + gold_reward)
            # 已触发的救援收益已经由上面推演后的状态体现；这里只保留
            # 本回合未触发的救援祝福的未来选择价值。
            value += 0.35 * rescue_value
        else:
            score = _projected_score(game, p)
            win = self._win_probability(score, threat, active_count)
            alive_after = max(0, carrots - loss)
            value = win * _life_utility(carrots) + (1.0 - win) * _life_utility(alive_after)
            gold_win = game._gold_for(game.round_no, 1)
            gold_lose = sum(game._gold_for(game.round_no, rank) for rank in (2, 3, 4)) / 3.0
            if carrots <= loss:
                # 如果本轮非第一会立即被淘汰，拿不到任何金块，包括已攒下的金块。
                value += self.gold_weight * win * (p.gold + gold_win)
            else:
                gold_reward = win * gold_win + (1.0 - win) * gold_lose
                value += self.gold_weight * (p.gold + gold_reward)
            # 未爆牌的回合保留祝福，仍有未来回合的选择价值。
            value += 0.35 * rescue_value
        value += self.perm_limit_weight * (p.perm_limit_mod - baseline_perm)
        return value

    def _for_draw_profile(self, game, p, profile: tuple):
        clone = game.clone_for_ai()
        cp = clone.players[p.index]
        idx = None
        for i, card in enumerate(cp.draw_pile):
            if _card_profile(card) == profile:
                idx = i
                break
        if idx is None:
            return clone, cp
        chosen = cp.draw_pile.pop(idx)
        cp.draw_pile.insert(0, chosen)
        if "R63" in cp.boons:
            # 决策评估时按完整剩余牌池的分布估计；具体看顶三张的收益由 choose_view_card 处理。
            cp.boons.remove("R63")
        clone._resolve_draw(cp)
        return clone, cp

    def _expected_draw_value(
        self, game, p, threat, active_count, baseline_perm, depth: int | None = None
    ) -> float:
        if depth is None:
            depth = self.lookahead_depth
        counts = Counter(_card_profile(card) for card in p.draw_pile)
        total = sum(counts.values())
        if total == 0:
            return -10**9
        value = 0.0
        for profile, count in counts.items():
            clone, cp = self._for_draw_profile(game, p, profile)
            value += (count / total) * self._continuation_value(
                clone, cp, threat, active_count, baseline_perm, depth - 1
            )
        return value

    def _continuation_value(self, game, p, threat, active_count, baseline_perm, depth: int) -> float:
        """抽到一张牌之后，允许玩家继续抽牌或停牌时的最优期望价值。"""
        stand = self._state_value(game, p, threat, active_count, baseline_perm)
        if p.busted or p.stood or not p.draw_pile or depth <= 0:
            return stand
        draw = self._expected_draw_value(
            game, p, threat, active_count, baseline_perm, depth=depth
        )
        return max(stand, draw)

    def _would_bust_with_card(self, p, card: Card) -> bool:
        value = 1 if card.rank == "A" else card_effective_value(card)
        return p.total_points() + value > p.limit()

    def choose_recall(self, game, p, card: Card) -> bool:
        if not self._would_bust_with_card(p, card):
            return False
        unused = [b for b in ("R96", "R55", "R37", "R44") if b in p.boons and b not in p.used_bust]
        if unused:
            # 有爆牌类祝福时保留，允许其触发；这包括用复生/命结卖血换长期收益的路线。
            return False
        return True

    def choose_view_card(self, game, p, cards: list[Card]) -> int:
        if not cards:
            return 0
        threat, active_count = self._threat(game, p)
        baseline_perm = p.perm_limit_mod
        best_idx = 0
        best_value = -10**9
        for idx, card in enumerate(cards):
            clone, cp = self._for_draw_profile(game, p, _card_profile(card))
            value = self._state_value(clone, cp, threat, active_count, baseline_perm)
            if value > best_value:
                best_value = value
                best_idx = idx
        return best_idx

    # ------------------------------------------------------------------
    # 其他选择
    # ------------------------------------------------------------------
    def choose_suit(self, game, p, bid: str) -> str:
        counts = Counter()
        for card in p.deck:
            for suit in SUITS:
                if card_has_suit(card, suit):
                    counts[suit] += 1
        if not counts:
            return "spade"
        return max(SUITS, key=lambda s: (counts[s], -SUITS.index(s)))

    def _card_quality(self, game, p, card: Card) -> float:
        value = float(_point_value(card))
        boons = set(p.boons)
        if card.enchant is not None:
            if card.enchant == "gold":
                value += 4.0
            elif card.enchant == "kingdom":
                value += 2.6
            elif card.enchant == "colorful":
                value += 1.0 + (0.6 if boons & {"R81", "R82", "R83", "R73", "R75"} else 0.0)
            elif card.enchant == "recall":
                value += 0.9
        if "R32" in boons and is_numeric(card):
            value += 4.0
        if "R36" in boons and is_numeric(card) and card_effective_value(card) >= 8:
            value += 2.0
        if "R27" in boons and is_numeric(card):
            value += 0.9 if card_effective_value(card) <= 4 else -0.4
        if "R25" in boons:
            value += 0.4 if any(c.rank == card.rank for c in p.deck) else 0.0
        if "R54" in boons and card.rank == "A":
            value += 0.4
        if boons & _SEVEN_BOONS and is_seven(card):
            value += 2.2
        if boons & _PORTRAIT_BOONS and is_portrait(card):
            value += 1.4 + 0.25 * len(boons & _PORTRAIT_BOONS)
            if "R45" in boons and card.enchant is None:
                value += 1.2
        if "R72" in boons or "R74" in boons:
            chosen = p.suit_choices.get("R72") or p.suit_choices.get("R74")
            if chosen and card_has_suit(card, chosen):
                value += 1.4
        if "R76" in boons:
            chosen = p.suit_choices.get("R76")
            if chosen and card_has_suit(card, chosen):
                value += 0.8
        if "R73" in boons or "R75" in boons or "R71" in boons:
            counts = Counter(c.suit for c in p.deck if c.enchant != "colorful")
            if counts:
                top = max(counts, key=counts.get)
                if card_has_suit(card, top):
                    value += 0.7
        if "R81" in boons and card.enchant == "colorful":
            value += 1.5
        if "R82" in boons and (card_has_suit(card, "heart") or card_has_suit(card, "diamond")):
            value += 0.6
        if "R83" in boons and (card_has_suit(card, "spade") or card_has_suit(card, "club")):
            value += 0.6
        for bid, suit in (("R84", "heart"), ("R85", "spade"), ("R86", "diamond"), ("R87", "club")):
            if bid in boons and card_has_suit(card, suit):
                value += 0.5
        if "R61" in boons:
            value += 0.12 * value
        if "R64" in boons and len(p.deck) >= 12 and card.rank == "A":
            value += 1.0
        return value

    def choose_add_pack_card(self, game, p, cards: list[Card]) -> int | None:
        if not cards:
            return None
        return max(range(len(cards)), key=lambda i: self._card_quality(game, p, cards[i]))

    def _operation_gain(self, game, p, card: Card, op: str) -> float:
        current = self._card_quality(game, p, card)
        if op == "delete":
            return 7.0 - current
        candidate = Card(
            card.rank, card.suit, card.enchant, card.value_mod, card.temporary,
            copied=card.copied,
        )
        if op == "to_A":
            candidate.rank = "A"
            candidate.value_mod = 0
        elif op == "to_7":
            candidate.rank = "7"
            candidate.value_mod = 0
        elif op.startswith("to_"):
            suit = op[3:]
            if suit in SUITS:
                candidate.suit = suit
            else:
                return -100.0
        elif op.startswith("enchant_"):
            enchant = op.split("_", 1)[1]
            candidate.enchant = enchant
        else:
            return -100.0
        return self._card_quality(game, p, candidate) - current

    def choose_operation(self, game, p, cards: list[Card], options: list[str]):
        best_gain = 0.25
        best = (None, None)
        for idx, card in enumerate(cards):
            for op in options:
                gain = self._operation_gain(game, p, card, op)
                if gain > best_gain:
                    best_gain = gain
                    best = (idx, op)
        return best

    def choose_delete_cards(self, game, p, cards: list[Card], count: int, reason: str) -> list[int]:
        ranked = sorted(
            range(len(cards)),
            key=lambda i: self._card_quality(game, p, cards[i]),
        )
        return ranked[:count]

    # ------------------------------------------------------------------
    # 商店
    # ------------------------------------------------------------------
    def _boon_value(self, game, p, bid: str) -> float:
        value = _BOON_BASE.get(bid, 4.0)
        boons = set(p.boons)
        remaining = min(7.0, max(1.0, p.carrots / max(1.0, _round_loss(game.round_no))))
        if bid in _SLOW_BOONS:
            value *= min(1.15, 0.60 + 0.10 * remaining)
        if game.round_no >= 6 and bid in _SLOW_BOONS:
            value -= 0.25
        if bid in ("R37", "R96", "R55", "R44") and p.carrots <= 4:
            value += 0.9
        if bid == "R31":
            value += 0.35 * len(boons & _CARD_VOLUME)
        if bid == "R61":
            value += 0.35 * len(boons & {"R31", "R64", "R65", "R43", "R24"})
        if bid == "R64":
            if len(p.deck) < 12:
                value -= 0.9
            value += 0.45 if "R61" in boons else 0.0
        if bid == "R63" and len(p.deck) < 12:
            value -= 1.0
        if bid == "R65":
            value += 0.10 * len(p.deck)
        if bid == "R32" and "R35" in boons:
            value += 0.8
        if bid == "R35" and "R32" in boons:
            value += 1.0
        if bid in ("R33", "R93", "R94") and "R99" in boons:
            # 孤注一掷后金块收入被封锁，金块类祝福要么失效，要么继续扣钱。
            value = 0.2
        if bid == "R99":
            value += 0.4 if boons & {"R37", "R96", "R55", "R44"} else 0.0
            income_boons = boons & {"R33", "R93", "R94"}
            value -= 1.8 * len(income_boons)
            if "R33" in boons:
                value -= 1.0
            if game.round_no <= 3:
                value -= 1.8
            elif game.round_no >= 6:
                value += 0.4
        if bid in _PORTRAIT_BOONS:
            value += 0.45 * len(boons & _PORTRAIT_BOONS)
            if sum(1 for c in p.deck if is_portrait(c)) >= 4:
                value += 0.4
            if bid in ("R41", "R43", "R45", "R47") and sum(1 for c in p.deck if is_portrait(c)) >= 6:
                value += 0.4
        if bid in _SEVEN_BOONS:
            value += 0.35 * len(boons & _SEVEN_BOONS)
            if sum(1 for c in p.deck if is_seven(c)) >= 3:
                value += 0.45
            if bid == "R56" and not (boons & _SEVEN_BOONS):
                value -= 0.8
        if bid in _SUIT_BOONS:
            value += 0.18 * len(boons & _SUIT_BOONS)
            counts = Counter(c.suit for c in p.deck if c.enchant != "colorful")
            colorful = sum(1 for c in p.deck if c.enchant == "colorful")
            if counts and len(p.deck):
                top_frac = max(counts.values()) / max(1, len(p.deck))
                if bid in ("R73", "R75") and top_frac >= 0.45:
                    value += 1.0
            if bid == "R81" and len(counts) >= 3:
                value += 0.5
            if bid in ("R82", "R83") and (colorful or "R81" in boons):
                value += 0.5
            if bid in ("R84", "R85", "R86", "R87"):
                suit = {"R84": "heart", "R85": "spade", "R86": "diamond", "R87": "club"}[bid]
                if sum(1 for c in p.deck if card_has_suit(c, suit)) >= 3:
                    value += 0.4
        if bid in ("R37", "R96", "R55", "R44"):
            value += 0.55 * len(boons & {"R37", "R96", "R55", "R44"})
            if "R99" in boons:
                value += 0.25
        if bid == "R95":
            value -= 1.2 * len(boons & {"R21", "R23", "R26"})
            value -= 0.35 * len(boons & {"R41", "R43", "R47", "R73", "R81", "R84", "R85", "R86", "R87"})
            value += 0.25 * len(boons & _DRAW_DEPENDENT)
        if bid in ("R21", "R23", "R26") and "R95" in boons:
            value = 0.2
        if bid in {"R41", "R43", "R47", "R73", "R81", "R84", "R85", "R86", "R87"} and "R95" in boons:
            value -= 0.4
        if bid == "R26" and ({"R24", "R61"} & boons):
            value += 0.8
        if bid == "R24" and ({"R26", "R23", "R21"} & boons):
            value += 0.4
        # 版本权重系统让同类祝福更容易被刷到；在保留原有估值的前提下，
        # 对已拥有同类祝福的后续同类别牌给少量正向协同，避免硬改原策略。
        category = BOON_CATEGORY_BY_ID.get(bid)
        if category:
            owned_category = sum(
                1
                for owned in p.boons
                if BOON_CATEGORY_BY_ID.get(owned) == category
            )
            if owned_category:
                enablers = {
                    "同花": {"R71", "R74"},
                    "彩花": {"R81"},
                    "777": {"R51", "R52", "R54"},
                    "肖像牌": {"R41", "R43"},
                }.get(category)
                enabled = (
                    enablers is None
                    or bid in enablers
                    or bool(set(p.boons) & enablers)
                )
                if enabled:
                    if category in {"同花", "彩花", "777", "肖像牌"}:
                        value += min(1.0, 0.28 * owned_category)
                    elif category == "大牌组":
                        value += min(0.70, 0.20 * owned_category)
                    else:
                        value += min(0.30, 0.08 * owned_category)
        return value

    def _buy_threshold(self, game, p, offer) -> float:
        price = game.offer_price(p, offer)
        if price <= 3:
            threshold = 4.8
        elif price <= 6:
            threshold = 5.4
        else:
            threshold = 6.5
        if offer.key in EXTRA_BOONS:
            threshold += 0.3
        if game.round_no >= 6:
            threshold += 0.3
        if offer.key not in EXTRA_BOONS and p.base_count() == 3:
            threshold -= 0.3
        return threshold

    def _boon_offers(self, game, p):
        for i, offer in enumerate(p.shop_slots):
            if offer is not None and offer.kind == "boon":
                yield i, offer

    def _can_make_boon_offer(self, p) -> bool:
        return p.base_count() < 4 or p.extra_count() < 2

    def _should_refresh(self, game, p, refreshed: int) -> bool:
        if not self._can_make_boon_offer(p):
            return False
        cost = game.refresh_cost(p)
        if refreshed == 0 and p.refresh_count == 0:
            return True
        if refreshed >= 2:
            return False
        # 是否还有值得买的祝福（含暂时买不起的）
        for _, offer in self._boon_offers(game, p):
            price = game.offer_price(p, offer)
            if game._validate_purchase(p, offer, price):
                if self._boon_value(game, p, offer.key) >= self._buy_threshold(game, p, offer):
                    return False
            elif self._boon_value(game, p, offer.key) >= self._buy_threshold(game, p, offer) + 0.6:
                return False
        if refreshed >= 1:
            if p.gold < cost + 3:
                return False
            # 预计下一次能买的祝福最低价格
            if p.base_count() < 4:
                min_price = 3 if p.discount_available else 6
            elif p.extra_count() == 0:
                min_price = 6 if p.discount_available else 10
            else:
                min_price = 10
            if p.gold - cost < min_price:
                return False
        return True

    def play_shop(self, game, p) -> None:
        refreshed = 0
        loops = 0
        while loops < 30 and p.purchase_count < 15:
            loops += 1
            choices = []
            for idx, offer in self._boon_offers(game, p):
                if offer.kind != "boon":
                    continue
                price = game.offer_price(p, offer)
                if not game._validate_purchase(p, offer, price):
                    continue
                value = self._boon_value(game, p, offer.key)
                threshold = self._buy_threshold(game, p, offer)
                if value >= threshold:
                    choices.append((value - 0.32 * price, idx, value))
            if choices:
                choices.sort(reverse=True)
                _, idx, _ = choices[0]
                if game.buy_offer(p.index, idx):
                    continue
                break
            if self._should_refresh(game, p, refreshed):
                if game.refresh_shop(p.index):
                    refreshed += 1
                    continue
                break
            break

        # 买不起但估值高的祝福可以免费锁定，留到下一轮。
        lock_choice = None
        for idx, offer in self._boon_offers(game, p):
            if offer.locked:
                continue
            price = game.offer_price(p, offer)
            value = self._boon_value(game, p, offer.key)
            if value < self._buy_threshold(game, p, offer) + 0.8:
                continue
            if p.gold >= price:
                continue
            if offer.key in EXTRA_BOONS and (p.base_count() < 4 or p.extra_count() >= 2):
                continue
            if offer.key not in EXTRA_BOONS and p.base_count() >= 4:
                continue
            if lock_choice is None or value > lock_choice[0]:
                lock_choice = (value, idx)
        if lock_choice is not None:
            game.toggle_lock(p.index, lock_choice[1])

        # 剩余金块购买卡包。优先加牌包，再考虑操作包。
        for _ in range(15):
            if p.purchase_count >= 15:
                break
            add_indices = [
                i for i, o in enumerate(p.shop_slots)
                if o is not None and o.kind == "add_pack" and p.gold >= 1
            ]
            if add_indices:
                add_indices.sort(key=lambda i: -self._pack_type_priority(p, p.shop_slots[i].key))
                if game.buy_offer(p.index, add_indices[0]):
                    continue
            break
        for _ in range(15):
            if p.purchase_count >= 15 or p.gold < 2:
                break
            op_indices = [
                i for i, o in enumerate(p.shop_slots)
                if o is not None and o.kind == "op_pack" and p.gold >= 2
            ]
            if not op_indices:
                break
            if not game.buy_offer(p.index, op_indices[0]):
                break

    @staticmethod
    def _pack_type_priority(p, pack_type: str) -> float:
        boons = set(p.boons)
        priority = 1.0
        if pack_type == "enhanced":
            priority += 2.0
        if pack_type == "portrait" and boons & _PORTRAIT_BOONS:
            priority += 2.0
        if pack_type in SUITS and boons & _SUIT_BOONS:
            priority += 1.4
        if pack_type in ("small", "big") and ({"R32", "R36", "R27"} & boons):
            priority += 1.2
        if pack_type == "big" and boons & _SEVEN_BOONS:
            priority += 0.7
        if pack_type == "portrait" and "R61" in boons:
            priority += 0.3
        if "R62" in boons:
            priority += 0.8
        return priority


_DEEPSEEK = DeepSeekStrategy()
_GPT = GPTStrategy()


def get_strategy(kind: str):
    if kind == "gpt":
        return _GPT
    return _DEEPSEEK
