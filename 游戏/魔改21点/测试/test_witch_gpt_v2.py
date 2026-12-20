"""验证 V2 的留金、策略隔离、复生时机与跨区间测试。"""
import sys
import unittest
from collections import Counter
from pathlib import Path

GAME = Path(__file__).resolve().parents[1]
for folder in ("代码", "研究"):
    sys.path.insert(0, str(GAME / folder))

import witch_engine as we
from witch_gpt import GPTStrategy
from arena import scattered_seeds, strategy


class GPTV2Tests(unittest.TestCase):
    def test_sample_is_balanced_and_reproducible(self):
        seeds = scattered_seeds(8000, 73182549)
        self.assertEqual(len(set(seeds)), 8000)
        self.assertEqual(seeds[:96], scattered_seeds(96, 73182549))
        counts = Counter(((s - 10_000_000) // 250_000_000, s % 4) for s in seeds)
        self.assertEqual(counts, {(g, seat): 250 for g in range(8) for seat in range(4)})
        with self.assertRaises(ValueError):
            scattered_seeds(31, 1)

    def test_public_lineup_only_and_no_state_leak(self):
        ai = GPTStrategy()
        solo = we.WitchGame(["gpt"] + ["deepseek"] * 3, seed=35)
        mixed = we.WitchGame(["gpt", "human", "gpt", "deepseek"], seed=35)
        mirror = we.WitchGame(["gpt"] * 4, seed=35)
        self.assertIs(ai._style(solo, solo.players[0]), ai)
        self.assertIs(ai._style(mixed, mixed.players[0]), ai)
        other = ai._style(mirror, mirror.players[0])
        self.assertIsNot(ai, other)
        self.assertLess(other.bank, ai.bank)
        self.assertIs(ai._style(solo, solo.players[0]), ai)
        self.assertEqual(ai.weights, {})
        explicit = strategy('{"rush":0.8}', False)
        self.assertIs(explicit._style(mirror, mirror.players[0]), explicit)
        self.assertIsNot(type(strategy("v1", False)), GPTStrategy)

    def test_two_purchases_before_paid_refresh(self):
        game = we.WitchGame(["gpt"] + ["deepseek"] * 3, seed=134)
        hero = game.players[0]
        game.phase, game.round_no, hero.shop_active = "shop", 2, True
        hero.gold = 9
        hero.shop_slots = [we.ShopOffer("boon", k) for k in ("R37", "R31", "R22")]
        for offer in hero.shop_slots:
            game._reserve_offer(offer)
        GPTStrategy().play_shop(game, hero)
        self.assertEqual(set(hero.boons), {"R37", "R31"})
        self.assertEqual(hero.gold, 0)
        self.assertEqual(hero.purchase_count, 2)

    def test_revive_can_buy_a_round_at_exact_loss(self):
        game = we.WitchGame(["gpt"] + ["deepseek"] * 3, seed=371)
        game.round_no, game.phase = 5, "duel"
        p = game.players[0]
        for q in game.players[1:]:
            q.stood, q.points_base = True, 36
        p.boons = ["R37"]
        p.points_base = 20
        p.carrots = game._loss_for(game.round_no)
        p.draw_pile = [we.Card("9", "heart")]
        ai = GPTStrategy()
        before = game.rng.getstate()
        self.assertEqual(ai.choose_action(game, p), "draw")
        self.assertEqual(game.rng.getstate(), before)
        self.assertEqual(p.used_bust, set())
        game._resolve_draw(p)
        game._settle_round()
        self.assertTrue(p.alive)
        self.assertEqual(p.carrots, 1)
        self.assertEqual(p.perm_limit_mod, 2)


if __name__ == "__main__":
    unittest.main()
