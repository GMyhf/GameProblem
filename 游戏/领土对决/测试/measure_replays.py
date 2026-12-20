"""在临时目录中实测录像，绝不改动玩家的录像列表。"""
import gc
import random
from pathlib import Path
import tempfile
import tracemalloc

from benchmark_astra import TerritoryGame
from territory_replay import Recorder, Replay


def measure(n, limit, seed, chaotic=False):
    modes = ["normal","steady","expand","guard"]
    rng = random.Random(seed)
    seats = [{"kind": "human"} if chaotic else {"kind": "ai", "ai_mode": m} for m in modes[:n]]
    game = TerritoryGame(50 if n==4 else 30,limit,seats,rng)
    recorder = Recorder(game)
    while not game.game_over:
        game.begin_round()
        actions = {i: rng.choice(["U","D","L","R",None]) if chaotic else game.choose_ai_action(i)
                   for i in game.alive_indices()}
        game.resolve_round(actions)
        recorder.record(actions)
    with tempfile.TemporaryDirectory() as folder:
        file = recorder.save(Path(folder))
        gc.collect()
        tracemalloc.start()
        replay = Replay.load(file)
        loaded = tracemalloc.get_traced_memory()[0]
        g = replay.seek(replay.rounds)
        gc.collect()
        cached, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert g.board == game.board and g.winners == game.winners
        print(n, limit, seed, "random-input" if chaotic else "game",
              "rounds", g.round_no, "file",file.stat().st_size,
              "load",loaded,"after-seek",cached,"peak",peak,flush=True)


if __name__ == "__main__":
    for number,turns in [(2,300),(2,1000),(4,500),(4,1000)]:
        for seed in (123,124,125):
            measure(number,turns,seed)
    for number in (2,4):
        measure(number,1000,123,True)
