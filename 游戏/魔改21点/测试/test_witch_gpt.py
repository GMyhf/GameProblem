"""GPT 决策、真实引擎结算、房间入口及回放的回归测试。"""
from __future__ import annotations

import itertools
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

GAMES = Path(__file__).resolve().parents[2]
for folder in ("魔改21点", "领土对决"):
    path = str(GAMES / folder / "代码")
    if path not in sys.path:
        sys.path.insert(0, path)

import witch_engine as we
from witch_ai import get_strategy
from witch_gpt import GPTStrategy, _score, _top_three


def card(rank, suit="spade", enchant=None):
    return we.Card(str(rank), suit, enchant)


def with_rival(score=20):
    game = we.WitchGame(["gpt"]*4, seed=5400)
    game.phase, game.round_no = "duel", 4
    for q in game.players[1:]:
        q.points_base, q.stood = score, True
    return game, game.players[0]


def finish(game):
    game.start_game()
    for _ in range(1200):
        if game.game_over:
            return
        if game.phase == "duel":
            game.resolve_cycle()
        elif game.phase == "round_over":
            game.advance_round()
        elif game.phase == "shop":
            game.complete_shop_phase()
        else:
            raise AssertionError(game.phase)
    raise AssertionError("Game exceeded test bound")


class GPTTests(unittest.TestCase):
    def setUp(self):
        self.ai = get_strategy("gpt")

    def test_room_launches_mixed_seats(self):
        # 复用真实开局函数，跳过窗口绘制，不需要显示器、网络或按键操作。
        from witch_ui import WitchSession, WITCH_RULES_TEXT
        session = WitchSession.__new__(WitchSession)
        session._seats = ["human","gpt","deepseek","gpt"]
        session._provider = we.DecisionProvider()
        session._dispatch_phase = Mock()
        session._start_game()
        self.assertEqual(session._phase, "duel")
        self.assertEqual([p.name for p in session._game.players],
                         ["玩家","GPT 2","DeepSeek 3","GPT 4"])
        self.assertIn("GPT", WITCH_RULES_TEXT)
        self.assertTrue(session._game.record_replay)
        session._dispatch_phase.assert_called_once()

    def test_two_or_more_gpt_players_and_replay(self):
        self.assertIsInstance(self.ai, GPTStrategy)
        for seed in (17, 103, 325):
            g = we.WitchGame(["gpt"] * 4, seed=seed, record_replay=True)
            finish(g)
            self.assertTrue(g.winners)
            self.assertEqual(g.replay_frames[-1]["kind"], "game_over")
            self.assertTrue(any(f["kind"] == "shop_buy" for f in g.replay_frames))
            for p in g.players:
                self.assertEqual(p.name, f"GPT {p.index+1}")
                self.assertLessEqual(p.base_count(), 4)
                self.assertLessEqual(p.extra_count(), 2)
                self.assertEqual(len(p.boons), len(set(p.boons)))
                self.assertGreaterEqual(p.gold, 0)
            for bid, left in g.stock.items():
                spent = sum((bid in p.boons) + sum(bool(o and o.key == bid) for o in p.shop_slots)
                            for p in g.alive_players())
                self.assertEqual(left+spent, 2)

    def test_reproducible_full_game(self):
        results = []
        for _ in range(2):
            g = we.WitchGame(["gpt"]*4,seed=143)
            finish(g)
            results.append((g.log,g.final_ranks))
        self.assertEqual(*results)

    def test_secret_order_rng_and_input_isolation(self):
        g = we.WitchGame(["gpt"]*4,seed=13)
        g.start_game()
        p = g.players[0]
        for bid in ["R24","R61","R72","R37","R96"]:
            g._acquire_boon(p,bid)
        p.draw_pile.extend([card(9,"club","recall"),card("A","heart","kingdom")])
        decisions = set()
        for i in range(5):
            g.rng.seed(i)
            for player in g.players:
                g.rng.shuffle(player.draw_pile)
            before = (g.snapshot_state(),g.rng.getstate(),list(g.log))
            decisions.add(self.ai.choose_action(g,p))
            self.assertEqual(before,(g.snapshot_state(),g.rng.getstate(),g.log))
        self.assertEqual(len(decisions),1)

    def test_stand_if_safe_tie_and_chase_if_behind(self):
        game,p = with_rival(22)
        p.points_base = 19
        p.extra_points = 3
        p.draw_pile = [card(10),card(2)]
        self.assertEqual(self.ai.choose_action(game,p),"stand")
        p.extra_points = 2
        p.carrots = 1
        self.assertEqual(self.ai.choose_action(game,p),"draw")
        p.draw_pile = []
        self.assertEqual(self.ai.choose_action(game,p),"stand")

    def test_avoid_certain_bust_and_take_real_rescue(self):
        game,p = with_rival(20)
        p.points_base = 18
        p.draw_pile = [card(6)]
        self.assertEqual(self.ai.choose_action(game,p),"stand")
        p.boons = ["R55"]
        self.assertEqual(self.ai.choose_action(game,p),"draw")
        p.used_bust.add("R55")
        self.assertEqual(self.ai.choose_action(game,p),"stand")

    def test_three_card_choice_and_probability(self):
        game,p = with_rival(35)
        p.points_base = 14
        p.boons = ["R54","R63"]
        p.draw_pile = [card(5) for _ in range(9)]
        self.assertEqual(self.ai.choose_view_card(game,p,[card(6),card(9),card(7)]),2)
        vals = [1., 1., -4., 3., 5., 7.]
        maxima = [max(t) for t in itertools.combinations(vals,3)]
        self.assertAlmostEqual(_top_three(vals),sum(maxima)/len(maxima))

    def test_settlement_order(self):
        for bids,score in [(["R54","R56"],28),(["R56","R54"],42),(["R54","R92"],45)]:
            game,p = with_rival()
            p.boons = bids
            p.hand = [card(10),card(4),card(7)]
            p.points_base = 21
            p.extra_points = 3 if "R92" in bids else 0
            self.assertEqual(_score(p)[0],score)
            game._settlement_triggers(p)
            self.assertEqual(p.final_score(),score)

    def test_recall_revalues_aces_and_rescue_conditions(self):
        g,p = with_rival()
        h = card(6,"spade","recall")
        p.hand = [card("A"),card(8),h]
        p.points_base = 8
        p.ace_values = {p.hand[0].uid:11}
        self.assertFalse(self.ai.choose_recall(g,p,h))
        p.points_base = 19
        p.boons = ["R55","R44"]
        self.assertTrue(self.ai.choose_recall(g,p,h))

    def test_cards_legal_and_suit_sensitive(self):
        g,p = with_rival()
        p.deck = [card(8,"heart"),card("A","heart"),card(7)]
        self.assertEqual(self.ai.choose_suit(g,p,"R76"),"heart")
        p.boons = ["R72"]
        p.suit_choices["R72"] = "heart"
        self.assertEqual(self.ai.choose_add_pack_card(g,p,p.deck),1)
        self.assertEqual(self.ai.choose_add_pack_card(g,p,[]),None)
        self.assertEqual(self.ai.choose_operation(g,p,[],[]),(None,None))
        self.assertEqual(self.ai.choose_operation(g,p,[card(8)],["to_A"]),(0,"to_A"))
        removed = self.ai.choose_delete_cards(g,p,p.deck,2,"精英化")
        self.assertEqual(len(set(removed)),2)
        self.assertNotIn(1,removed)

    def test_shop_affordable_core_and_expensive_lock(self):
        g,p = with_rival()
        g.phase, g.round_no, p.shop_active = "shop", 2, True
        p.gold = 6
        p.shop_slots = [we.ShopOffer("boon", key) for key in ("R37","R31","R26")]
        for o in p.shop_slots:
            g._reserve_offer(o)
        self.ai.play_shop(g,p)
        self.assertEqual(len(p.boons),1)
        self.assertIn(p.boons[0],("R31","R37"))
        self.assertTrue(any(o and o.locked and o.key in ("R37","R31") for o in p.shop_slots))
        self.assertLessEqual(p.purchase_count,15)
        self.assertGreaterEqual(p.gold,0)


if __name__ == "__main__":
    unittest.main()
