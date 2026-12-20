"""《领土对决》纯逻辑引擎。

这里不依赖任何界面代码，负责：
- 对局参数校验与开局随机布置；
- 每回合按规则结算移动、圈地、回城、阵亡；
- 按座位选择独立的战术风格。
"""

from __future__ import annotations

from dataclasses import dataclass
import random

if __package__:
    from .territory_board import geometry, filled
    from .territory_astra import choose_astra_action
else:
    from territory_board import geometry, filled
    from territory_astra import choose_astra_action

Cell = tuple[int, int]

AI_MODE_OPTIONS = (
    ("normal", "混合型"),
    ("counter", "反包型"),
    ("advance", "推进型"),
    ("press", "压制型"),
    ("blockade", "封锁型"),
    ("steady", "稳健型"),
    ("expand", "扩张型"),
    ("hunt", "猎杀型"),
    ("rush", "攻城型"),
    ("guard", "防守型"),
    ("ambush", "奇袭型"),
    ("random", "随机型"),
)
AI_MODE_NAMES = dict(AI_MODE_OPTIONS)
AI_MODE_HINTS = {
    "normal": "抢前线，防反包，受阻换路",
    "counter": "利用已有边界，补缺口反包",
    "advance": "逐块向对方王城推进",
    "press": "沿前沿交替圈地，压住城门",
    "blockade": "抢占城前，牵制对方",
    "steady": "频繁封口，减少暴露",
    "expand": "长路线争夺大片领土",
    "hunt": "优先拦截对手临时线",
    "rush": "向王城进攻，争取淘汰",
    "guard": "巩固王城周边，伺机反击",
    "ambush": "先扩张，等对方远离后突袭",
    "random": "定期收线后随机切换打法",
}

BOARD_LIMITS = {2: (30, 40), 3: (40, 50), 4: (40, 50)}
T_MAX = 1000
T_STEP = 100

DIRECTIONS: dict[str, tuple[int, int]] = {
    "U": (0, 1),
    "D": (0, -1),
    "L": (-1, 0),
    "R": (1, 0),
}
DIRECTION_ORDER = ("U", "D", "L", "R")


def validate_params(player_count: int, b: int, t: int) -> tuple[bool, str]:
    """校验人数、棋盘边长 b 和回合上限 t，返回 (是否合法, 错误提示)。"""
    if player_count not in BOARD_LIMITS:
        return False, "人数必须是 2～4 人。"
    if not isinstance(b, int) or not isinstance(t, int):
        return False, "b 和 t 都必须填写整数。"

    low, high = BOARD_LIMITS[player_count]
    if not (low <= b <= high):
        return False, f"{player_count} 人局：棋盘大小 b 必须在 {low}～{high} 之间。"
    if t % T_STEP != 0:
        return False, "回合上限 t 必须是 100 的整数倍。"
    if t > T_MAX:
        return False, "回合上限 t 不能超过 1000。"
    if t < 10 * b:
        return False, f"回合上限 t 不能小于 10b（至少为 {10 * b}）。"
    return True, ""


def diamond_cells(cx: int, cy: int, b: int) -> list[Cell]:
    """以 (cx, cy) 为中心的 13 格菱形区域（只保留棋盘内格子）。"""
    cells: list[Cell] = []
    for dx in range(-2, 3):
        for dy in range(-2, 3):
            if abs(dx) + abs(dy) > 2:
                continue
            x, y = cx + dx, cy + dy
            if 1 <= x <= b and 1 <= y <= b:
                cells.append((x, y))
    return sorted(cells)


def diamond_regions(b: int) -> list[list[Cell]]:
    """四个固定的菱形区域：中心为 (4,4)、(4,b-3)、(b-3,4)、(b-3,b-3)。"""
    return [
        diamond_cells(4, 4, b),
        diamond_cells(4, b - 3, b),
        diamond_cells(b - 3, 4, b),
        diamond_cells(b - 3, b - 3, b),
    ]


@dataclass
class PlayerState:
    index: int
    kind: str  # "human" 或 "ai"
    ai_mode: str | None
    alive: bool = True
    capital: Cell | None = None
    piece: Cell | None = None
    # 圈地计划：[(行动, 执行后应在的格子), ...]
    ai_plan: list[tuple[str, Cell]] | None = None
    ai_plan_index: int = 0
    # 计划前多少步只是穿过自己的领地走到新起点，不触发/不要求闭环。
    ai_plan_loop_start: int = 0
    # Astra 的路线只在生成它时的存活人数下有效。
    astra_alive: int = 0
    # 仅保留近期公开局面与自身决策，克隆时用不可变值共享。
    recent: tuple = ()
    break_until: int = 0
    stance: str = ""
    stance_until: int = 0
    peak_land: int = 0
    progress_turn: int = 0
    # 破局路线含当前格，用于识别中途被送回王城或原定出口失效的情况。
    detour: tuple[Cell, ...] = ()
    last_exit: Cell | None = None
    attempts: int = 0

    @property
    def is_human(self) -> bool:
        return self.kind == "human"


class TerritoryGame:
    """一局《领土对决》的完整状态与规则实现。"""

    def __init__(
        self,
        b: int,
        t: int,
        seats: list[dict],
        rng: random.Random | None = None,
    ) -> None:
        self.player_count = len(seats)
        ok, error = validate_params(self.player_count, b, t)
        if not ok:
            raise ValueError(error)

        self.b = b
        self.t = t
        self.r = self.player_count
        self.rng = rng or random.Random()

        self.players: list[PlayerState] = []
        for index, seat in enumerate(seats):
            kind = seat.get("kind")
            ai_mode = seat.get("ai_mode")
            if kind == "human":
                ai_mode = None
            elif kind == "ai":
                if ai_mode not in AI_MODE_NAMES:
                    raise ValueError("AI 模式不合法。")
            else:
                raise ValueError("座位类型不合法。")
            self.players.append(
                PlayerState(index=index, kind=kind, ai_mode=ai_mode)
            )

        # 棋盘只保存有标记的格子；value 为 (玩家下标, "all" 或 "temp")。
        self.board: dict[Cell, tuple[int, str]] = {}
        self._all_cells_set: set[Cell] = {
            (x, y)
            for x in range(1, b + 1)
            for y in range(1, b + 1)
        }

        self.round_no = 0
        self.game_over = False
        self.winners: list[int] = []
        self.end_reason: str | None = None

        self._setup_players()

    # ------------------------------------------------------------------
    # 开局与状态查询
    # ------------------------------------------------------------------
    def _setup_players(self) -> None:
        """随机选择 r 个区域并随机分配，再各随机选一个初始格。"""
        regions = diamond_regions(self.b)
        chosen = self.rng.sample(regions, self.r)
        player_order = list(range(self.r))
        self.rng.shuffle(player_order)

        for player_index, region in zip(player_order, chosen):
            start = self.rng.choice(region)
            player = self.players[player_index]
            player.capital = start
            player.piece = start
            player.alive = True
            self.board[start] = (player_index, "all")

    def alive_indices(self) -> list[int]:
        return [player.index for player in self.players if player.alive]

    def alive_count(self) -> int:
        return sum(1 for player in self.players if player.alive)

    def land_count(self, player_index: int) -> int:
        """占地 = 自己的格 + 临时格。"""
        return sum(
            1 for owner, _ in self.board.values() if owner == player_index
        )

    def temp_count(self, player_index: int) -> int:
        return sum(
            1
            for owner, kind in self.board.values()
            if owner == player_index and kind == "temp"
        )

    def cell_label(self, cell: Cell) -> tuple[int, str] | None:
        return self.board.get(cell)

    # ------------------------------------------------------------------
    # 低层规则：标记、死亡、回城、圈地
    # ------------------------------------------------------------------
    def _clear_temps(self, player_index: int) -> None:
        doomed = [
            cell
            for cell, (owner, kind) in self.board.items()
            if owner == player_index and kind == "temp"
        ]
        for cell in doomed:
            del self.board[cell]

    def _kill(self, player_index: int) -> None:
        player = self.players[player_index]
        if not player.alive:
            return
        doomed = [
            cell
            for cell, (owner, _) in self.board.items()
            if owner == player_index
        ]
        for cell in doomed:
            del self.board[cell]
        player.alive = False
        player.piece = None

    def _arrive_home(self, player_index: int, pending: set[int]) -> None:
        """执行 6.3 的到达王城效果（不含正常移动后的圈地部分）。"""
        player = self.players[player_index]
        if not player.alive or player.capital is None:
            return

        capital = player.capital
        label = self.board.get(capital)
        if label is None:
            self.board[capital] = (player_index, "all")
        elif label[0] == player_index:
            if label[1] != "all":
                self.board[capital] = (player_index, "all")
        elif label[1] == "temp":
            self.board[capital] = (player_index, "all")
            pending.add(label[0])
        else:
            self._kill(player_index)

    def _teleport_home(
        self,
        player_index: int,
        pending: set[int],
        processed: set[int],
        canceled: set[int],
        *,
        clear_temps: bool = False,
    ) -> None:
        player = self.players[player_index]
        if not player.alive:
            return
        if clear_temps:
            self._clear_temps(player_index)
        player.piece = player.capital
        if player_index not in processed:
            canceled.add(player_index)
        self._arrive_home(player_index, pending)

    def _enclosed_cells(self, blocked_owned: set[Cell]) -> set[Cell]:
        """以玩家所有格为障碍，返回被围住的格子（4 邻接，棋盘外不算出口）。"""
        bits, board, border = geometry(self.b)
        walls = sum(bits[cell] for cell in blocked_owned)
        enclosed = filled(walls, board, border, self.b + 1) & ~walls
        result = set()
        while enclosed:
            bit = enclosed & -enclosed
            y, x = divmod(bit.bit_length()-1, self.b+1)
            result.add((x+1, y+1))
            enclosed ^= bit
        return result

    def _closure(self, player_index: int, pending: set[int]) -> None:
        """执行一次圈地结算（仅影响格子和 pending，不执行回城/死亡）。"""
        player = self.players[player_index]
        if not player.alive:
            return

        owned = {
            cell
            for cell, (owner, _) in self.board.items()
            if owner == player_index
        }
        enclosed = self._enclosed_cells(owned)

        captured_temp_owners: set[int] = set()
        for cell in enclosed:
            label = self.board.get(cell)
            if (
                label is not None
                and label[0] != player_index
                and label[1] == "temp"
            ):
                captured_temp_owners.add(label[0])

        # 圈地成功时，自己的全部临时格都变成自己的格（包括闭合点）。再吞并闭地块。
        own_temps = [
            cell
            for cell, (owner, kind) in self.board.items()
            if owner == player_index and kind == "temp"
        ]
        for cell in own_temps:
            self.board[cell] = (player_index, "all")
        for cell in enclosed:
            self.board[cell] = (player_index, "all")

        pending.update(captured_temp_owners)

    def _settle(
        self,
        canceled: set[int],
        pending: set[int],
        processed: set[int],
    ) -> None:
        """结算稳定：先阵亡，再处理回城，直到没有新的变化。"""
        for _ in range(8192):
            # 1) 王城被其他玩家真正占有 → 原主人阵亡。
            killed = False
            for player in self.players:
                if not player.alive or player.capital is None:
                    continue
                label = self.board.get(player.capital)
                if (
                    label is not None
                    and label[0] != player.index
                    and label[1] == "all"
                ):
                    self._kill(player.index)
                    killed = True
            if killed:
                continue

            # 2) 被圈走临时格的玩家：先丢全部剩余临时格，再回城。
            if pending:
                victim = min(pending)
                pending.remove(victim)
                if not self.players[victim].alive:
                    continue
                self._teleport_home(
                    victim,
                    pending,
                    processed,
                    canceled,
                    clear_temps=True,
                )
                continue

            # 3) 强制回城总则：角色脚下的格子不再是自己的。
            forced = False
            for player in self.players:
                if not player.alive or player.piece is None:
                    continue
                label = self.board.get(player.piece)
                if label is None or label[0] != player.index:
                    self._teleport_home(
                        player.index,
                        pending,
                        processed,
                        canceled,
                    )
                    forced = True
            if forced:
                continue

            return

        raise RuntimeError("对局结算没有收敛。")

    # ------------------------------------------------------------------
    # 行动与回合
    # ------------------------------------------------------------------
    def _perform_action(
        self,
        player_index: int,
        action: str,
        processed: set[int],
        canceled: set[int],
        pending: set[int],
    ) -> None:
        player = self.players[player_index]
        if not player.alive or player.piece is None:
            return

        dx, dy = DIRECTIONS[action]
        x, y = player.piece
        nx, ny = x + dx, y + dy

        # 朝棋盘外走：立刻失去全部临时格，回王城。
        if not (1 <= nx <= self.b and 1 <= ny <= self.b):
            self._teleport_home(
                player_index,
                pending,
                processed,
                canceled,
                clear_temps=True,
            )
            self._settle(canceled, pending, processed)
            return

        destination = (nx, ny)

        # 走到自己的王城：先按 6.3 处理到达，再视情况触发圈地。
        if destination == player.capital:
            player.piece = destination
            label = self.board.get(destination)
            if label == (player_index, "all"):
                self._closure(player_index, pending)
                self._settle(canceled, pending, processed)
            else:
                self._arrive_home(player_index, pending)
                self._settle(canceled, pending, processed)
                if player.alive:
                    self._closure(player_index, pending)
                    self._settle(canceled, pending, processed)
            return

        label = self.board.get(destination)
        player.piece = destination

        if label is None:
            self.board[destination] = (player_index, "temp")
        elif label[0] == player_index:
            if label[1] == "all":
                self._closure(player_index, pending)
        else:
            old_owner, kind = label
            self.board[destination] = (player_index, "temp")
            if kind == "temp":
                pending.add(old_owner)

        self._settle(canceled, pending, processed)

    def begin_round(self) -> int:
        """开始新回合并返回回合号。"""
        if self.game_over:
            return self.round_no
        self.round_no += 1
        return self.round_no

    def resolve_round(self, actions: dict[int, str | None]) -> None:
        """按当前回合的奇偶顺序结算一轮行动。actions 值为 None 表示不动。"""
        if self.game_over:
            return
        if self.round_no < 1:
            raise RuntimeError("请先调用 begin_round()。")

        for action in actions.values():
            if action is not None and action not in DIRECTIONS:
                raise ValueError(f"未知行动：{action!r}")

        order = (
            list(range(self.r))
            if self.round_no % 2 == 1
            else list(range(self.r - 1, -1, -1))
        )
        canceled: set[int] = set()
        processed: set[int] = set()
        pending: set[int] = set()

        for player_index in order:
            player = self.players[player_index]
            if not player.alive:
                processed.add(player_index)
                continue
            if player_index in canceled:
                processed.add(player_index)
                continue

            processed.add(player_index)
            action = actions.get(player_index)
            if action is None:
                self._settle(canceled, pending, processed)
            else:
                self._perform_action(
                    player_index, action, processed, canceled, pending
                )

        self._check_game_over()

    def _check_game_over(self) -> None:
        alive = self.alive_indices()

        if len(alive) == 1:
            self.game_over = True
            self.winners = alive
            self.end_reason = "last"
            return
        if not alive:
            self.game_over = True
            self.winners = []
            self.end_reason = "none"
            return

        if self.round_no >= self.t:
            lands = {i: self.land_count(i) for i in alive}
            best = max(lands.values())
            self.winners = [i for i in alive if lands[i] == best]
            self.game_over = True
            self.end_reason = "time"

    # ------------------------------------------------------------------
    # AI
    # ------------------------------------------------------------------
    def clone(self) -> "TerritoryGame":
        """复制当前状态，用于 AI 推演一步。"""
        other = TerritoryGame.__new__(TerritoryGame)
        other.b = self.b
        other.t = self.t
        other.r = self.r
        other.player_count = self.player_count
        other.round_no = self.round_no
        other.game_over = self.game_over
        other.winners = list(self.winners)
        other.end_reason = self.end_reason
        other.rng = random.Random(0)
        other.rng.setstate(self.rng.getstate())
        other.players = [
            PlayerState(
                index=p.index,
                kind=p.kind,
                ai_mode=p.ai_mode,
                alive=p.alive,
                capital=p.capital,
                piece=p.piece,
                ai_plan=list(p.ai_plan) if p.ai_plan is not None else None,
                ai_plan_index=p.ai_plan_index,
                ai_plan_loop_start=p.ai_plan_loop_start,
                astra_alive=p.astra_alive,
                recent=p.recent,
                break_until=p.break_until,
                stance=p.stance,
                stance_until=p.stance_until,
                peak_land=p.peak_land,
                progress_turn=p.progress_turn,
                detour=p.detour,
                last_exit=p.last_exit,
                attempts=p.attempts,
            )
            for p in self.players
        ]
        other.board = dict(self.board)
        other._all_cells_set = self._all_cells_set
        return other

    def choose_ai_action(self, player_index: int) -> str | None:
        player = self.players[player_index]
        if self.game_over or not player.alive or player.kind != "ai" or player.piece is None:
            return None
        return choose_astra_action(self, player_index, DIRECTIONS)


def format_cell(cell: Cell) -> str:
    """调试用：把坐标转成可读字符串。"""
    return f"({cell[0]},{cell[1]})"
