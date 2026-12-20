"""破局回归。用公开开局和合成局面，玩家删除本地录像后仍可运行。"""
import unittest
from test_engine import blank_game, setup_player
from enclosure_check import transform
from territory_engine import AI_MODE_NAMES
from stall_lab import Cycles, simulate


def duel(modes=("rush","ambush")):
    g = blank_game(t=700,seats=[dict(kind="ai",ai_mode=m) for m in modes])
    for i,cap in enumerate(((27,3),(5,5))):
        setup_player(g,i,capital=cap,piece=cap,all_cells=[cap])
    return g


def corridor(mode, rotation=0):
    g = duel((mode,"ambush"))
    g.board.clear()
    g.round_no = 182
    def rotate(c):
        return transform(c,30,rotation)
    for i,(cap,pos,xs,ys) in enumerate((
            ((6,6),(10,5),range(6,11),range(4,9)),
            ((17,8),(11,4),range(11,18),range(3,10)))):
        setup_player(g,i,capital=rotate(cap),piece=rotate(pos),
                     all_cells=[rotate((x,y)) for x in xs for y in ys])
    me,e = g.players
    pair = (me.piece,25,0,((e.piece,49,0),))
    alt = (rotate((9,5)),25,0,((rotate((11,5)),49,0),))
    me.astra_alive = 2
    me.recent = (pair,alt,pair,alt)
    me.progress_turn = 140
    me.peak_land = 25
    return g


class BreakoutTests(unittest.TestCase):
    def test_archived_duel_and_live_replacement(self):
        old = simulate(duel(),"66",0)
        self.assertEqual(old[8:13],("129/185",2,178,686,509))
        for version in ("76","77"):
            result = simulate(duel(),version,0)
            self.assertLess(result[12],30)
            self.assertLess(result[13],60)

    def test_every_style_and_orientation_converts_land(self):
        for mode in AI_MODE_NAMES:
            for orientation in range(8):
                with self.subTest(mode=mode,orientation=orientation):
                    g = corridor(mode,orientation)
                    for turn in range(20):
                        g.begin_round()
                        action = g.choose_ai_action(0)
                        if not turn:
                            self.assertIsNotNone(action)
                            self.assertTrue(g.players[0].detour)
                            self.assertEqual(g.players[0].detour,g.clone().players[0].detour)
                        g.resolve_round({0:action})
                        if g.land_count(0)-g.temp_count(0)>25:
                            break
                    self.assertGreater(g.land_count(0)-g.temp_count(0),25)

    def test_forced_return_discards_stale_route(self):
        g=corridor("rush")
        g.begin_round()
        g.choose_ai_action(0)
        p=g.players[0]
        stale=p.detour
        p.piece=p.capital
        g.begin_round()
        g.choose_ai_action(0)
        self.assertTrue(stale)
        self.assertFalse(p.detour)

    def test_real_cut_overrides_detour(self):
        for mode in AI_MODE_NAMES:
            with self.subTest(mode=mode):
                g = corridor(mode)
                p = g.players[0]
                p.detour = (p.piece,(9,5),(8,5))
                g.board[(11,5)] = (1,"temp")
                g.players[1].piece = (11,5)
                g.begin_round()
                action = g.choose_ai_action(0)
                self.assertEqual(action,"R")
                self.assertFalse(p.detour)
                g.resolve_round({0:action})
                self.assertEqual(g.players[1].piece,g.players[1].capital)

    def test_endgame_steals_from_leader(self):
        # 身边空地和敌地可选时，应争夺能改变两格分差的位置。
        for mode in AI_MODE_NAMES:
            with self.subTest(mode=mode):
                g = duel((mode,"rush"))
                g.board.clear()
                g.round_no=698
                setup_player(g,0,capital=(8,8),piece=(8,8),all_cells=[(8,8)])
                setup_player(g,1,capital=(26,26),piece=(26,26),
                             all_cells=[(26,26),(9,8),(10,8)])
                g.begin_round()
                self.assertEqual(g.choose_ai_action(0),"R")

    def test_player_count_change_invalidates_side_route(self):
        g=corridor("normal")
        p=g.players[0]
        p.astra_alive=3
        p.detour=(p.piece,(9,5),(8,5))
        p.last_exit=(8,5)
        p.attempts=2
        g.begin_round()
        g.choose_ai_action(0)
        self.assertEqual(p.astra_alive,2)
        self.assertFalse(p.detour)
        self.assertIsNone(p.last_exit)
        self.assertEqual(p.attempts,0)

    def test_detect_board_change_with_identical_counts(self):
        g=duel()
        cycles=Cycles()
        for i in range(12):
            g.round_no=i
            g.board[(i+1,16)]=(0,"all")
            cycles.observe(g)
            del g.board[(i+1,16)]
        self.assertEqual(cycles.longest[0],0)


if __name__=="__main__":
    unittest.main()
