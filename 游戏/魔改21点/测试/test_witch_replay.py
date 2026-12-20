import json
import shutil
import sys
import time
import unittest
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent / "代码"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

import witch_engine as we
from witch_replay import MAX_REPLAYS, ReplayStore


def drive_to_end(game, max_steps: int = 20000) -> None:
    steps = 0
    while not game.game_over:
        steps += 1
        if steps > max_steps:
            raise AssertionError(f"对局超过 {max_steps} 步仍未结束")
        if game.phase == "duel":
            game.resolve_cycle()
        elif game.phase == "shop":
            game.complete_shop_phase()
        elif game.phase == "round_over":
            game.advance_round()
        else:
            raise AssertionError(f"未知阶段：{game.phase}")


class _FakePlayer:
    def __init__(self, index: int) -> None:
        self.index = index
        self.name = f"AI {index + 1}"
        self.is_human = False


class _FakeGame:
    def __init__(self, tag: str) -> None:
        self.players = [_FakePlayer(i) for i in range(4)]
        self.winners = [0]
        self.final_ranks = {0: 1, 1: 2, 2: 3, 3: 4}
        self.round_no = 1
        self.game_over = True
        self.replay_frames = [
            {
                "seq": 1,
                "kind": "setup",
                "label": f"假对局 {tag}",
                "log_len": 1,
                "state": {"phase": "setup", "players": []},
            }
        ]
        self.log = [f"假对局 {tag}"]


class ReplayRecordingTests(unittest.TestCase):
    def test_record_replay_captures_shop_and_full_state(self) -> None:
        game = we.WitchGame(["ai"] * 4, seed=7, record_replay=True)
        game.start_game()
        drive_to_end(game)
        self.assertTrue(game.game_over)
        frames = game.replay_frames
        self.assertGreater(len(frames), 50)

        kinds = {frame["kind"] for frame in frames}
        for needed in (
            "setup",
            "shop_open",
            "shop_start",
            "shop_buy",
            "shop_close",
            "duel_start",
            "duel_draw",
            "duel_stand",
            "settle",
            "game_over",
        ):
            self.assertIn(needed, kinds)

        prev_seq = 0
        prev_log_len = 0
        required_player_fields = {
            "index",
            "name",
            "is_human",
            "carrots",
            "gold",
            "alive",
            "boons",
            "deck",
            "hand",
            "draw_pile",
            "shop_slots",
            "purchase_count",
            "refresh_count",
            "discount_available",
            "limit",
            "total_points",
            "extra_points",
            "final_score",
        }
        for frame in frames:
            self.assertGreater(frame["seq"], prev_seq)
            self.assertGreaterEqual(frame["log_len"], prev_log_len)
            prev_seq = frame["seq"]
            prev_log_len = frame["log_len"]
            state = frame["state"]
            self.assertEqual(len(state["players"]), 4)
            for player in state["players"]:
                self.assertTrue(required_player_fields.issubset(player))
            json.dumps(frame, ensure_ascii=False)

        self.assertEqual(frames[-1]["kind"], "game_over")
        self.assertTrue(frames[-1]["state"]["game_over"])
        self.assertTrue(frames[-1]["state"]["winners"])
        self.assertEqual(frames[-1]["log_len"], len(game.log))
        self.assertTrue(
            any(
                frame["kind"] == "shop_buy" and "购买" in frame["label"]
                for frame in frames
            )
        )

    def test_record_replay_is_off_by_default(self) -> None:
        game = we.WitchGame(["ai"] * 4, seed=8)
        game.start_game()
        drive_to_end(game)
        self.assertTrue(game.game_over)
        self.assertEqual(game.replay_frames, [])


class ReplayStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(__file__).resolve().parent / "_replay_test_tmp"
        if self.tmp.exists():
            shutil.rmtree(self.tmp)
        self.tmp.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_save_list_load_roundtrip(self) -> None:
        game = we.WitchGame(["ai"] * 4, seed=9, record_replay=True)
        game.start_game()
        drive_to_end(game)

        store = ReplayStore(self.tmp)
        saved = store.save_game(game)
        self.assertIn("id", saved)
        self.assertTrue((self.tmp / saved["file"]).exists())
        records = store.list_records()
        self.assertEqual([entry["id"] for entry in records], [saved["id"]])
        self.assertEqual(records[0]["frame_count"], len(game.replay_frames))

        record = store.load(saved["id"])
        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record["id"], saved["id"])
        self.assertEqual(len(record["frames"]), len(game.replay_frames))
        self.assertEqual(len(record["log"]), len(game.log))
        self.assertEqual(record["frames"][-1]["kind"], "game_over")
        self.assertIsNone(store.load("not-a-replay"))

    def test_keeps_only_latest_200(self) -> None:
        store = ReplayStore(self.tmp)
        saved_ids: list[str] = []
        for i in range(MAX_REPLAYS + 5):
            saved = store.save_game(_FakeGame(f"{i:03d}"))
            saved_ids.append(saved["id"])
            time.sleep(0.003)

        records = store.list_records()
        current_ids = [entry["id"] for entry in records]
        self.assertEqual(len(records), MAX_REPLAYS)
        self.assertNotIn(saved_ids[0], current_ids)
        self.assertNotIn(saved_ids[4], current_ids)
        self.assertIn(saved_ids[-1], current_ids)
        self.assertEqual(
            len(list(self.tmp.glob("*.json.gz"))), MAX_REPLAYS
        )
        index = json.loads((self.tmp / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(len(index), MAX_REPLAYS)


if __name__ == "__main__":
    unittest.main()
