"""录像存储、确定性回放及推进策略的回归测试。"""
import random
from collections import deque
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "代码"))
from territory_engine import TerritoryGame, AI_MODE_NAMES, DIRECTIONS
import territory_replay as replays
from benchmark_astra import match, same_edge
from replay_regression import examine


def simulate(n=2, limit=300, steps=None, seed=5, modes=None):
    modes = modes or ["normal", "advance", "ambush", "random"]
    game = TerritoryGame(30 if n == 2 else 50, limit,
                         [dict(kind="ai", ai_mode=m) for m in modes[:n]],random.Random(seed))
    recorder = replays.Recorder(game)
    while not game.game_over and game.round_no < (steps or limit):
        game.begin_round()
        actions = {i:game.choose_ai_action(i) for i in game.alive_indices()}
        game.resolve_round(actions)
        recorder.record(actions)
    return recorder


class TestRecorder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_replay_jump_no_ai_and_no_duplicate(self):
        recorder = simulate()
        original = recorder.game
        path = recorder.save(self.root)
        self.assertEqual(recorder.save(self.root),path)
        self.assertEqual(replays.recordings(self.root),[path])
        replay = replays.Replay.load(path)
        with patch.object(TerritoryGame,"choose_ai_action",side_effect=AssertionError):
            for turn in (0, 50, replay.rounds, 3, replay.rounds):
                game = replay.seek(turn)
                self.assertEqual(game.round_no, min(turn,replay.rounds))
            self.assertEqual(original.board,game.board)
            self.assertEqual(original.winners,game.winners)
            self.assertEqual(original.end_reason,game.end_reason)
            self.assertEqual([p.piece for p in original.players],[p.piece for p in game.players])

    def test_partial_exit_before_next_round_committed(self):
        recorder = simulate(4, 500, steps=61)
        recorder.game.begin_round()
        replay = replays.Replay.load(recorder.save(self.root))
        self.assertEqual(replay.rounds,61)
        self.assertEqual(replay.seek(61).board,recorder.game.board)
        self.assertIsNone(replay.end)

    def test_fixed_opponent_regression(self):
        recorder = simulate(steps=96)
        path = recorder.save(self.root)
        before = path.read_bytes()
        old, new, changed, _, _ = examine(path,0,"normal")
        self.assertEqual(new.board,old.board)
        self.assertIsNone(changed)
        self.assertEqual(old.round_no,new.round_no)
        old, new, changed, _, _ = examine(path,0,"steady")
        self.assertEqual(old.board,recorder.game.board)
        self.assertIsNotNone(changed)
        self.assertEqual(before,path.read_bytes())
        self.assertEqual(replays.recordings(self.root),[path])

    def test_human_no_move_and_1000_rounds(self):
        game = TerritoryGame(50,1000,[dict(kind="human")]*4)
        recorder = replays.Recorder(game)
        self.assertIsNone(recorder.save(self.root))
        for _ in range(1000):
            game.begin_round()
            game.resolve_round({})
            recorder.record({})
        replay = replays.Replay.load(recorder.save(self.root))
        self.assertEqual(replay.seek(1000).winners,[0,1,2,3])
        self.assertFalse(replay.seek(999).game_over)

    def test_count_and_total_space(self):
        data = simulate(steps=8).encode()
        folder = replays.directory(self.root)
        folder.mkdir(parents=True)
        for i in range(replays.KEEP):
            (folder / f"20200101-010101-{i:06d}-abcdefgh.tdr").write_bytes(data)
        oldest = replays.recordings(self.root)[-1]
        latest = replays.store(data,self.root)
        self.assertFalse(oldest.exists())
        self.assertEqual(len(replays.recordings(self.root)),replays.KEEP)
        self.assertEqual(replays.recordings(self.root)[0],latest)
        other = self.root / "other"
        other.write_bytes(b"x"*1024)
        stray = folder / "keep.tdr"
        stray.write_bytes(b"abc")
        newest = replays.store(data,self.root, budget=1027+2*len(data))
        self.assertEqual(replays.recordings(self.root),[newest,latest])
        with self.assertRaises(OSError):
            replays.store(data,self.root,budget=1024)
        self.assertEqual(stray.read_bytes(),b"abc")
        self.assertTrue(other.exists())
        self.assertEqual(replays.recordings(self.root),[newest,latest])

    def test_bad_recording(self):
        file = self.root / "broken.tdr"
        for data in (b"broken",b"x"*20000, replays.zlib.compress(b"x"*100000)):
            file.write_bytes(data)
            with self.assertRaises(ValueError):
                replays.Replay.load(file)

    def test_bit_fill_matches_breadth_first_search(self):
        # 独立的四邻接搜索作为判定基准，覆盖边界、窄通道和多个封闭区。
        rng = random.Random(70)
        for b in range(30,51):
            g = TerritoryGame(b, 500, [dict(kind="human")]*(2 if b<=40 else 4), rng)
            for fraction in (0, .1, .35, .48, .6, .8, 1):
                walls = {c for c in g._all_cells_set if rng.random() < fraction}
                free = g._all_cells_set - walls
                q = deque(c for c in free if min(c)==1 or max(c)==b)
                free.difference_update(q)
                while q:
                    x,y = q.popleft()
                    for dx,dy in DIRECTIONS.values():
                        cell = (x+dx,y+dy)
                        if cell in free:
                            free.remove(cell)
                            q.append(cell)
                self.assertEqual(g._enclosed_cells(walls),free)

    def test_style_list_and_frozen_pressure(self):
        self.assertEqual(set(AI_MODE_NAMES),{"normal","counter","advance","press","blockade","steady",
                                            "expand","hunt","rush","guard","ambush","random"})
        for mode in AI_MODE_NAMES:
            game = TerritoryGame(30,300,[dict(kind="human"),dict(kind="ai",ai_mode=mode)])
            same_edge(game,1,0)
            game.begin_round()
            clone = game.clone()
            action = game.choose_ai_action(1)
            self.assertIn(action, DIRECTIONS)
            self.assertEqual(action,clone.choose_ai_action(1))
            if mode == "normal":
                self.assertEqual(action,"L")
        for orientation, script in [(0,(3,6,7)),(4,(4,8,5)),(6,(4,8,5))]:
            row = match(("normal","script",30,orientation,1,2,script))
            self.assertEqual(row[1],"W")
            self.assertLess(row[8],12)


if __name__=="__main__":
    unittest.main()
