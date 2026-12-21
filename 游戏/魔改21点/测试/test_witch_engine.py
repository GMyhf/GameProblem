"""《魔改21点》引擎规则测试。"""

from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "代码"))

import witch_engine as we  # noqa: E402
import witch_ai as wa  # noqa: E402


class StubProvider(we.DecisionProvider):
    """可预测的人类决策桩。"""

    def __init__(
        self,
        *,
        recall: bool = True,
        add_choice: int | None = 0,
        operation_choice=None,
        view_choice: int = 0,
        delete_choice: list[int] | None = None,
        suit_choice: str = "heart",
    ):
        self.recall = recall
        self.add_choice = add_choice
        self.operation_choice = operation_choice
        self.view_choice = view_choice
        self.view_cards: list[we.Card] = []
        self.delete_choice = delete_choice
        self.delete_calls: list[tuple[list[we.Card], int, str]] = []
        self.suit_choice = suit_choice
        self.cards: list[we.Card] = []

    def choose_recall(self, player, card, game) -> bool:
        return self.recall

    def choose_add_pack_card(self, player, cards, game) -> int | None:
        return self.add_choice

    def choose_operation(self, player, cards, options, game):
        self.cards = list(cards)
        return self.operation_choice if self.operation_choice is not None else (0, options[0])

    def choose_view_card(self, player, cards, game) -> int:
        self.view_cards = list(cards)
        return self.view_choice

    def choose_suit(self, player, boon_id, game) -> str:
        return self.suit_choice

    def choose_delete_cards(self, player, cards, count, reason, game) -> list[int]:
        self.delete_calls.append((list(cards), count, reason))
        if self.delete_choice is not None:
            return list(self.delete_choice)[:count]
        return list(range(min(count, len(cards))))


def make_game(seed: int = 0, *, provider: we.DecisionProvider | None = None, kinds: list[str] | None = None):
    game = we.WitchGame(kinds or ["ai", "ai", "ai", "ai"], seed=seed, provider=provider)
    game.start_game()
    return game


def stock_ok(game: we.WitchGame) -> bool:
    """每个基础祝福：库存 + 存活玩家持有数 + 商店占用数 == 2。"""
    owned: Counter[str] = Counter()
    reserved: Counter[str] = Counter()
    for p in game.players:
        if not p.alive:
            continue
        for bid in p.boons:
            if bid in we.BASE_BOONS:
                owned[bid] += 1
        for offer in p.shop_slots:
            if offer is not None and offer.kind == "boon" and offer.key in we.BASE_BOONS:
                reserved[offer.key] += 1
    return all(game.stock[b] + owned[b] + reserved[b] == 2 for b in we.BASE_BOONS)


class EngineCoreTests(unittest.TestCase):
    def test_initial_resources_and_decks(self) -> None:
        game = we.WitchGame(["ai", "ai", "ai", "ai"], seed=1)
        self.assertEqual(len(game.players), 4)
        self.assertEqual(game.phase, "setup")
        for p in game.players:
            self.assertEqual(p.carrots, 10)
            self.assertEqual(p.gold, 3)
            self.assertEqual(len(p.deck), 10)
            self.assertEqual(p.boons, [])
        cards = [card for p in game.players for card in p.deck]
        identities = {(c.rank, c.suit) for c in cards}
        self.assertEqual(len(identities), 40)
        self.assertEqual(len({c.uid for c in cards}), 40)

    def test_boon_pool_counts_and_bust_order(self) -> None:
        self.assertEqual(len(we.BASE_BOONS), 51)
        self.assertEqual(len(we.EXTRA_BOONS), 4)
        self.assertEqual(len(we.BOON_NAMES), 55)
        self.assertEqual(we.BUST_BOONS_ORDER, ("R96", "R55", "R37", "R44"))
        self.assertEqual(set(we.EXTRA_BOONS), {"R95", "R96", "R98", "R99"})

    def test_aces_auto_adjust_on_limit_change(self) -> None:
        game = make_game(seed=2)
        p = game.players[0]
        p.hand = [we.Card("10", "spade"), we.Card("A", "heart")]
        p.points_base = 10
        p.ace_values = {}
        p.perm_limit_mod = 0
        p.round_limit_mod = 0
        game._optimize_aces(p)
        self.assertEqual(p.total_points(), 21)
        self.assertEqual(set(p.ace_values.values()), {11})

        game._change_limit(p, -1)
        self.assertEqual(p.limit(), 20)
        self.assertEqual(p.total_points(), 11)
        self.assertEqual(set(p.ace_values.values()), {1})

        game._change_limit(p, 2)
        self.assertEqual(p.limit(), 22)
        self.assertEqual(p.total_points(), 21)

        p.hand = [we.Card("A", "spade"), we.Card("A", "club")]
        p.points_base = 10
        p.ace_values = {}
        p.perm_limit_mod = 0
        p.round_limit_mod = 0
        game._optimize_aces(p)
        self.assertEqual(p.total_points(), 12)  # 两个 A 若任一取 11 都会超过 21
        game._change_limit(p, 8)
        self.assertEqual(p.limit(), 29)
        self.assertEqual(p.total_points(), 22)

    def test_gold_and_loss_tables(self) -> None:
        expected = {
            1: {"bust": 3, 1: 6, 2: 5, 3: 4, 4: 4},
            6: {"bust": 5, 1: 8, 2: 7, 3: 6, 4: 6},
            7: {"bust": 6, 1: 9, 2: 8, 3: 7, 4: 7},
            8: {"bust": 7, 1: 10, 2: 9, 3: 8, 4: 8},
        }
        game = we.WitchGame(["ai"] * 4, seed=0)
        for rnd, table in expected.items():
            for rank, gold in table.items():
                self.assertEqual(game._gold_for(rnd, rank), gold)
        self.assertEqual([game._loss_for(1), game._loss_for(2), game._loss_for(3), game._loss_for(4)], [1, 2, 2, 3])


class BustRuleTests(unittest.TestCase):
    def _bust_draw(self, boons: list[str], points_base: int, limit_mod: int, card: we.Card) -> we.WitchGame:
        game = make_game(seed=10)
        p = game.players[0]
        p.boons = list(boons)
        p.deck = []
        p.draw_pile = [card]
        p.hand = []
        p.points_base = points_base
        p.ace_values = {}
        p.perm_limit_mod = limit_mod
        p.round_limit_mod = 0
        p.extra_points = 0
        p.carrots = 10
        p.gold = 3
        p.busted = False
        p.stood = False
        p.used_bust = set()
        game._resolve_draw(p)
        return game

    def test_bust_boons_all_fire_in_fixed_order(self) -> None:
        game = self._bust_draw(
            ["R44", "R37", "R55", "R96"],  # 获取顺序故意反着写
            points_base=18,
            limit_mod=-6,  # 上限 15，抽 6 点后 24：同时满足 R55 与 R44 的条件
            card=we.Card("6", "spade"),
        )
        p = game.players[0]
        self.assertFalse(p.busted)
        self.assertEqual(p.used_bust, {"R96", "R55", "R37", "R44"})
        log = "\n".join(game.log)
        positions = [log.index(tag) for tag in ("命结", "7的挽歌", "复生", "暴君")]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(p.used_bust, {"R96", "R55", "R37", "R44"})

    def test_bust_conditions_use_initial_snapshot(self) -> None:
        # 25 点超过上限 21，但不满足 R55 的 ≤24，也不满足 R44 的超上限 ≥9。
        game = self._bust_draw(["R55", "R44"], points_base=20, limit_mod=0, card=we.Card("5", "spade"))
        p = game.players[0]
        self.assertTrue(p.busted)
        self.assertEqual(p.used_bust, set())

        # 24 点：R55 可救；上限 21，变为 21。
        game = self._bust_draw(["R55"], points_base=20, limit_mod=0, card=we.Card("4", "spade"))
        p = game.players[0]
        self.assertFalse(p.busted)
        self.assertEqual(p.total_points(), 21)
        self.assertEqual(p.used_bust, {"R55"})

        # 超上限恰好 9 点：R44 可救；本轮上限 +10。
        game = self._bust_draw(["R44"], points_base=21, limit_mod=0, card=we.Card("9", "spade"))
        p = game.players[0]
        self.assertFalse(p.busted)
        self.assertEqual(p.round_limit_mod, 10)
        self.assertEqual(p.used_bust, {"R44"})

        # R96 的无条件免死只把点数变为超出差值；上限 +3 已在获得祝福时
        # 一次性永久加上，这里直接设置祝福列表，所以不会额外加 3。
        game = self._bust_draw(["R96"], points_base=21, limit_mod=0, card=we.Card("5", "spade"))
        p = game.players[0]
        self.assertFalse(p.busted)
        self.assertEqual(p.total_points(), 5)
        self.assertEqual(p.perm_limit_mod, 0)
        self.assertEqual(p.used_bust, {"R96"})

    def test_rebust_same_round_cannot_reuse_used_bust_boon(self) -> None:
        game = self._bust_draw(["R96"], points_base=21, limit_mod=0, card=we.Card("5", "spade"))
        p = game.players[0]
        self.assertFalse(p.busted)
        # 同一轮再次抽牌爆牌：R96 已使用，不能再触发。
        p.points_base = 20
        p.draw_pile = [we.Card("10", "spade")]
        game._resolve_draw(p)
        self.assertTrue(p.busted)


class RecallAndPackTests(unittest.TestCase):
    def test_recall_can_discard_or_keep(self) -> None:
        provider = StubProvider(recall=True)
        game = make_game(seed=11, provider=provider, kinds=["human", "ai", "ai", "ai"])
        p = game.players[0]
        p.boons = []
        p.deck = []
        p.hand = []
        p.draw_pile = [we.Card("7", "spade", "recall")]
        p.points_base = 0
        p.ace_values = {}
        game._resolve_draw(p)
        self.assertEqual(p.hand, [])
        self.assertEqual(p.total_points(), 0)

        provider.recall = False
        game2 = make_game(seed=11, provider=provider, kinds=["human", "ai", "ai", "ai"])
        p2 = game2.players[0]
        p2.boons = []
        p2.deck = []
        p2.hand = []
        p2.draw_pile = [we.Card("7", "spade", "recall")]
        p2.points_base = 0
        p2.ace_values = {}
        game2._resolve_draw(p2)
        self.assertEqual(len(p2.hand), 1)
        self.assertEqual(p2.total_points(), 7)

    def test_add_pack_choice_and_decline(self) -> None:
        provider = StubProvider(add_choice=0)
        game = make_game(seed=12, provider=provider, kinds=["human", "ai", "ai", "ai"])
        p = game.players[0]
        p.boons = ["R61"]
        before = len(p.deck)
        game._buy_add_pack(p, "small")
        # 选中的牌 + 扩军追加的副本。
        self.assertEqual(len(p.deck), before + 2)
        self.assertIn(p.deck[-2].rank, {"2", "3", "4", "5", "6"})
        self.assertEqual((p.deck[-2].rank, p.deck[-2].suit), (p.deck[-1].rank, p.deck[-1].suit))

        provider.add_choice = None
        game2 = make_game(seed=13, provider=provider, kinds=["human", "ai", "ai", "ai"])
        q = game2.players[0]
        q.boons = []
        before = len(q.deck)
        game2._buy_add_pack(q, "big")
        self.assertEqual(len(q.deck), before)

    def test_add_pack_card_pools(self) -> None:
        game = we.WitchGame(["ai"] * 4, seed=0)
        for _ in range(20):
            small = game._make_add_pack_cards("small")
            self.assertTrue(all(c.rank in {"2", "3", "4", "5", "6"} for c in small))
            big = game._make_add_pack_cards("big")
            self.assertTrue(all(c.rank in {"7", "8", "9", "10"} for c in big))
            portrait = game._make_add_pack_cards("portrait")
            self.assertTrue(all(c.rank in {"J", "Q", "K"} for c in portrait))
            suited = game._make_add_pack_cards("heart")
            self.assertTrue(all(c.suit == "heart" for c in suited))
            for cards in (small, big, portrait, suited):
                self.assertEqual(len({(c.rank, c.suit) for c in cards}), 3)
            enhanced = game._make_add_pack_cards("enhanced")
            self.assertTrue(all(c.enchant in we.ENCHANTS for c in enhanced))
            self.assertEqual(len({(c.rank, c.suit) for c in enhanced}), 3)

    def test_operation_pack_options_and_overwrite_enchant(self) -> None:
        provider = StubProvider(operation_choice=(0, "enchant_gold"))
        game = make_game(seed=14, provider=provider, kinds=["human", "ai", "ai", "ai"])
        p = game.players[0]
        self.assertEqual(len(p.deck), 10)
        game._buy_op_pack(p, "enchant")
        self.assertTrue(provider.cards)
        self.assertEqual(provider.cards[0].enchant, "gold")
        self.assertIn(provider.cards[0], p.deck)
        for pack_type in ("random", "change", "enchant"):
            options = game._operation_options(pack_type)
            if pack_type == "random":
                self.assertEqual(len(options), 4)
                self.assertEqual(len(set(options)), 4)
                self.assertTrue(set(options) <= set(we.OPERATIONS))
            else:
                self.assertEqual(len(options), 4)

    def test_operation_pack_weights(self) -> None:
        self.assertEqual(
            we.OP_PACK_WEIGHTS,
            {"random": 1.0, "change": 1.0, "enchant": 1.0},
        )
        self.assertEqual(we.ADD_PACK_WEIGHTS["enhanced"], 0.2)
        for key in ("small", "big", "portrait", "spade", "heart", "club", "diamond"):
            self.assertEqual(we.ADD_PACK_WEIGHTS[key], 1.0)

    def test_r27_changes_card_value_permanently(self) -> None:
        game = make_game(seed=15)
        p = game.players[0]
        p.boons = ["R27"]
        card = we.Card("5", "heart")
        p.deck = [card]
        p.draw_pile = [card]
        p.hand = []
        p.points_base = 0
        p.ace_values = {}
        p.perm_limit_mod = 0
        p.round_limit_mod = 0
        p.extra_points = 0
        game._resolve_draw(p)
        self.assertEqual(card.rank, "4")
        self.assertEqual(card.value_mod, 0)
        self.assertEqual(we.card_effective_value(card), 4)
        self.assertEqual(p.points_base, 4)
        game._reset_round_state(p)
        self.assertEqual(card.rank, "4")
        self.assertEqual(we.card_effective_value(card), 4)


class FirstChoiceRng:
    """测试用随机数：花色/附术取首个，概率判定必中。"""

    def __init__(self, base):
        self.base = base

    def __getattr__(self, name):
        return getattr(self.base, name)

    def choice(self, seq):
        return seq[0]

    def random(self):
        return 0.0

    def randrange(self, n):
        return 0


class TemporaryCardTests(unittest.TestCase):
    def _prepare(self, seed: int, boons: list[str]) -> tuple[we.WitchGame, we.Player]:
        game = make_game(seed=seed)
        p = game.players[0]
        p.boons = list(boons)
        p.draw_pile = [we.Card("2", "spade")]
        p.hand = []
        p.points_base = 0
        p.ace_values = {}
        p.perm_limit_mod = 0
        p.round_limit_mod = 0
        p.extra_points = 0
        p.gold = 3
        p.used_bust = set()
        p.stood = False
        p.busted = False
        p.alive = True
        return game, p

    def test_r24_temp_card_triggers_expand_army_clone(self) -> None:
        game, p = self._prepare(seed=40, boons=["R24", "R61"])
        deck_before = len(p.deck)
        game._resolve_draw(p)
        temporary = [c for c in p.draw_pile if c.temporary]
        self.assertEqual(len(temporary), 2)
        self.assertTrue(all(c.rank == "3" for c in temporary))
        self.assertEqual(temporary[0].suit, temporary[1].suit)
        self.assertEqual(temporary[0].enchant, temporary[1].enchant)
        self.assertEqual(len(p.deck), deck_before)

    def test_r24_temp_card_triggers_recruit_training(self) -> None:
        game, p = self._prepare(seed=41, boons=["R24", "R62"])
        game.rng = FirstChoiceRng(game.rng)
        game._resolve_draw(p)
        self.assertEqual(p.perm_limit_mod, 1)
        self.assertEqual(sum(1 for c in p.draw_pile if c.temporary), 1)

    def test_r24_temp_card_triggers_convergence(self) -> None:
        game, p = self._prepare(seed=42, boons=["R24", "R72"])
        p.suit_choices = {"R72": "spade"}
        game.rng = FirstChoiceRng(game.rng)
        game._resolve_draw(p)
        self.assertEqual(p.perm_limit_mod, 1)
        self.assertEqual(p.gold, 4)
        self.assertEqual(sum(1 for c in p.draw_pile if c.temporary), 1)


class ShopTests(unittest.TestCase):
    def _start_shop(self, seed: int, round_no: int) -> we.WitchGame:
        game = make_game(seed=seed)
        game.round_no = round_no
        game.marker = 0
        game._start_round()
        self.assertEqual(game.phase, "shop")
        return game

    def test_round2_initial_layout_discount_and_refresh(self) -> None:
        game = self._start_shop(seed=20, round_no=2)
        self.assertTrue(stock_ok(game))
        for p in game.players:
            self.assertEqual(len(p.shop_slots), 3)
            self.assertTrue(all(o is not None and o.kind == "boon" for o in p.shop_slots))
            self.assertTrue(all(o.key in we.BASE_BOONS for o in p.shop_slots))

        p = game.players[0]
        p.gold = 10
        slot_idx = next(i for i, o in enumerate(p.shop_slots) if o is not None)
        offer = p.shop_slots[slot_idx]
        self.assertEqual(game.offer_price(p, offer), 3)
        self.assertTrue(game.buy_offer(0, slot_idx))
        self.assertEqual(p.gold, 7)
        self.assertEqual(p.base_count(), 1)
        self.assertEqual(p.purchase_count, 1)
        self.assertFalse(p.discount_available)
        self.assertTrue(stock_ok(game))
        for o in p.shop_slots:
            if o is not None and o.kind == "boon":
                self.assertGreaterEqual(game.offer_price(p, o), 6)

        # 刷新费用 0、1、2……且每轮独立。
        q = game.players[1]
        q.gold = 10
        self.assertTrue(game.refresh_shop(1))
        self.assertEqual(q.gold, 10)
        self.assertTrue(game.refresh_shop(1))
        self.assertEqual(q.gold, 9)
        self.assertTrue(game.refresh_shop(1))
        self.assertEqual(q.gold, 7)
        self.assertTrue(stock_ok(game))

        # 购买件数上限为 15。
        r = game.players[2]
        r.gold = 100
        r.purchase_count = 15
        r_idx = next(i for i, o in enumerate(r.shop_slots) if o is not None)
        gold_before = r.gold
        self.assertFalse(game.buy_offer(2, r_idx))
        self.assertEqual(r.gold, gold_before)

    def test_locked_offer_survives_refresh_and_next_round(self) -> None:
        game = self._start_shop(seed=21, round_no=2)
        p = game.players[0]
        offer = p.shop_slots[0]
        self.assertIsNotNone(offer)
        self.assertTrue(game.toggle_lock(0, 0))
        self.assertTrue(offer.locked)
        self.assertTrue(game.refresh_shop(0))
        self.assertIs(p.shop_slots[0], offer)
        self.assertTrue(offer.locked)
        self.assertTrue(stock_ok(game))

        # 下一轮（第 3 轮）商店为 5 格，锁定商品仍保留。
        game.round_no = 3
        game.marker = 0
        game._start_round()
        self.assertEqual(len(p.shop_slots), 5)
        self.assertIn(offer, p.shop_slots)
        self.assertTrue(offer.locked)
        self.assertTrue(stock_ok(game))

    def test_round3_layouts_with_base_full(self) -> None:
        game = make_game(seed=22)
        game.round_no = 3
        p = game.players[0]
        p.boons = list(we.BASE_BOONS[:4])
        seen_packs_only = False
        seen_extra = False
        for _ in range(80):
            p.shop_slots = []
            game._generate_offers(p)
            offers = [o for o in p.shop_slots if o is not None]
            self.assertEqual(len(offers), 5)
            cats = Counter("extra" if o.key in we.EXTRA_BOONS else o.kind for o in offers if o.kind == "boon")
            cats.update(o.kind for o in offers if o.kind != "boon")
            self.assertEqual(cats["base"], 0)
            self.assertEqual(cats["add_pack"], 3)
            if cats["extra"]:
                seen_extra = True
                self.assertEqual(cats["extra"], 1)
                self.assertEqual(cats["op_pack"], 1)
            else:
                seen_packs_only = True
                self.assertEqual(cats["op_pack"], 2)
        self.assertTrue(seen_packs_only)
        self.assertTrue(seen_extra)

        # 额外祝福已满 2 个时，只会出现 5 个卡包。
        p.boons = list(we.BASE_BOONS[:4]) + ["R98", "R99"]
        for _ in range(20):
            p.shop_slots = []
            game._generate_offers(p)
            offers = [o for o in p.shop_slots if o is not None]
            self.assertEqual(len(offers), 5)
            self.assertEqual(Counter(o.kind for o in offers), Counter({"add_pack": 3, "op_pack": 2}))

    def test_locked_extra_forces_four_packs_plus_extra(self) -> None:
        game = make_game(seed=23)
        game.round_no = 3
        p = game.players[0]
        p.boons = list(we.BASE_BOONS[:4])
        locked_extra = we.ShopOffer("boon", "R95", locked=True)
        p.shop_slots = [locked_extra]
        game._generate_offers(p)
        self.assertIs(p.shop_slots[0], locked_extra)
        offers = [o for o in p.shop_slots if o is not None]
        self.assertEqual(len(offers), 5)
        self.assertEqual(sum(1 for o in offers if o.kind == "add_pack"), 3)
        self.assertEqual(sum(1 for o in offers if o.kind == "op_pack"), 1)
        self.assertEqual(sum(1 for o in offers if o.kind == "boon" and o.key in we.EXTRA_BOONS), 1)

    def test_extra_boons_gated_by_base_count(self) -> None:
        game = make_game(seed=24)
        p = game.players[0]
        p.boons = []
        self.assertEqual(game._eligible_boons(p, extra=True, excluded=set()), [])
        self.assertIsNone(game._make_fresh_boon_offer(p, "R95"))
        p.boons = list(we.BASE_BOONS[:4])
        self.assertTrue(game._eligible_boons(p, extra=True, excluded=set()))

    def test_second_extra_boon_never_gets_discount(self) -> None:
        game = make_game(seed=25)
        game.phase = "shop"
        p = game.players[0]
        p.boons = list(we.BASE_BOONS[:4]) + ["R98"]
        p.discount_available = True
        p.gold = 20
        p.purchase_count = 0
        p.shop_slots = [we.ShopOffer("boon", "R96")]
        p.shop_active = True
        p.shop_done = False
        self.assertEqual(game.offer_price(p, p.shop_slots[0]), 10)
        self.assertEqual(we.boon_price_info("R96", True, 1), (10, False))
        self.assertEqual(we.boon_price_info("R96", True, 0), (6, True))
        self.assertTrue(game.buy_offer(0, 0))
        self.assertEqual(p.gold, 10)
        self.assertIn("R96", p.boons)


class SettlementTests(unittest.TestCase):
    def _prepare(self, seed: int = 30) -> we.WitchGame:
        game = make_game(seed=seed)
        for p in game.players:
            p.boons = []
            p.extra_points = 0
            p.gold = 3
            p.carrots = 10
            p.busted = False
            p.alive = True
            p.eliminated_round = None
            p.elimination_seq = None
        game.round_no = 1
        game.marker = 0
        return game

    def test_tie_rank_and_bust_rewards(self) -> None:
        game = self._prepare(seed=30)
        for p in game.players:
            p.points_base = 0
            p.ace_values = {}
            p.extra_points = 0
        game.players[0].points_base = 15
        game.players[1].points_base = 15
        game.players[2].points_base = 14
        game.players[3].busted = True
        game._settle_round()
        self.assertEqual(game.round_summary["ranks"], {0: 1, 1: 1, 2: 3, 3: "bust"})
        self.assertEqual([p.carrots for p in game.players], [10, 10, 9, 9])
        self.assertEqual([p.gold for p in game.players], [9, 9, 7, 6])
        self.assertEqual(game.phase, "round_over")

    def test_heal_happens_before_carrot_loss_r46(self) -> None:
        game = self._prepare(seed=31)
        p = game.players[0]
        p.boons = ["R46"]
        p.hand = [we.Card("J", "spade"), we.Card("Q", "heart"), we.Card("K", "club")]
        p.points_base = 10
        p.carrots = 9
        for q in game.players[1:]:
            q.points_base = 100
        game._settle_round()
        self.assertEqual(p.total_points(), 66)
        # 9 + 2（恢复上限） - 1（非第一名扣血） = 9。
        self.assertEqual(p.carrots, 9)
        self.assertEqual(game.round_summary["carrot_after"][0], 9)

    def test_single_survivor_ends_game(self) -> None:
        game = self._prepare(seed=32)
        for p in game.players[:3]:
            p.carrots = 1
            p.points_base = 10
        game.players[3].points_base = 20
        game._settle_round()
        self.assertTrue(game.game_over)
        self.assertEqual(game.phase, "game_over")
        self.assertEqual(game.winners, [3])
        self.assertEqual([p.alive for p in game.players], [False, False, False, True])

    def test_eliminated_round_recorded_in_snapshot(self) -> None:
        game = self._prepare(seed=34)
        game.round_no = 3
        game.players[0].carrots = 1
        for p in game.players[1:]:
            p.points_base = 10
        game._settle_round()
        self.assertFalse(game.players[0].alive)
        self.assertEqual(game.players[0].eliminated_round, 3)
        snap = game.snapshot_state()["players"]
        self.assertEqual(snap[0]["eliminated_round"], 3)
        self.assertIsNone(snap[1]["eliminated_round"])

    def test_all_remaining_eliminated_are_co_winners(self) -> None:
        game = self._prepare(seed=33)
        game.round_no = 2
        for p in game.players:
            p.carrots = 2
            p.busted = True
            p.points_base = 0
        game._settle_round()
        self.assertTrue(game.game_over)
        self.assertEqual(sorted(game.winners), [0, 1, 2, 3])
        self.assertEqual(game.final_ranks, {0: 1, 1: 1, 2: 1, 3: 1})


class AIModelTests(unittest.TestCase):
    def test_ai_model_names_and_kinds(self) -> None:
        game = we.WitchGame(["human", "deepseek", "gpt", "ai"], seed=5)
        self.assertEqual(
            [p.ai_kind for p in game.players],
            ["deepseek", "deepseek", "gpt", "deepseek"],
        )
        self.assertEqual(
            [p.name for p in game.players],
            ["玩家", "DeepSeek 2", "GPT 3", "DeepSeek 4"],
        )

    def test_gpt_strategy_is_available(self) -> None:
        game = we.WitchGame(["deepseek", "deepseek", "deepseek", "gpt"], seed=5)
        self.assertIsInstance(wa.get_strategy("deepseek"), wa.DeepSeekStrategy)
        game.start_game()
        self.assertEqual(we.AI_MODEL_SHORT_NAMES["gpt"], "GPT")
        self.assertIsNot(wa.get_strategy("gpt"), wa.get_strategy("deepseek"))
        self.assertIn(wa.get_strategy("gpt").choose_action(game, game.players[3]), {"draw", "stand"})


class SimulationTests(unittest.TestCase):
    def test_all_boons_acquire_without_exception(self) -> None:
        for idx, bid in enumerate(we.BOON_NAMES):
            game = make_game(seed=100 + idx)
            p = game.players[0]
            p.boons = []
            p.deck.extend([we.Card("5", "spade"), we.Card("6", "heart")])
            p.gold = 20
            game._acquire_boon(p, bid)
            self.assertIn(bid, p.boons)

    def test_all_ai_games_finish_and_keep_stock_invariant(self) -> None:
        for seed in range(24):
            game = we.WitchGame(["ai"] * 4, seed=seed)
            game.start_game()
            steps = 0
            while not game.game_over:
                steps += 1
                self.assertLess(steps, 20000, f"seed {seed} 模拟步数异常")
                if game.phase == "duel":
                    game.resolve_cycle()
                elif game.phase == "shop":
                    self.assertTrue(stock_ok(game), f"seed {seed} 商店库存不变量失败")
                    game.complete_shop_phase()
                elif game.phase == "round_over":
                    game.advance_round()
                else:
                    self.fail(f"seed {seed} 出现意料之外的阶段 {game.phase}")
            self.assertTrue(game.winners)
            self.assertTrue(game.game_over)
            self.assertEqual(game.phase, "game_over")
            self.assertTrue(all(1 <= rank <= 4 for rank in game.final_ranks.values()))


class ClarifiedRulesTests(unittest.TestCase):
    def test_permanent_extra_bonuses_survive_round_reset(self) -> None:
        game = make_game(seed=101)
        p = game.players[0]
        p.boons = []
        p.permanent_extra = 0
        p.extra_points = 0
        p.perm_limit_mod = 0
        game._acquire_boon(p, "R23")
        game._acquire_boon(p, "R92")
        self.assertEqual(p.permanent_extra, 5)
        self.assertEqual(p.extra_points, 5)
        game._acquire_boon(p, "R99")
        self.assertEqual(p.permanent_extra, 11)
        self.assertEqual(p.extra_points, 11)
        self.assertEqual(p.perm_limit_mod, 6)
        game._reset_round_state(p)
        self.assertEqual(p.extra_points, 11)

    def test_r96_limit_applied_when_acquired(self) -> None:
        game = make_game(seed=102)
        p = game.players[0]
        p.boons = []
        p.perm_limit_mod = 0
        game._acquire_boon(p, "R96")
        self.assertEqual(p.perm_limit_mod, 3)

    def test_first_draw_is_automatic_each_round(self) -> None:
        game = we.WitchGame(["ai"] * 4, seed=103, record_replay=True)
        game.start_game()
        self.assertEqual(game.phase, "duel")
        self.assertEqual(game.turn_no, 0)
        self.assertTrue(all(len(p.hand) == 1 for p in game.players))
        self.assertEqual(
            sum(1 for f in game.replay_frames if f.get("extra", {}).get("auto")),
            4,
        )
        for p in game.players:
            p.gold = 0
        game.phase = "round_over"
        game.advance_round()
        self.assertEqual(game.phase, "shop")
        game.complete_shop_phase()
        self.assertEqual(game.phase, "duel")
        self.assertTrue(all(len(p.hand) == 1 for p in game.players))

    def test_auto_first_draw_triggers_draw_boons(self) -> None:
        game = we.WitchGame(["ai"] * 4, seed=104)
        game.players[0].boons = ["R22"]
        game.start_game()
        self.assertTrue(all(p.round_limit_mod == 2 for p in game.players))

    def test_r33_draw_loss_only_from_round_reward(self) -> None:
        game = make_game(seed=105)
        p = game.players[0]
        p.boons = ["R33"]
        p.gold = 100
        p.r33_credit = 0
        p.hand = []
        p.points_base = 0
        p.ace_values = {}
        p.perm_limit_mod = 100
        p.round_limit_mod = 0
        p.stood = False
        p.busted = False
        p.used_bust = set()
        p.extra_points = 0
        p.draw_pile = [we.Card("2", "spade") for _ in range(6)]
        game._round_start_triggers(p)
        self.assertEqual(p.gold, 109)
        self.assertEqual(p.r33_credit, 9)
        for _ in range(5):
            game._resolve_draw(p)
        self.assertEqual(p.gold, 100)
        self.assertEqual(p.r33_credit, 0)

    def test_r95_draw_checks_run_before_discard_and_discard_removes_points(self) -> None:
        game = make_game(seed=106)
        p = game.players[0]
        p.boons = ["R95", "R47"]
        p.hand = [we.Card("2", "spade"), we.Card("J", "heart"), we.Card("Q", "club")]
        p.points_base = 22
        p.ace_values = {}
        p.perm_limit_mod = 100
        p.round_limit_mod = 0
        p.extra_points = 0
        p.r47_count = 0
        p.gold = 3
        p.draw_pile = [we.Card("K", "diamond")]
        p.used_bust = set()
        p.busted = False
        p.stood = False
        p.last_draw_suits = None
        p.last_draw_portrait = False
        game._resolve_draw(p)
        self.assertEqual([c.rank for c in p.hand], ["J", "Q", "K"])
        self.assertEqual(p.points_base, 30)
        self.assertEqual(p.r47_count, 0)
        self.assertEqual(p.round_limit_mod, 0)
        self.assertEqual(p.gold, 3)

        p.hand = [we.Card("J", "heart"), we.Card("Q", "club"), we.Card("K", "diamond")]
        p.points_base = 30
        p.round_limit_mod = 0
        p.r47_count = 0
        p.gold = 3
        p.draw_pile = [we.Card("J", "spade")]
        p.used_bust = set()
        p.busted = False
        p.stood = False
        p.last_draw_suits = None
        p.last_draw_portrait = False
        game._resolve_draw(p)
        self.assertEqual([c.rank for c in p.hand], ["Q", "K", "J"])
        self.assertEqual(p.points_base, 30)
        self.assertEqual(p.r47_count, 1)
        self.assertEqual(p.round_limit_mod, 3)
        self.assertEqual(p.gold, 4)

    def test_r56_deletes_hand_cards_and_reduces_score(self) -> None:
        game = make_game(seed=107)
        p = game.players[0]
        seven = we.Card("7", "spade")
        two = we.Card("2", "heart")
        ace = we.Card("A", "club")
        p.boons = ["R56"]
        p.hand = [seven, two, ace]
        p.deck = [seven, two, ace]
        p.draw_pile = []
        p.points_base = 9
        p.ace_values = {ace.uid: 11}
        p.perm_limit_mod = 100
        p.round_limit_mod = 0
        p.extra_points = 0
        p.gold = 0
        p.busted = False
        p.stood = False
        game._settlement_triggers(p)
        self.assertEqual(p.hand, [seven])
        self.assertNotIn(two, p.deck)
        self.assertNotIn(ace, p.deck)
        self.assertEqual(p.points_base, 7)
        self.assertNotIn(ace.uid, p.ace_values)
        self.assertEqual(p.total_points(), 7)

    def test_copy_cards_skip_expand_army_but_trigger_other_gain_boons(self) -> None:
        game = make_game(seed=108)
        p = game.players[0]
        p.boons = ["R61", "R62", "R72"]
        p.suit_choices["R72"] = "heart"
        p.deck = []
        p.gold = 0
        p.perm_limit_mod = 0
        p.round_limit_mod = 0
        game.rng = FirstChoiceRng(game.rng)
        game._gain_card(p, we.Card("5", "heart"))
        self.assertEqual(len(p.deck), 2)
        self.assertEqual(sum(1 for c in p.deck if c.copied), 1)
        self.assertEqual(p.perm_limit_mod, 4)
        self.assertEqual(p.gold, 2)
        p.deck = []
        p.gold = 0
        p.perm_limit_mod = 0
        game._gain_card(p, we.Card("5", "heart"), copied=True)
        self.assertEqual(len(p.deck), 1)
        self.assertTrue(p.deck[0].copied)
        self.assertEqual(p.perm_limit_mod, 2)
        self.assertEqual(p.gold, 1)

    def test_r63_views_top_plus_two_random_and_returns_unchosen(self) -> None:
        provider = StubProvider(view_choice=1)
        game = make_game(seed=109, provider=provider, kinds=["human", "ai", "ai", "ai"])
        p = game.players[0]
        p.boons = ["R63"]
        p.hand = []
        p.deck = []
        p.points_base = 0
        p.ace_values = {}
        p.perm_limit_mod = 100
        p.round_limit_mod = 0
        p.extra_points = 0
        p.gold = 0
        cards = [we.Card(r, "spade") for r in ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]]
        p.draw_pile = list(cards)
        chosen = game._draw_one(p)
        self.assertEqual(len(provider.view_cards), 3)
        self.assertIn(cards[0], provider.view_cards)
        self.assertIs(chosen, provider.view_cards[1])
        self.assertEqual(len(p.draw_pile), 11)
        self.assertNotIn(chosen.uid, {c.uid for c in p.draw_pile})
        self.assertIn(cards[0].uid, {c.uid for c in p.draw_pile})

    def test_r42_and_r64_removal_use_player_choice(self) -> None:
        provider = StubProvider(delete_choice=[1, 0])
        game = make_game(seed=110, provider=provider, kinds=["human", "ai", "ai", "ai"])
        p = game.players[0]
        p.boons = []
        p.deck = [
            we.Card("2", "spade"), we.Card("3", "heart"),
            we.Card("J", "club"), we.Card("Q", "diamond"),
        ]
        game._acquire_boon(p, "R42")
        self.assertEqual(sorted(c.rank for c in p.deck), ["J", "Q"])
        self.assertEqual(len(provider.delete_calls), 1)
        self.assertEqual(len(provider.delete_calls[0][0]), 2)

        provider.delete_choice = [0, 1, 2]
        provider.delete_calls.clear()
        game2 = make_game(seed=111, provider=provider, kinds=["human", "ai", "ai", "ai"])
        p2 = game2.players[0]
        p2.boons = []
        p2.deck = [we.Card(str(2 + (i % 9)), "spade") for i in range(12)]
        first_ids = {id(c) for c in p2.deck[:3]}
        game2._acquire_boon(p2, "R64")
        self.assertEqual(len(p2.deck), 12)
        self.assertEqual(sum(1 for c in p2.deck if c.rank == "A"), 3)
        self.assertFalse(any(id(c) in first_ids for c in p2.deck))
        self.assertEqual(len(provider.delete_calls), 1)

    def test_consumerism_self_purchase_not_triggered(self) -> None:
        game = make_game(seed=112)
        p = game.players[0]
        p.boons = ["R21", "R22", "R24", "R25"]
        p.permanent_extra = 0
        p.extra_points = 0
        p.gold = 100
        p.shop_active = True
        p.shop_done = False
        p.purchase_count = 0
        p.discount_available = True
        p.shop_slots = [we.ShopOffer("boon", "R98")]
        game.phase = "shop"
        game.rng = FirstChoiceRng(game.rng)
        self.assertTrue(game.buy_offer(0, 0))
        self.assertIn("R98", p.boons)
        self.assertEqual(p.permanent_extra, 0)
        p.shop_slots = [we.ShopOffer("add_pack", "small")]
        self.assertTrue(game.buy_offer(0, 0))
        self.assertEqual(p.permanent_extra, 1)
        game._reset_round_state(p)
        self.assertEqual(p.extra_points, 1)

    def test_operation_cards_are_sampled_without_duplicates(self) -> None:
        game = we.WitchGame(["ai"] * 4, seed=113)
        p = game.players[0]
        cards = game._sample_operation_cards(p)
        self.assertEqual(len(cards), 7)
        self.assertEqual(len({id(c) for c in cards}), 7)

    def test_enchant_target_prefers_unenchanted_then_non_target(self) -> None:
        game = make_game(seed=114)
        gold = we.Card("9", "spade", "gold")
        plain = we.Card("8", "heart")
        same = we.Card("7", "club", "recall")
        game.rng = FirstChoiceRng(game.rng)
        chosen = game._enchant_target([same, gold, plain], "recall")
        self.assertIs(chosen, plain)
        self.assertEqual(same.enchant, "recall")
        self.assertEqual(gold.enchant, "gold")
        self.assertEqual(plain.enchant, "recall")

        all_enchanted = [we.Card("2", "spade", "recall"), we.Card("3", "heart", "gold")]
        chosen2 = game._enchant_target(all_enchanted, "recall")
        self.assertIs(chosen2, all_enchanted[1])
        self.assertEqual(all_enchanted[1].enchant, "recall")

        only_same = [we.Card("4", "club", "recall")]
        self.assertIsNone(game._enchant_target(only_same, "recall"))

    def test_r51_settlement_does_not_exclude_sevens(self) -> None:
        game = make_game(seed=115)
        p = game.players[0]
        p.boons = ["R51"]
        p.hand = [we.Card("7", "heart")]
        p.draw_pile = [we.Card("7", "spade"), we.Card("9", "club", "gold")]
        game.rng = FirstChoiceRng(game.rng)
        game._settlement_triggers(p)
        self.assertEqual(p.draw_pile[0].enchant, "recall")
        self.assertEqual(p.draw_pile[1].enchant, "gold")

    def test_r71_suit_change_skips_colorful_cards(self) -> None:
        game = make_game(seed=116)
        p = game.players[0]
        p.boons = ["R71"]
        p.suit_choices["R71"] = "heart"
        colorful = we.Card("4", "spade", "colorful")
        plain = we.Card("5", "club")
        p.deck = [colorful, plain]
        game.rng = FirstChoiceRng(game.rng)
        game._shop_entry_triggers(p)
        self.assertEqual(colorful.suit, "spade")
        self.assertEqual(plain.suit, "heart")


class BoonCategoryWeightTests(unittest.TestCase):
    def test_boon_categories_cover_all_base_boons(self) -> None:
        self.assertEqual(set(we.BOON_CATEGORY_BY_ID), set(we.BASE_BOONS))
        self.assertEqual(len(we.BOON_CATEGORY_BY_ID), len(we.BASE_BOONS))
        self.assertEqual(
            {name: len(ids) for name, ids in we.BOON_CATEGORIES.items()},
            {"常规牌": 8, "同花": 7, "彩花": 7, "777": 6, "肖像牌": 7, "大牌组": 16},
        )
        for extra in we.EXTRA_BOONS:
            self.assertNotIn(extra, we.BOON_CATEGORY_BY_ID)
        self.assertEqual(
            set(we.BOON_CATEGORIES["常规牌"]),
            {"R32", "R33", "R34", "R35", "R91", "R92", "R93", "R94"},
        )
        self.assertEqual(
            set(we.BOON_CATEGORIES["大牌组"]),
            {
                "R21", "R22", "R23", "R24", "R25", "R26", "R27", "R31",
                "R36", "R37", "R61", "R62", "R63", "R64", "R65", "R66",
            },
        )

    def test_boon_offer_weights_follow_owned_categories(self) -> None:
        all_ids = list(we.BASE_BOONS)
        weights = we.boon_offer_weights([], all_ids)
        for bid in all_ids:
            expected = 2.0 if bid in we.BOON_CATEGORIES["常规牌"] else 1.0
            self.assertEqual(weights[bid], expected, bid)

        weights = we.boon_offer_weights(
            ["R71"], [bid for bid in all_ids if bid != "R71"]
        )
        for bid in all_ids:
            if bid == "R71":
                continue
            if bid in we.BOON_CATEGORIES["同花"]:
                expected = 2.0
            elif bid in we.BOON_CATEGORIES["常规牌"]:
                expected = 2.0
            else:
                expected = 1.0
            self.assertEqual(weights[bid], expected, bid)

        weights = we.boon_offer_weights(["R81", "R41", "R51", "R21"], all_ids)
        for category, expected in (
            ("同花", 1.0), ("彩花", 2.0), ("777", 2.0),
            ("肖像牌", 2.0), ("大牌组", 1.5), ("常规牌", 2.0),
        ):
            for bid in we.BOON_CATEGORIES[category]:
                self.assertEqual(weights[bid], expected, (category, bid))

        weights = we.boon_offer_weights(
            ["R71", "R72"], [bid for bid in all_ids if bid not in {"R71", "R72"}]
        )
        self.assertEqual(weights["R73"], 3.0)
        self.assertEqual(weights["R21"], 1.0)
        self.assertEqual(weights["R32"], 2.0)

        weights = we.boon_offer_weights(["R32"], all_ids)
        for bid in all_ids:
            expected = 1.5 if bid in we.BOON_CATEGORIES["常规牌"] else 1.0
            self.assertEqual(weights[bid], expected, bid)

        for owned, expected in (
            (["R32", "R33"], 1.0),
            (["R32", "R33", "R34"], 0.75),
            (["R32", "R33", "R34", "R35"], 0.75),
        ):
            weights = we.boon_offer_weights(owned, all_ids)
            for bid in we.BOON_CATEGORIES["常规牌"]:
                self.assertEqual(weights[bid], expected, (owned, bid))

        weights = we.boon_offer_weights(["R71", "R72", "R73"], all_ids)
        self.assertTrue(
            all(weights[bid] == 3.0 for bid in we.BOON_CATEGORIES["同花"])
        )

        weights = we.boon_offer_weights(["R21", "R22"], all_ids)
        self.assertTrue(
            all(weights[bid] == 2.0 for bid in we.BOON_CATEGORIES["大牌组"])
        )
        self.assertTrue(
            all(weights[bid] == 2.0 for bid in we.BOON_CATEGORIES["常规牌"])
        )

        weights = we.boon_offer_weights(["R71"], list(all_ids) + ["R95"])
        self.assertEqual(weights["R95"], 1.0)

    def test_shop_generation_applies_boon_category_weights(self) -> None:
        from unittest import mock

        game = we.WitchGame(["ai", "ai", "ai", "ai"], seed=202)
        p = game.players[0]
        p.boons = ["R71"]
        seen: list[dict[str, float]] = []
        original = we.weighted_choice

        def spy(rng, weights):
            if set(weights).issubset(set(we.BASE_BOONS)):
                seen.append(dict(weights))
            return original(rng, weights)

        with mock.patch.object(we, "weighted_choice", side_effect=spy):
            game._generate_offers(p)

        self.assertTrue(seen)
        self.assertTrue(
            any(
                any(weights.get(bid) == 2.0 for bid in ("R72", "R73", "R74", "R75", "R76", "R77"))
                for weights in seen
            )
        )


if __name__ == "__main__":
    unittest.main()
