"""《魔改21点》对局回放的保存、索引与读取。

每场已完成的对局保存为一份 gzip JSON 文件，放在项目目录的
``数据/回放`` 下；索引最多保留最近 200 场，更旧的记录会自动删除。
本模块不依赖 tkinter，便于测试。
"""

from __future__ import annotations

from datetime import datetime
import gzip
import json
import os
from pathlib import Path
import uuid


MAX_REPLAYS = 200
DEFAULT_REPLAY_DIR = Path(__file__).resolve().parent.parent / "数据" / "回放"


class ReplayStore:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_REPLAY_DIR
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"

    # ------------------------------------------------------------------
    # 索引
    # ------------------------------------------------------------------
    def _file_for(self, filename: str) -> Path | None:
        """只允许删除/读取回放目录下直接存放的 .json.gz 文件。"""
        name = str(filename)
        if not name or Path(name).name != name or not name.endswith(".json.gz"):
            return None
        return self.root / name

    def _read_index(self) -> list[dict]:
        try:
            with self.index_path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        entries: list[dict] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            filename = item.get("file")
            path = self._file_for(filename) if isinstance(filename, str) else None
            if path is None or not path.exists() or not item.get("id"):
                continue
            entries.append(item)
        entries.sort(key=lambda e: (str(e.get("saved_at", "")), str(e.get("id", ""))), reverse=True)
        return entries

    def _write_index(self, entries: list[dict]) -> None:
        tmp = self.index_path.with_name(self.index_path.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
        os.replace(tmp, self.index_path)

    def _delete_file(self, filename: str) -> None:
        path = self._file_for(filename)
        if path is None:
            return
        try:
            path.unlink()
        except FileNotFoundError:
            pass

    def _prune(self, entries: list[dict]) -> list[dict]:
        kept = entries[:MAX_REPLAYS]
        for entry in entries[MAX_REPLAYS:]:
            filename = entry.get("file")
            if isinstance(filename, str):
                self._delete_file(filename)
        return kept

    def list_records(self) -> list[dict]:
        """返回元数据列表（最新在前），并清理已经被删除文件的索引项。"""
        entries = self._read_index()
        kept = self._prune(entries)
        if len(kept) != len(entries):
            self._write_index(kept)
        return kept

    # ------------------------------------------------------------------
    # 保存与读取
    # ------------------------------------------------------------------
    def save_game(self, game) -> dict:
        frames = list(getattr(game, "replay_frames", []) or [])
        if not frames:
            raise ValueError("本局没有可保存的回放帧。")

        now = datetime.now()
        replay_id = f"{now:%Y%m%d-%H%M%S-%f}-{uuid.uuid4().hex[:6]}"
        filename = f"{replay_id}.json.gz"
        players = [
            {
                "index": p.index,
                "name": p.name,
                "is_human": bool(p.is_human),
            }
            for p in game.players
        ]
        winners = [
            game.players[i].name
            for i in game.winners
            if isinstance(i, int) and 0 <= i < len(game.players)
        ]
        summary = {
            "rounds": int(getattr(game, "round_no", 0) or 0),
            "winners": winners,
            "final_ranks": {
                str(k): v for k, v in (getattr(game, "final_ranks", {}) or {}).items()
            },
            "players": players,
            "frame_count": len(frames),
            "game_over": bool(getattr(game, "game_over", False)),
        }
        record = {
            "version": 1,
            "id": replay_id,
            "saved_at": now.isoformat(timespec="milliseconds"),
            "summary": summary,
            "frames": frames,
            "log": list(getattr(game, "log", []) or []),
        }
        entry = {
            "id": replay_id,
            "file": filename,
            "saved_at": record["saved_at"],
            **summary,
        }

        target = self.root / filename
        tmp = self.root / (filename + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as handle:
            json.dump(record, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, target)

        entries = [entry] + self._read_index()
        # 防止重复 id（理论上不会发生，但保证索引唯一）。
        seen: set[str] = set()
        unique: list[dict] = []
        for item in entries:
            item_id = str(item.get("id", ""))
            if item_id in seen:
                continue
            seen.add(item_id)
            unique.append(item)
        unique.sort(key=lambda e: (str(e.get("saved_at", "")), str(e.get("id", ""))), reverse=True)
        unique = self._prune(unique)
        self._write_index(unique)
        return entry

    def load(self, replay_id: str) -> dict | None:
        for entry in self._read_index():
            if entry.get("id") != replay_id:
                continue
            path = self._file_for(str(entry.get("file", "")))
            if path is None:
                return None
            try:
                with gzip.open(path, "rt", encoding="utf-8") as handle:
                    record = json.load(handle)
            except (OSError, ValueError):
                return None
            if not isinstance(record, dict) or not isinstance(record.get("frames"), list):
                return None
            return record
        return None
