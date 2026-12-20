"""以原始行动记录对局。回放不调用 AI，也不依赖当前 AI 的选路。"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import random
import re
import tempfile
import zlib

if __package__:
    from .territory_engine import TerritoryGame, AI_MODE_NAMES, validate_params
else:
    from territory_engine import TerritoryGame, AI_MODE_NAMES, validate_params

ROOT = Path(__file__).resolve().parents[1]
KEEP = 500
MAX_BYTES = 96_000_000
NAME = re.compile(r"^\d{8}-\d{6}-\d{6}-[a-z0-9_]{8}\.tdr$")


def directory(root):
    path = root / "数据" / "录像"
    if path.resolve() != root.resolve() / "数据" / "录像":
        raise OSError("录像目录不能是指向其他位置的链接")
    return path


def recordings(root=ROOT):
    """只管理游戏自己命名的录像，不触碰用户的其他文件。"""
    path = directory(root)
    if not path.exists():
        return []
    return sorted((p for p in path.iterdir()
                   if NAME.fullmatch(p.name) and not p.is_symlink() and p.is_file()),
                  key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)


def store(data, root=ROOT, keep=KEEP, budget=MAX_BYTES):
    path = directory(root)
    path.mkdir(parents=True, exist_ok=True)
    files = recordings(root)
    # 限额包含代码、测试、说明以及其他资料。先检查无关文件能否留出一局的空间。
    total = sum(f.stat().st_size for f in root.rglob("*") if not f.is_symlink() and f.is_file())
    needed = total + len(data)
    expired = []
    while files and (len(files) >= keep or needed > budget):
        oldest = files.pop()
        needed -= oldest.stat().st_size
        expired.append(oldest)
    if needed > budget or keep < 1:
        raise OSError("文件夹空间不足，未保存录像")
    # 在同一目录写完整后再以原子改名发布，保留不足 100 MB 的余量。
    with tempfile.NamedTemporaryFile(dir=path, prefix=datetime.now().strftime("%Y%m%d-%H%M%S-%f-"),
                                     suffix=".tmp", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
        except OSError:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        dest = temp.with_suffix(".tdr")
        for old in expired:
            old.unlink(missing_ok=True)
        os.replace(temp, dest)
        return dest
    finally:
        temp.unlink(missing_ok=True)


def fingerprint(game):
    state = [sorted(game.board.items()), [(p.piece, p.alive) for p in game.players],
             game.winners, game.end_reason]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()[:24]


class Recorder:
    def __init__(self, game):
        self.game = game
        self.moves = []
        self.saved = None

    def record(self, actions):
        self.moves.append("".join(actions.get(i) or "." for i in range(self.game.r)))

    def encode(self):
        g = self.game
        payload = dict(version=1, b=g.b, limit=g.t, modes=[p.ai_mode for p in g.players],
                       caps=[p.capital for p in g.players], moves="".join(self.moves),
                       end=g.end_reason, winners=g.winners, check=fingerprint(g))
        return zlib.compress(json.dumps(payload, separators=(",", ":")).encode(), 9)

    def save(self, root=ROOT):
        if self.moves and self.saved is None:
            self.saved = store(self.encode(), root)
        return self.saved


class Replay:
    @classmethod
    def load(cls, path):
        try:
            with path.open("rb") as file:
                data = file.read(16385)
            decoder = zlib.decompressobj()
            raw = decoder.decompress(data, 16384)
            if len(data) > 16384 or not decoder.eof or decoder.unused_data:
                raise ValueError
            return cls(json.loads(raw))
        except (zlib.error, ValueError, KeyError, TypeError, IndexError, RecursionError) as exc:
            raise ValueError("录像损坏或版本不兼容") from exc

    def __init__(self, data):
        self.b, self.limit = data["b"], data["limit"]
        self.modes = data["modes"]
        self.moves, self.end = data["moves"], data["end"]
        self.winners, self.check = data["winners"], data["check"]
        self.n = n = len(self.modes)
        if (data["version"] != 1 or not isinstance(self.modes, list)
                or not validate_params(n, self.b, self.limit)[0]
                or any(m is not None and m not in AI_MODE_NAMES for m in self.modes)
                or not isinstance(self.moves, str) or not 0 < len(self.moves) <= n*self.limit
                or len(self.moves) % n or set(self.moves)-set(".UDLR")
                or self.end not in (None, "last", "time", "none")
                or not isinstance(self.winners, list)
                or any(type(i) is not int or not 0 <= i < n for i in self.winners)):
            raise ValueError
        self.caps = [tuple(c) for c in data["caps"]]
        if (len(self.caps) != n or len(set(self.caps)) != n or
                any(len(c) != 2 or any(type(x) is not int or not 1 <= x <= self.b for x in c)
                    for c in self.caps)):
            raise ValueError
        self.rounds = len(self.moves)//n
        self.game = None
        self.cache = {}

    def _start(self):
        seats = [dict(kind="human") if m is None else dict(kind="ai", ai_mode=m) for m in self.modes]
        g = TerritoryGame(self.b, self.limit, seats, random.Random(0))
        g.board.clear()
        for i, c in enumerate(self.caps):
            g.players[i].capital = g.players[i].piece = c
            g.board[c] = (i, "all")
        self.cache[0] = g

    def seek(self, turn):
        if not self.cache:
            self._start()
        turn = max(0, min(int(turn), self.rounds))
        key = max(t for t in self.cache if t <= turn)
        if self.game is None or not key <= self.game.round_no <= turn:
            self.game = self.cache[key].clone()
        g = self.game
        while g.round_no < turn:
            if g.game_over:
                raise ValueError("录像回合数不一致")
            offset = g.round_no * self.n
            g.begin_round()
            g.resolve_round({i: a for i, a in enumerate(self.moves[offset:offset+self.n]) if a != "."})
            if g.round_no % 50 == 0:
                self.cache[g.round_no] = g.clone()
        if turn == self.rounds and (fingerprint(g) != self.check or g.winners != self.winners
                                    or g.end_reason != self.end):
            raise ValueError("录像终局校验失败")
        return g
