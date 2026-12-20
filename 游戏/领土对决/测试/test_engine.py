"""《领土对决》引擎规则测试。运行: python -B test_engine.py"""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
CODE_DIR = Path(__file__).resolve().parents[1] / "代码"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from territory_engine import (  # noqa: E402
    AI_MODE_NAMES,
    DIRECTIONS,
    TerritoryGame,
    diamond_regions,
    validate_params,
)
from territory_astra import POLICIES, filled, geometry, return_path  # noqa: E402


def blank_game(
    game=None,
    *,
    players=2,
    seats=None,
    b=30,
    t=300,
    round_no=0,
    seed=7,
) -> TerritoryGame:
    if game is None:
        if seats is None:
            seats = [{"kind": "human"} for _ in range(players)]
        if players >= 3 and b == 30:
            b = 40
            t = 400
        game = TerritoryGame(b, t, seats, rng=random.Random(seed))
    game.board.clear()
    for p in game.players:
        p.alive = True
        p.capital = None
        p.piece = None
    game.round_no = round_no
    game.game_over = False
    game.winners = []
    game.end_reason = None
    return game


def setup_player(game, i, *, capital, piece, all_cells=(), temp_cells=()):
    p = game.players[i]
    p.alive = True
    p.capital = capital
    p.piece = piece
    for cell in all_cells:
        game.board[cell] = (i, "all")
    for cell in temp_cells:
        game.board[cell] = (i, "temp")


class ParameterAndSetupTests(unittest.TestCase):
    def test_validate_params(self):
        self.assertTrue(validate_params(2, 30, 300)[0])
        self.assertTrue(validate_params(2, 40, 1000)[0])
        self.assertTrue(validate_params(3, 40, 400)[0])
        self.assertTrue(validate_params(4, 50, 500)[0])
        self.assertFalse(validate_params(2, 29, 300)[0])
        self.assertFalse(validate_params(2, 41, 400)[0])
        self.assertFalse(validate_params(2, 30, 350)[0])
        self.assertFalse(validate_params(2, 30, 1100)[0])
        self.assertFalse(validate_params(2, 30, 200)[0])
        self.assertFalse(validate_params(3, 39, 400)[0])
        self.assertFalse(validate_params(5, 40, 400)[0])

    def test_initial_setup_contract(self):
        regions = diamond_regions(50)
        self.assertEqual([len(r) for r in regions], [13, 13, 13, 13])
        for b in (30, 40, 50):
            for count in (2, 3, 4):
                if count == 2 and b not in (30, 40):
                    continue
                if count >= 3 and b not in (40, 50):
                    continue
                tt = max(300, 10 * b)
                for seed in range(5):
                    seats = [{"kind": "human"} for _ in range(count)]
                    game = TerritoryGame(b, max(tt, 300), seats, random.Random(seed))
                    alive = game.alive_indices()
                    self.assertEqual(alive, list(range(count)))
                    self.assertEqual(len(game.board), count)
                    starts = []
                    for i, p in enumerate(game.players):
                        self.assertTrue(p.alive)
                        self.assertEqual(p.capital, p.piece)
                        self.assertEqual(game.board[p.capital], (i, "all"))
                        starts.append(p.piece)
                        self.assertTrue(
                            any(p.piece in region for region in diamond_regions(b))
                        )
                    self.assertEqual(len(set(starts)), count)
                    for i in range(count):
                        for j in range(i + 1, count):
                            d = abs(starts[i][0] - starts[j][0]) + abs(starts[i][1] - starts[j][1])
                            self.assertGreaterEqual(d, 5)
                    # 未选中的区域不产生任何标记；标记总数等于玩家人数。
                    marked_in_zones = sum(
                        1 for cell in game.board if any(cell in r for r in diamond_regions(b))
                    )
                    self.assertEqual(marked_in_zones, count)


class MovementAndClosureTests(unittest.TestCase):
    def test_move_to_unowned_becomes_temp(self):
        game = blank_game()
        setup_player(game, 0, capital=(1, 1), piece=(5, 5), all_cells=[(1, 1)])
        setup_player(game, 1, capital=(25, 25), piece=(25, 25), all_cells=[(25, 25)])
        game.begin_round()
        game.resolve_round({0: "U", 1: None})
        self.assertEqual(game.players[0].piece, (5, 6))
        self.assertEqual(game.board[(5, 6)], (0, "temp"))
        self.assertEqual(game.board[(1, 1)], (0, "all"))

    def test_closure_converts_temporaries_and_encloses(self):
        game = blank_game()
        ring = [(9, 10), (10, 9), (11, 10), (10, 11)]
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(8, 10),
            all_cells=[(1, 1), *ring],
            temp_cells=[(8, 10), (8, 11)],
        )
        setup_player(game, 1, capital=(25, 25), piece=(25, 25), all_cells=[(25, 25)])
        game.begin_round()
        game.resolve_round({0: "R", 1: None})
        self.assertEqual(game.board[(10, 10)], (0, "all"))
        self.assertEqual(game.board[(8, 10)], (0, "all"))
        self.assertEqual(game.board[(8, 11)], (0, "all"))
        self.assertEqual(game.players[0].piece, (9, 10))
        self.assertEqual(game.players[1].piece, (25, 25))

    def test_closure_without_extra_enclosed_cells_still_converts_temps(self):
        game = blank_game()
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(5, 6),
            all_cells=[(1, 1), (6, 6)],
            temp_cells=[(5, 6)],
        )
        setup_player(game, 1, capital=(25, 25), piece=(25, 25), all_cells=[(25, 25)])
        game.begin_round()
        game.resolve_round({0: "R", 1: None})
        self.assertEqual(game.board[(5, 6)], (0, "all"))
        self.assertEqual(game.players[0].piece, (6, 6))
        self.assertEqual(game.land_count(0), 3)

    def test_board_edge_is_not_a_wall(self):
        # 一条从棋盘上边缘垂下来的自己的格，不能把右侧围成封闭区域。
        game = blank_game()
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(9, 20),
            all_cells=[(1, 1), *([(10, 20)])],
            temp_cells=[(9, 20)],
        )
        setup_player(game, 1, capital=(25, 25), piece=(25, 25), all_cells=[(25, 25)])
        game.begin_round()
        game.resolve_round({0: "R", 1: None})
        self.assertEqual(game.board.get((9, 20)), (0, "all"))
        self.assertNotEqual(game.board.get((11, 20)), (0, "all"))

    def test_stepping_on_opponent_temp_clears_temps_and_cancels_turn(self):
        game = blank_game()
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(5, 5),
            all_cells=[(1, 1)],
            temp_cells=[(5, 5)],
        )
        setup_player(
            game,
            1,
            capital=(20, 20),
            piece=(20, 20),
            all_cells=[(20, 20)],
            temp_cells=[(6, 5), (7, 5)],
        )
        game.begin_round()
        game.resolve_round({0: "R", 1: "U"})
        self.assertEqual(game.players[0].piece, (6, 5))
        self.assertEqual(game.board[(6, 5)], (0, "temp"))
        self.assertIsNone(game.board.get((7, 5)))
        self.assertEqual(game.players[1].piece, (20, 20))
        # B 还没轮到就被送回王城，其行动作废，不能从王城再走到 (20,21)。
        self.assertIsNone(game.board.get((20, 21)))

    def test_stepping_on_opponent_all_keeps_their_temps(self):
        game = blank_game()
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(5, 5),
            all_cells=[(1, 1)],
            temp_cells=[(5, 5)],
        )
        setup_player(
            game,
            1,
            capital=(20, 20),
            piece=(6, 5),
            all_cells=[(20, 20), (6, 5)],
            temp_cells=[(7, 5)],
        )
        game.begin_round()
        game.resolve_round({0: "R", 1: "U"})
        self.assertEqual(game.board[(6, 5)], (0, "temp"))
        self.assertEqual(game.players[1].piece, (20, 20))
        self.assertEqual(game.board.get((7, 5)), (1, "temp"))
        self.assertIsNone(game.board.get((20, 21)))

    def test_crossing_boundary_clears_only_temps(self):
        game = blank_game()
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(1, 5),
            all_cells=[(1, 1), (1, 2)],
            temp_cells=[(1, 5), (2, 5)],
        )
        setup_player(game, 1, capital=(25, 25), piece=(25, 25), all_cells=[(25, 25)])
        game.begin_round()
        game.resolve_round({0: "L", 1: None})
        self.assertEqual(game.players[0].piece, (1, 1))
        self.assertIsNone(game.board.get((1, 5)))
        self.assertIsNone(game.board.get((2, 5)))
        self.assertEqual(game.board[(1, 2)], (0, "all"))
        self.assertEqual(game.land_count(0), 2)

    def test_even_round_order_cancels_unacted_player(self):
        game = blank_game(round_no=2)
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(5, 5),
            all_cells=[(1, 1)],
            temp_cells=[(5, 5), (6, 5)],
        )
        setup_player(
            game,
            1,
            capital=(20, 20),
            piece=(4, 5),
            all_cells=[(20, 20)],
            temp_cells=[(4, 5)],
        )
        game.resolve_round({0: "D", 1: "R"})
        # 偶数回合 B 先动；B 踩到 A 的临时格，A 先被送回王城，行动作废。
        self.assertEqual(game.players[0].piece, (1, 1))
        self.assertEqual(game.players[1].piece, (5, 5))
        self.assertEqual(game.board[(5, 5)], (1, "temp"))
        self.assertEqual(game.board[(4, 5)], (1, "temp"))
        self.assertIsNone(game.board.get((6, 5)))
        self.assertIsNone(game.board.get((2, 1)))


class CapitalAndDeathTests(unittest.TestCase):
    def test_stepping_on_capital_only_marks_it_lost(self):
        game = blank_game()
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(5, 5),
            all_cells=[(1, 1)],
            temp_cells=[(5, 5)],
        )
        setup_player(game, 1, capital=(6, 5), piece=(20, 20), all_cells=[(6, 5), (20, 20)])
        game.begin_round()
        game.resolve_round({0: "R", 1: None})
        self.assertTrue(game.players[1].alive)
        self.assertEqual(game.board[(6, 5)], (0, "temp"))
        self.assertEqual(game.players[1].piece, (20, 20))

    def test_closure_capturing_capital_kills_and_keeps_captured_cells(self):
        game = blank_game()
        ring = [(9, 10), (12, 10), (10, 9), (11, 9), (10, 11), (11, 11)]
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(8, 10),
            all_cells=[(1, 1), *ring],
            temp_cells=[(8, 10)],
        )
        setup_player(
            game,
            1,
            capital=(10, 10),
            piece=(20, 20),
            all_cells=[(10, 10), (20, 20)],
            temp_cells=[(11, 10), (21, 20)],
        )
        game.begin_round()
        game.resolve_round({0: "R", 1: None})
        self.assertFalse(game.players[1].alive)
        self.assertIsNone(game.players[1].piece)
        # 被圈住的王城与临时格在死亡前已变为圈地者的所有格，保持不动。
        self.assertEqual(game.board[(10, 10)], (0, "all"))
        self.assertEqual(game.board[(11, 10)], (0, "all"))
        # 死亡时其余标签格变无主。
        self.assertIsNone(game.board.get((20, 20)))
        self.assertIsNone(game.board.get((21, 20)))

    def test_recapture_capital_via_forced_return(self):
        game = blank_game()
        setup_player(
            game,
            0,
            capital=(1, 1),
            piece=(5, 5),
            all_cells=[(1, 1), (5, 5)],
            temp_cells=[(10, 10), (11, 10)],
        )
        setup_player(
            game,
            1,
            capital=(10, 10),
            piece=(6, 5),
            all_cells=[],
            temp_cells=[(6, 5), (7, 5)],
        )
        # 让 B 的王城暂时处于 A 的临时格；B 本身由两个临时格组成。
        game.board[(10, 10)] = (0, "temp")
        game.begin_round()
        game.resolve_round({0: "R", 1: "U"})
        # A 踩了 B 的临时格：B 失去全部临时格并被传回王城，夺回王城。
        # 这又使 A 失去王城上的临时格，A 被传回自己的王城。
        self.assertEqual(game.players[1].piece, (10, 10))
        self.assertEqual(game.board[(10, 10)], (1, "all"))
        self.assertEqual(game.players[0].piece, (1, 1))
        self.assertIsNone(game.board.get((11, 10)))
        self.assertIsNone(game.board.get((7, 5)))
        self.assertIsNone(game.board.get((10, 11)))  # B 被取消的行动并未执行
        self.assertTrue(game.players[0].alive and game.players[1].alive)


class GameOverTests(unittest.TestCase):
    def test_time_limit_winner_and_tie(self):
        game = blank_game(round_no=299)
        setup_player(game, 0, capital=(1, 1), piece=(1, 1), all_cells=[(1, 1), (2, 1), (3, 1)])
        setup_player(game, 1, capital=(30, 30), piece=(30, 30), all_cells=[(30, 30), (29, 30)])
        game.begin_round()
        self.assertEqual(game.round_no, 300)
        game.resolve_round({0: None, 1: None})
        self.assertTrue(game.game_over)
        self.assertEqual(game.end_reason, "time")
        self.assertEqual(game.winners, [0])

        game2 = blank_game(round_no=299)
        setup_player(game2, 0, capital=(1, 1), piece=(1, 1), all_cells=[(1, 1), (2, 1), (3, 1)])
        setup_player(game2, 1, capital=(30, 30), piece=(30, 30), all_cells=[(30, 30), (29, 30), (28, 30)])
        game2.begin_round()
        game2.resolve_round({0: None, 1: None})
        self.assertTrue(game2.game_over)
        self.assertEqual(game2.end_reason, "time")
        self.assertEqual(game2.winners, [0, 1])

    def test_last_survivor_wins(self):
        game = blank_game(round_no=1)
        setup_player(game, 0, capital=(1, 1), piece=(1, 1), all_cells=[(1, 1)])
        game.players[1].alive = False
        game.players[1].capital = None
        game.players[1].piece = None
        game.resolve_round({0: None})
        self.assertTrue(game.game_over)
        self.assertEqual(game.winners, [0])
        self.assertEqual(game.end_reason, "last")


class AstraTests(unittest.TestCase):
    def test_recall_before_enemy_leaves_forward_base(self):
        seats = [{"kind": "ai", "ai_mode": "normal"}] * 3
        game = blank_game(seats=seats, players=3, b=40, t=400, round_no=318)
        setup_player(game, 0, capital=(4, 37), piece=(9, 24),
                     all_cells=[(4, 37), (9, 24)])
        setup_player(game, 1, capital=(38, 37), piece=(9, 37),
                     all_cells=[(38, 37), (9, 37)])
        setup_player(game, 2, capital=(37, 4), piece=(37, 4), all_cells=[(37, 4)])
        self.assertEqual(game.temp_count(1), 0)
        self.assertEqual(game.choose_ai_action(0), "L")

    def test_policy_switches_on_elimination_and_survives_clone(self):
        seats = [{"kind": "ai", "ai_mode": "normal"}] * 4
        game = TerritoryGame(40, 500, seats, random.Random(186))
        self.assertEqual(len(set(POLICIES.values())), 3)
        for count in (4, 3, 2):
            game.begin_round()
            me = game.players[0]
            old = me.ai_plan
            action = game.choose_ai_action(0)
            self.assertEqual(me.astra_alive, count)
            if old:
                self.assertIsNot(me.ai_plan, old)
            self.assertIn(action, DIRECTIONS)
            game.resolve_round({0: action})
            self.assertEqual(game.clone().players[0].astra_alive, count)
            if count > 2:
                game._kill(count-1)

    def test_fast_fill_matches_engine(self):
        rng = random.Random(313)
        for b in (30, 35, 40, 45, 50):
            game = blank_game(players=2 if b <= 40 else 3, b=b, t=500)
            bits, board, edge = geometry(b)
            for density in (0, .10, .45, .70, 1):
                walls = {c for c in bits if rng.random() < density}
                result = filled(sum(bits[c] for c in walls), board, edge, b+1)
                actual = {c for c, mask in bits.items() if result & mask}
                self.assertEqual(actual, walls | game._enclosed_cells(walls))

    def test_interrupted_path_banks_more_than_a_straight_line(self):
        game = self.duel()
        trail = [(4, y) for y in range(5, 14)]
        setup_player(game, 0, capital=(4, 4), piece=trail[-1], all_cells=[(4, 4)],
                     temp_cells=trail)
        setup_player(game, 1, capital=(27, 25), piece=(27, 25), all_cells=[(27, 25)])
        route = return_path(game, game.players[0], [game.players[1]], {(4, 4)},
                            trail, (4, 4), 15)
        self.assertLessEqual(len(route), 15)
        self.assertEqual(route[-1], (4, 4))
        reverse = {v: k for k, v in DIRECTIONS.items()}
        for x, y in route:
            a, b = game.players[0].piece
            game.resolve_round({0: reverse[x-a, y-b]})
            game.begin_round()
        self.assertGreater(game.land_count(0), 20)
        self.assertEqual(game.temp_count(0), 0)

    def duel(self, round_no=1):
        return blank_game(seats=[{"kind": "ai", "ai_mode": "normal"},
                                 {"kind": "human"}], round_no=round_no)

    def test_name_and_all_legal_board_sizes(self):
        self.assertEqual(AI_MODE_NAMES["normal"], "混合型")
        for n in (2, 3, 4):
            for b in range(30 if n == 2 else 40, 41 if n == 2 else 51):
                seats = [{"kind": "ai", "ai_mode": "normal"}] * n
                game = TerritoryGame(b, 1000, seats, random.Random(b*n))
                game.begin_round()
                before = dict(game.board)
                for i in range(n):
                    with self.subTest(n=n, b=b, i=i):
                        action = game.choose_ai_action(i)
                        self.assertIn(action, DIRECTIONS)
                        p = game.players[i]
                        self.assertEqual(p.ai_plan[-1][1], p.capital)
                        self.assertTrue(all(1 <= x <= b and 1 <= y <= b
                                            for _, (x, y) in p.ai_plan))
                self.assertEqual(game.board, before)

    def test_opening_converts_area_and_clones_independently(self):
        game = self.duel()
        setup_player(game, 0, capital=(3, 4), piece=(3, 4), all_cells=[(3, 4)])
        setup_player(game, 1, capital=(27, 27), piece=(27, 27), all_cells=[(27, 27)])
        game.resolve_round({0: game.choose_ai_action(0)})
        clone = game.clone()
        clone.begin_round()
        clone.choose_ai_action(0)
        self.assertEqual(game.players[0].ai_plan_index, 1)
        for _ in range(80):
            if not game.temp_count(0):
                break
            game.begin_round()
            game.resolve_round({0: game.choose_ai_action(0)})
        self.assertEqual(game.temp_count(0), 0)
        self.assertGreater(game.land_count(0), 100)

    def test_cut_before_opponent_acts(self):
        game = self.duel()
        setup_player(game, 0, capital=(4, 4), piece=(4, 4), all_cells=[(4, 4)])
        setup_player(game, 1, capital=(8, 4), piece=(5, 4), all_cells=[(8, 4)],
                     temp_cells=[(5, 4), (6, 4), (7, 4)])
        game.resolve_round({0: game.choose_ai_action(0), 1: "L"})
        self.assertEqual(game.players[1].piece, (8, 4))
        self.assertEqual(game.temp_count(1), 0)

    def test_teleport_to_recover_capital(self):
        game = self.duel()
        setup_player(game, 0, capital=(4, 4), piece=(30, 10), temp_cells=[(30, 10)])
        setup_player(game, 1, capital=(4, 6), piece=(4, 4), all_cells=[(4, 6)],
                     temp_cells=[(4, 5), (4, 4)])
        game.resolve_round({0: game.choose_ai_action(0)})
        self.assertEqual(game.players[0].piece, (4, 4))
        self.assertEqual(game.board[(4, 4)], (0, "all"))
        self.assertEqual(game.temp_count(1), 0)

    def test_finish_capture_before_chasing(self):
        game = self.duel()
        setup_player(game, 0, capital=(3, 4), piece=(4, 4), all_cells=[(3, 4)],
                     temp_cells=[(4, 4)])
        setup_player(game, 1, capital=(4, 4), piece=(4, 5), temp_cells=[(4, 5)])
        game.resolve_round({0: game.choose_ai_action(0)})
        self.assertEqual(game.winners, [0])

    def test_two_step_capital_capture(self):
        game = self.duel()
        setup_player(game, 0, capital=(4, 4), piece=(5, 4), all_cells=[(4, 4), (5, 4)])
        setup_player(game, 1, capital=(6, 4), piece=(10, 4),
                     all_cells=[(x, 4) for x in range(6, 11)])
        game.resolve_round({0: game.choose_ai_action(0)})
        self.assertTrue(game.players[1].alive)
        self.assertEqual(game.board[(6, 4)], (0, "temp"))
        game.begin_round()
        game.resolve_round({0: game.choose_ai_action(0)})
        self.assertEqual(game.winners, [0])

    def test_last_round_steals_instead_of_returning(self):
        game = self.duel(round_no=300)
        setup_player(game, 0, capital=(4, 4), piece=(5, 4), all_cells=[(4, 4)],
                     temp_cells=[(5, 4)])
        setup_player(game, 1, capital=(7, 4), piece=(7, 4), all_cells=[(6, 4), (7, 4)])
        game.resolve_round({0: game.choose_ai_action(0)})
        self.assertEqual(game.land_count(0), 3)
        self.assertEqual(game.winners, [0])

    def test_last_round_banks_to_guarantee_a_win_against_any_reply(self):
        # 偶数回合 2 号先走。抢 (5,5) 会被对方踩 (5,3) 反制，先封口可保胜。
        game = blank_game(seats=[{"kind": "human"}, {"kind": "ai", "ai_mode": "normal"}],
                          round_no=300)
        setup_player(game, 0, capital=(6, 6), piece=(6, 3),
                     all_cells=[(6, 6), (6, 3), (5, 5), (6, 5)])
        setup_player(game, 1, capital=(4, 4), piece=(5, 4),
                     all_cells=[(4, y) for y in range(1, 5)],
                     temp_cells=[(5, y) for y in range(1, 5)])
        action = game.choose_ai_action(1)
        self.assertEqual(action, "L")
        for response in [None, *DIRECTIONS]:
            sim = game.clone()
            sim.resolve_round({1: action, 0: response})
            self.assertEqual(sim.winners, [1])


class AITests(unittest.TestCase):
    def test_ai_modes_and_clone(self):
        seats = [
            {"kind": "ai", "ai_mode": "advance"},
            {"kind": "ai", "ai_mode": "normal"},
        ]
        for seed in range(3):
            game = TerritoryGame(30, 300, seats, rng=random.Random(seed))
            for _ in range(5):
                game.begin_round()
                actions = {
                    i: game.choose_ai_action(i)
                    for i in range(game.r)
                    if game.players[i].alive
                }
                for action in actions.values():
                    self.assertTrue(action is None or action in DIRECTIONS)
                game.resolve_round(actions)
                if game.game_over:
                    break

    def test_clone_does_not_mutate_original(self):
        seats = [{"kind": "ai", "ai_mode": "steady"}, {"kind": "human"}]
        game = TerritoryGame(30, 300, seats, rng=random.Random(11))
        before = dict(game.board)
        clone = game.clone()
        clone.choose_ai_action(0)
        self.assertEqual(game.board, before)
        self.assertEqual(len(AI_MODE_NAMES), 12)

if __name__ == "__main__":
    unittest.main(verbosity=2)
