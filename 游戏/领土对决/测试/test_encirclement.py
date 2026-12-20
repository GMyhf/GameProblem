"""独立构造缺一格的包围圈，测试不需要玩家本地录像。"""
import unittest
from test_engine import blank_game,setup_player
from enclosure_check import transform
from territory_engine import AI_MODE_NAMES
from territory_encirclement import predict_trap
from territory_board import geometry


def scenario(mode="normal",orient=0,dist=1,width=6):
    """外侧棋子只差两步便能封口。内侧棋子距薄墙一至三步。"""
    g=blank_game(seats=[dict(kind='ai',ai_mode='counter'),dict(kind='ai',ai_mode=mode)])
    def point(c):
        return transform(c,30,orient)
    lo,hi=10,10+width
    rim=[(x,y) for x in range(lo,hi+1) for y in range(lo,hi+1)
         if (x in (lo,hi) or y in (lo,hi)) and (x,y)!=(hi-1,hi)]
    block=[(x,y) for x in range(lo+1,lo+4) for y in range(lo+2,lo+5)]
    setup_player(g,0,capital=point((26,26)),piece=point((hi-2,hi)),
                 all_cells=[point(c) for c in rim+[(26,26)]])
    setup_player(g,1,capital=point((4,4)),piece=point((lo+dist,lo+3)),
                 all_cells=[point(c) for c in block+[(4,4)]])
    return g


class EnclosureTests(unittest.TestCase):
    def test_thin_wall_every_style_and_orientation(self):
        for mode in AI_MODE_NAMES:
            for ori in range(8):
                for dist in (1,2):
                    with self.subTest(mode=mode,ori=ori,dist=dist):
                        g=scenario(mode,ori,dist)
                        for _ in range(2):
                            g.begin_round()
                            g.resolve_round({i:g.choose_ai_action(i) for i in (0,1)})
                        self.assertNotEqual(g.players[1].piece,g.players[1].capital)
                        self.assertGreaterEqual(g.land_count(1),10)

    def test_attacker_really_closes_against_stationary_piece(self):
        for ori in range(8):
            g=scenario(orient=ori)
            for _ in range(2):
                g.begin_round()
                g.resolve_round({0:g.choose_ai_action(0)})
            self.assertEqual(g.land_count(1),1)
            self.assertEqual(g.players[1].piece,g.players[1].capital)

    def test_missing_wall_does_not_trigger_escape(self):
        for ori in range(8):
            g=scenario(orient=ori)
            for y in range(10,17):
                g.board.pop(transform((10,y),30,ori))
            bits,_,_=geometry(g.b)
            wall,mine=[sum(bits[c] for c,v in g.board.items() if v[0]==i) for i in (0,1)]
            self.assertIsNone(predict_trap(g.b,g.players[1].piece,g.players[0].piece,mine,wall,2,3))

    def test_only_public_position_and_own_memory_matter(self):
        g=scenario(dist=2)
        g.begin_round()
        other=g.clone()
        other.players[0].ai_plan=[("L",(4,5))]
        other.players[0].ai_mode="guard"
        other.players[0].stance="guard"
        other.players[0].peak_land=200
        self.assertEqual(g.choose_ai_action(1),other.choose_ai_action(1))
        self.assertEqual(g.board,other.board)
        self.assertEqual(g.players[1].progress_turn,g.clone().players[1].progress_turn)

    def test_no_endless_script_stall(self):
        from benchmark_astra import match
        for side in (0,1):
            row=match(("normal","script",30,side,0,2,(4,8,5)))
            self.assertEqual(row[1],"W")
            self.assertLess(row[8],12)


if __name__=="__main__":
    unittest.main()
