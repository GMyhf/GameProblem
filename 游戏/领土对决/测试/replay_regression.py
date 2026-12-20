"""让指定 AI 代替一名玩家重走录像。其他席位使用原始按键，不会对新走法作出反应。"""
from pathlib import Path
import argparse
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "代码"))
from territory_engine import AI_MODE_NAMES
from territory_replay import Replay, recordings


def outcome(game):
    if not game.game_over:
        return "录像在终局前结束"
    return "、".join(str(i+1) for i in game.winners)+" 号胜" if game.winners else "无胜者"


def examine(path, seat, mode):
    clip = Replay.load(path)
    if seat not in range(clip.n):
        raise ValueError(f"该局只有 {clip.n} 个座位")
    original = clip.seek(clip.rounds)
    game = clip.seek(0).clone()
    player = game.players[seat]
    player.kind, player.ai_mode = "ai", mode
    game.rng = random.Random(0)
    divergence = None
    first_pressure = None
    history = []
    streak = longest = 0
    while not game.game_over and game.round_no < clip.rounds:
        offset = game.round_no * game.r
        commands = {i:a for i,a in enumerate(clip.moves[offset:offset+game.r]) if a != "."}
        turn = game.begin_round()
        if player.alive:
            choice = game.choose_ai_action(seat)
            if divergence is None and choice != commands.get(seat):
                divergence = turn
            commands[seat] = choice
        game.resolve_round(commands)
        if not player.alive:
            continue
        if first_pressure is None and any(
            p.alive and p.index != seat and
            abs(p.piece[0]-player.capital[0])+abs(p.piece[1]-player.capital[1]) <= 3
            for p in game.players
        ):
            first_pressure = turn
        scores = tuple(game.land_count(i) for i in range(game.r))
        state = player.piece, scores
        streak = streak+1 if scores[seat]<max(scores) and len(history)==2 and history[0]==state else 0
        longest = max(longest,streak)
        history = history[-1:]+[state]
    return original, game, divergence, first_pressure, longest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?", help="默认取最近一局")
    parser.add_argument("--seat", type=int, default=2, help="替换哪个位置，默认为 2")
    parser.add_argument("--mode", choices=tuple(AI_MODE_NAMES), default="normal")
    args = parser.parse_args()
    try:
        files = [args.file] if args.file else recordings()
        if not files:
            parser.error("还没有录像")
        old,new,change,press,stall = examine(files[0],args.seat-1,args.mode)
    except (OSError,ValueError) as exc:
        parser.error(str(exc))
    print(files[0].name, f"位置 {args.seat} 改用{AI_MODE_NAMES[args.mode]}")
    for name,g in (("原局",old),("复测",new)):
        print(name, g.round_no, "回合", outcome(g), [g.land_count(i) for i in range(g.r)])
    print("首次改变行动",change or "无", "对手首次进入城前 3 格",press or "无",
          "落后时最长重复段",stall)
    print("其余位置只重放原按键。分歧后的结果用于复盘，不能当作真人胜率。")


if __name__ == "__main__":
    main()
