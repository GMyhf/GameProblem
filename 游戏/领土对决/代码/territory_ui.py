"""《领土对决》的房间选择、对局界面与输入、倒计时。

界面由目录应用（main.py）启动，逻辑全部委托给 territory_engine。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import territory_replay as replay
import tkinter as tk

from territory_engine import (
    AI_MODE_HINTS,
    AI_MODE_NAMES,
    AI_MODE_OPTIONS,
    BOARD_LIMITS,
    DIRECTIONS,
    TerritoryGame,
    validate_params,
)

BG = "#f3eee3"
TEXT = "#25302c"
MUTED = "#6f6a60"
ACCENT = "#2f5d50"
ACCENT_HOVER = "#3e7564"
BORDER = "#ded7c8"
FONT = "Microsoft YaHei UI"
SHADOW_TARGET = "#6b604d"
PANEL_BG = "#fbf8f1"
PANEL_SHADOW = "#d8d0bf"
CELL_BG = "#fffdf8"
CELL_LINE = "#e4dccb"
CAPITAL_RING = "#bf9444"
ERROR = "#a3543f"

PLAYER_COLORS = (
    ("#2f5d50", "#3e7564"),
    ("#8a5a44", "#a06c54"),
    ("#3f5674", "#506b8d"),
    ("#6f5a88", "#836da0"),
)

P1_KEYS = {"w": "U", "a": "L", "s": "D", "d": "R"}
P2_KEYS = {"Up": "U", "Down": "D", "Left": "L", "Right": "R"}


def _blend(color_a: str, color_b: str, ratio: float) -> str:
    point_a = tuple(int(color_a[i:i + 2], 16) for i in (1, 3, 5))
    point_b = tuple(int(color_b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(
        f"{round(a + (b - a) * ratio):02x}" for a, b in zip(point_a, point_b)
    )


def _fill_rounded(
    canvas: tk.Canvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    fill: str,
) -> None:
    radius = max(0.0, min(radius, (x1 - x0) / 2, (y1 - y0) / 2))
    d = radius * 2
    if d <= 0:
        canvas.create_rectangle(x0, y0, x1, y1, fill=fill, outline=fill)
        return
    canvas.create_oval(x0, y0, x0 + d, y0 + d, fill=fill, outline=fill)
    canvas.create_oval(x1 - d, y0, x1, y0 + d, fill=fill, outline=fill)
    canvas.create_oval(x0, y1 - d, x0 + d, y1, fill=fill, outline=fill)
    canvas.create_oval(x1 - d, y1 - d, x1, y1, fill=fill, outline=fill)
    canvas.create_rectangle(x0 + radius, y0, x1 - radius, y1, fill=fill, outline=fill)
    canvas.create_rectangle(x0, y0 + radius, x1, y1 - radius, fill=fill, outline=fill)


def _draw_pill(canvas: tk.Canvas, x0, y0, x1, y1, fill: str) -> None:
    _fill_rounded(canvas, x0, y0, x1, y1, (y1 - y0) / 2, fill)


def _circle_close_button(
    parent: tk.Widget,
    px,
    surface: str,
    command,
    *,
    size: float = 36,
) -> tk.Canvas:
    canvas = tk.Canvas(
        parent,
        width=px(size),
        height=px(size),
        bg=surface,
        highlightthickness=0,
        borderwidth=0,
        cursor="hand2",
    )
    circle = canvas.create_oval(
        px(3),
        px(3),
        px(size - 3),
        px(size - 3),
        outline=MUTED,
        fill=surface,
        width=max(1, px(1.5)),
    )
    cross_width = max(1, px(2))
    a = px(size * 0.32)
    b = px(size * 0.68)
    canvas.create_line(a, a, b, b, fill=MUTED, width=cross_width, capstyle="round")
    canvas.create_line(b, a, a, b, fill=MUTED, width=cross_width, capstyle="round")
    canvas.bind("<Button-1>", lambda _event: command())
    canvas.bind(
        "<Enter>",
        lambda _event: canvas.itemconfigure(circle, fill="#eee8dc"),
    )
    canvas.bind(
        "<Leave>",
        lambda _event: canvas.itemconfigure(circle, fill=surface),
    )
    return canvas


class CapsuleButton(tk.Canvas):
    """页面内通用圆角按钮（主按钮 / 次按钮 / 禁用态）。"""

    PAD_X = 16
    PAD_TOP = 6
    PAD_BOTTOM = 16

    def __init__(
        self,
        parent: tk.Widget,
        *,
        text: str,
        command,
        px,
        width: float = 300,
        height: float = 84,
        font_size: int = 24,
        primary: bool = False,
        enabled: bool = True,
        surface: str = BG,
    ) -> None:
        self._px = px
        self._text = text
        self._command = command
        self._font_size = font_size
        self._primary = primary
        self._enabled = enabled
        self._surface = surface
        self._hovering = False
        self._body_w = px(width)
        self._body_h = px(height)
        self._canvas_w = px(width + 2 * self.PAD_X)
        self._canvas_h = px(height + self.PAD_TOP + self.PAD_BOTTOM)
        super().__init__(
            parent,
            width=self._canvas_w,
            height=self._canvas_h,
            bg=surface,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2" if enabled else "arrow",
        )
        self._body_x0 = px(self.PAD_X)
        self._body_y0 = px(self.PAD_TOP)
        self._body_x1 = self._body_x0 + self._body_w
        self._body_y1 = self._body_y0 + self._body_h
        self._draw()
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def set_enabled(self, enabled: bool) -> None:
        if self._enabled == enabled:
            return
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        if not enabled:
            self._hovering = False
        self._draw()

    def set_text(self, text: str) -> None:
        if self._text == text:
            return
        self._text = text
        self._draw()

    def _on_click(self, _event=None) -> None:
        if self._enabled:
            self._command()

    def _on_enter(self, _event=None) -> None:
        if self._enabled:
            self._hovering = True
            self._draw()

    def _on_leave(self, _event=None) -> None:
        if self._hovering:
            self._hovering = False
            self._draw()

    def _draw(self) -> None:
        self.delete("all")
        px = self._px
        x0, y0, x1, y1 = self._body_x0, self._body_y0, self._body_x1, self._body_y1

        if self._enabled:
            # 分层阴影。
            shadow_w = x1 - x0
            shadow_h = y1 - y0
            for spread, offset, strength in (
                (px(9), px(11), 0.06),
                (px(6), px(7), 0.07),
                (px(3), px(3), 0.08),
            ):
                color = _blend(self._surface, SHADOW_TARGET, strength)
                _fill_rounded(
                    self,
                    x0 - spread,
                    y0 - spread * 0.5 + offset,
                    x1 + spread,
                    y1 + offset + spread * 0.2,
                    (shadow_h / 2) + spread,
                    color,
                )

        if not self._enabled:
            body_fill = "#e7e0d3"
            border_fill = "#d3cabb"
            text_fill = "#928a7d"
            lift = 0
        elif self._primary:
            lift = -px(2) if self._hovering else 0
            border_fill = ACCENT_HOVER if self._hovering else ACCENT
            body_fill = border_fill
            text_fill = "#ffffff"
        else:
            lift = -px(2) if self._hovering else 0
            border_fill = "#dcd4c4"
            body_fill = "#ffffff" if self._hovering else "#fffdf8"
            text_fill = TEXT

        if self._enabled and not self._primary:
            _draw_pill(self, x0, y0 + lift, x1, y1 + lift, border_fill)
            inset = max(1, px(1.5))
            _draw_pill(
                self,
                x0 + inset,
                y0 + lift + inset,
                x1 - inset,
                y1 + lift - inset,
                body_fill,
            )
        elif self._enabled:
            _draw_pill(self, x0, y0 + lift, x1, y1 + lift, body_fill)
        else:
            _draw_pill(self, x0, y0, x1, y1, border_fill)
            inset = max(1, px(1.5))
            _draw_pill(
                self,
                x0 + inset,
                y0 + inset,
                x1 - inset,
                y1 - inset,
                body_fill,
            )

        self.create_text(
            (x0 + x1) / 2,
            (y0 + y1) / 2 + lift,
            text=self._text,
            fill=text_fill,
            font=(FONT, self._font_size, "bold"),
        )


class SeatCard(tk.Canvas):
    """房间里的一个座位卡片。"""

    PAD_X = 12
    PAD_TOP = 4
    PAD_BOTTOM = 14

    def __init__(
        self,
        parent: tk.Widget,
        *,
        px,
        title: str,
        main_text: str,
        hint: str,
        width: float,
        height: float,
        selected: bool,
        command,
    ) -> None:
        self._px = px
        self._title = title
        self._main_text = main_text
        self._hint = hint
        self._selected = selected
        self._command = command
        self._hovering = False
        self._body_w = px(width)
        self._body_h = px(height)
        self._canvas_w = px(width + 2 * self.PAD_X)
        self._canvas_h = px(height + self.PAD_TOP + self.PAD_BOTTOM)
        self._body_x0 = px(self.PAD_X)
        self._body_y0 = px(self.PAD_TOP)
        self._body_x1 = self._body_x0 + self._body_w
        self._body_y1 = self._body_y0 + self._body_h
        super().__init__(
            parent,
            width=self._canvas_w,
            height=self._canvas_h,
            bg=BG,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        self._draw()
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _on_click(self, _event=None) -> None:
        self._command()

    def _on_enter(self, _event=None) -> None:
        self._hovering = True
        self._draw()

    def _on_leave(self, _event=None) -> None:
        self._hovering = False
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        px = self._px
        x0, y0, x1, y1 = self._body_x0, self._body_y0, self._body_x1, self._body_y1

        for spread, offset, strength in (
            (px(10), px(12), 0.06),
            (px(6), px(7), 0.07),
            (px(3), px(3), 0.08),
        ):
            color = _blend(BG, SHADOW_TARGET, strength)
            _fill_rounded(
                self,
                x0 - spread,
                y0 - spread * 0.5 + offset,
                x1 + spread,
                y1 + offset + spread * 0.2,
                px(24) + spread,
                color,
            )

        if self._selected:
            border_fill = ACCENT if self._hovering else _blend(ACCENT, BG, 0.15)
            main_fill = TEXT
        else:
            border_fill = "#e2dacb" if not self._hovering else "#cfc4b2"
            main_fill = MUTED
        body_fill = "#ffffff" if self._hovering else "#fffdf8"

        _fill_rounded(self, x0, y0, x1, y1, px(22), border_fill)
        inset = max(1, px(1.5))
        _fill_rounded(
            self,
            x0 + inset,
            y0 + inset,
            x1 - inset,
            y1 - inset,
            max(2, px(22) - inset),
            body_fill,
        )

        cx = (x0 + x1) / 2
        self.create_text(
            cx,
            y0 + px(28),
            text=self._title,
            fill=MUTED,
            font=(FONT, 14, "bold"),
        )
        main_text = self._main_text
        main_font_size = 27 if len(main_text.replace("\n", "")) <= 10 else 16
        self.create_text(
            cx,
            y0 + self._body_h * 0.46,
            text=main_text,
            fill=main_fill,
            font=(FONT, main_font_size, "bold"),
            width=self._body_w - px(20),
            justify="center",
        )
        self.create_text(
            cx,
            y1 - px(36),
            text=self._hint,
            fill=MUTED,
            font=(FONT, 11),
            width=self._body_w - px(28),
            justify="center",
        )


class TerritorySession:
    """一次从房间到对局结束的会话。由 main.py 在切换回目录时销毁。"""

    ROUND_MS = 500
    COUNTDOWN_MS = 1000

    def __init__(self, host, mode: str) -> None:
        self.host = host
        self.px = host.px
        if mode not in ("duel", "melee"):
            raise ValueError("未知房间模式。")
        self.mode = mode
        self.slots = 2 if mode == "duel" else 4
        self.choices: list[dict | None] = [None] * self.slots
        self._seats_config: list[dict] = []
        self._player_count = 2

        self._destroyed = False
        self._after_ids: list[str] = []
        self._key_binds: list[tuple[str, str]] = []
        self._phase = "room"
        self._engine: TerritoryGame | None = None
        self._recorder = None
        self._playback = None
        self._save_notice = ""
        self._human_indices: list[int] = []
        self._pending_human: dict[int, str | None] = {}
        self._round_active = False

        self._picker_panel = None
        self._picker_shadow = None
        self._board_canvas = None
        self._cell_items: dict[tuple[int, int], int] = {}
        self._rendered_labels: dict[tuple[int, int], object] = {}
        self._cell_count = 0
        self._cell_size = 0
        self._board_max_side = 0
        self._layout_ready = False

        self._room_start_button = None
        self._game_start_button = None
        self._setup_panel = None
        self._info_panel = None
        self._setup_message = None
        self._b_var = None
        self._t_var = None
        self._b_entry = None
        self._t_entry = None
        self._info_line1 = None
        self._info_line2 = None
        self._countdown_label = None
        self._result_panel = None
        self._game_back_button = None
        self._b_value = 0
        self._v_var = None
        self._v_entry = None
        self._speed = 1.0
        self._round_ms = 500.0
        self._ranking_canvas = None
        self._confirm_panel = None
        self._confirm_shadow = None

        self._frame = tk.Frame(host.content, bg=BG)
        self._frame.bind("<Destroy>", lambda event: self._save_recording())
        self._frame.place(x=0, y=0, relwidth=1, relheight=1)
        self._build_room()

    # ------------------------------------------------------------------
    # 通用清理/调度
    # ------------------------------------------------------------------
    def _schedule_after(self, ms: int, callback):
        holder = {"id": None}

        def run() -> None:
            after_id = holder["id"]
            if after_id in self._after_ids:
                self._after_ids.remove(after_id)
            if self._destroyed:
                return
            if self._confirm_panel is not None:
                holder["id"] = self._frame.after(50, run)
                self._after_ids.append(holder["id"])
                return
            callback()

        holder["id"] = self._frame.after(ms, run)
        self._after_ids.append(holder["id"])
        return holder["id"]

    def _cancel_timers(self) -> None:
        for after_id in list(self._after_ids):
            try:
                self._frame.after_cancel(after_id)
            except tk.TclError:
                pass
        self._after_ids.clear()

    def _destroy_picker(self) -> None:
        for attr in ("_picker_panel", "_picker_shadow"):
            widget = getattr(self, attr)
            if widget is not None:
                try:
                    widget.destroy()
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _clear_frame(self) -> None:
        self._destroy_picker()
        for child in self._frame.winfo_children():
            try:
                child.destroy()
            except tk.TclError:
                pass
        self._room_start_button = None
        self._game_start_button = None
        self._setup_panel = None
        self._info_panel = None
        self._setup_message = None
        self._b_var = None
        self._t_var = None
        self._b_entry = None
        self._t_entry = None
        self._info_line1 = None
        self._info_line2 = None
        self._countdown_label = None
        self._result_panel = None
        self._game_back_button = None
        self._board_canvas = None
        self._cell_items = {}
        self._rendered_labels = {}
        self._layout_ready = False
        self._v_var = None
        self._v_entry = None
        self._ranking_canvas = None
        self._confirm_panel = None
        self._confirm_shadow = None

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._save_recording()
        self._destroyed = True
        self._cancel_timers()
        self._unbind_keys()
        self._destroy_picker()
        try:
            self.host.set_topbar_visible(True)
        except (AttributeError, tk.TclError):
            pass
        try:
            self._frame.destroy()
        except tk.TclError:
            pass
        self._engine = None

    # ------------------------------------------------------------------
    # 房间
    # ------------------------------------------------------------------
    def _build_room(self) -> None:
        self._phase = "room"
        self._round_active = False
        self.host.set_topbar_visible(True)
        self._clear_frame()
        self._unbind_keys()

        holder = tk.Frame(self._frame, bg=BG)
        holder.place(relx=0.5, rely=0.5, anchor="center")

        title = "双人对决" if self.mode == "duel" else "多人混战"
        subtitle = (
            "两个位置，都可以选择玩家或 AI"
            if self.mode == "duel"
            else "前两个位置可选玩家或 AI；后两个位置只能选 AI，位置 4 还可以选空"
        )
        tk.Label(
            holder,
            text=title,
            bg=BG,
            fg=TEXT,
            font=(FONT, 34, "bold"),
        ).pack()
        tk.Label(
            holder,
            text=subtitle,
            bg=BG,
            fg=MUTED,
            font=(FONT, 13),
        ).pack(pady=(self.px(6), self.px(24)))

        cards_row = tk.Frame(holder, bg=BG)
        cards_row.pack()
        card_width = 300 if self.slots == 2 else 246
        for index in range(self.slots):
            choice = self.choices[index]
            main_text, hint = self._describe_choice(index, choice)
            card = SeatCard(
                cards_row,
                px=self.px,
                title=f"位置 {index + 1}",
                main_text=main_text,
                hint=hint,
                width=card_width,
                height=262,
                selected=choice is not None,
                command=lambda i=index: self._open_picker(i),
            )
            card.pack(side="left", padx=self.px(14))

        if self.mode == "duel":
            status = "当前人数：2 人"
        elif self.choices[3] == {"kind": "empty"}:
            status = "当前人数：3 人（位置 4 选择为空）"
        elif self.choices[3] is None:
            status = "当前人数：4 人（位置 4 选择“空”时按 3 人房计算）"
        else:
            status = "当前人数：4 人"
        tk.Label(
            holder,
            text=status,
            bg=BG,
            fg=MUTED,
            font=(FONT, 13),
        ).pack(pady=(self.px(18), self.px(16)))

        ready = all(choice is not None for choice in self.choices)
        room_actions = tk.Frame(holder, bg=BG)
        room_actions.pack()
        self._room_start_button = CapsuleButton(
            room_actions,
            text="开始游戏",
            command=self._start_from_room,
            px=self.px,
            width=300,
            height=86,
            font_size=26,
            primary=True,
            enabled=ready,
        )
        self._room_start_button.pack(side="left", padx=self.px(9))
        CapsuleButton(room_actions, text="对局录像", command=self._open_recordings, px=self.px,
                      width=215, height=86, font_size=20, primary=False, enabled=True
                      ).pack(side="left", padx=self.px(9))
        if self._save_notice:
            tk.Label(holder, text=self._save_notice, bg=BG, fg=MUTED, font=(FONT, 11)).pack()

    def _save_recording(self):
        recorder, self._recorder = self._recorder, None
        if recorder is None or not recorder.moves:
            return
        try:
            recorder.save()
            self._save_notice = f"录像已保存 · {len(recorder.moves)} 回合"
        except OSError as exc:
            self._save_notice = f"录像保存失败 · {exc.strerror or exc}"

    def _open_recordings(self):
        if not self.in_room:
            return
        self._destroy_picker()
        px = self.px
        panel = self._picker_panel = tk.Frame(self._frame, bg=PANEL_BG, highlightbackground=BORDER,
                                               highlightthickness=px(2))
        panel.place(relx=.5, rely=.5, anchor="center", width=px(900), height=px(550))
        top = tk.Frame(panel, bg=PANEL_BG)
        top.pack(fill="x", padx=px(24), pady=px(16))
        tk.Label(top, text="对局录像", font=(FONT, -px(26), "bold"), fg=TEXT,
                 bg=PANEL_BG).pack(side="left")
        _circle_close_button(top, px, PANEL_BG, self._destroy_picker, size=34).pack(side="right")
        foot = tk.Frame(panel, bg=PANEL_BG)
        foot.pack(side="bottom", fill="x", padx=px(24), pady=px(16))
        notice = tk.Label(foot, text=f"仅保留最近 {replay.KEEP} 局 · 双击打开",
                          font=(FONT, -px(16)), bg=PANEL_BG, fg=MUTED)
        notice.pack(side="left")
        body = tk.Frame(panel, bg=CELL_BG)
        body.pack(fill="both", expand=True, padx=px(24))
        scroll = tk.Scrollbar(body)
        scroll.pack(side="right", fill="y")
        box = tk.Listbox(body, font=(FONT, -px(17)), bg=CELL_BG, fg=TEXT, relief="flat",
                         selectbackground=ACCENT, selectforeground="white", activestyle="none",
                         exportselection=False, highlightthickness=0, yscrollcommand=scroll.set)
        box.pack(fill="both", expand=True)
        scroll.configure(command=box.yview)
        paths = []
        try:
            files = replay.recordings()
        except OSError:
            files = []
            notice.configure(text="无法访问录像目录", fg=ERROR)
        for path in files:
            try:
                item = replay.Replay.load(path)
            except (ValueError, OSError):
                continue
            stamp = path.name
            when = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}  {stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}"
            names = " / ".join(AI_MODE_NAMES.get(m, "玩家") for m in item.modes)
            result = ("、".join(str(i+1) for i in item.winners)+" 号胜" if item.winners
                      else "提前退出" if not item.end else "无胜者")
            paths.append(path)
            box.insert("end", f"  {when}    {item.b}×{item.b}    {item.rounds} 回合    {names}    {result}")
        if paths:
            box.selection_set(0)
        else:
            box.insert("end", "  暂无可播放的录像。完成对局或提前退出后会自动保存。")

        def open_selected(_event=None):
            if not paths or not box.curselection():
                return
            try:
                item = replay.Replay.load(paths[box.curselection()[0]])
                item.seek(0)
            except (ValueError, OSError):
                notice.configure(text="录像不可用，请重新打开列表", fg=ERROR)
                return
            self._show_playback(item)

        box.bind("<Double-Button-1>", open_selected)
        box.bind("<Return>", open_selected)
        CapsuleButton(foot, text="查看录像", px=px, width=174, height=56, font_size=15,
                      primary=True, enabled=bool(paths), command=open_selected,
                      surface=PANEL_BG).pack(side="right")

    def _show_playback(self, item):
        self._player_count = item.n
        self._build_game_screen()
        self._phase = "replay"
        self._playback = item
        self._engine = item.seek(0)
        self._playing = False
        px = self.px
        self._setup_panel.place_forget()
        self._game_start_button.place_forget()
        self._info_panel.place(x=px(36), y=px(30))
        self._game_back_button.bind("<Button-1>", lambda _event: self._return_to_room())
        self._draw_board(item.b)
        self._create_ranking_panel()
        controls = tk.Frame(self._frame, bg=PANEL_BG, padx=px(14), pady=px(14))
        controls.place(x=px(36), y=px(167), width=px(268))
        self._play_status = tk.Label(controls, fg=ACCENT, bg=PANEL_BG, font=(FONT, -px(18), "bold"))
        self._play_status.pack(anchor="w")
        self._position = tk.IntVar(controls, 0)
        slider = tk.Scale(controls, variable=self._position, from_=0, to=item.rounds,
                          command=self._scrub, showvalue=False, orient="horizontal",
                          bg=PANEL_BG, highlightthickness=0, troughcolor=BORDER,
                          activebackground=ACCENT, sliderlength=px(18), bd=0)
        slider.pack(fill="x", pady=px(12))
        def button(parent, title, command):
            widget = tk.Button(parent, text=title, bg=ACCENT, fg="white", relief="flat",
                               font=(FONT, -px(15)), padx=px(6), pady=px(8), cursor="hand2",
                               activebackground=ACCENT_HOVER, activeforeground="white", command=command)
            widget.pack(side="left", fill="x", expand=True, padx=px(2))
            return widget
        nav = tk.Frame(controls, bg=PANEL_BG)
        nav.pack(fill="x")
        button(nav, "上一步", lambda: self._step_replay(-1))
        self._play_button = button(nav, "播放", self._toggle_replay)
        button(nav, "下一步", lambda: self._step_replay(1))
        rates = tk.Frame(controls, bg=PANEL_BG)
        rates.pack(fill="x", pady=(px(16), px(6)))
        self._rate = tk.IntVar(controls, 1)
        for rate in (1, 2, 4, 8):
            tk.Radiobutton(rates, text=f"{rate}×", variable=self._rate, value=rate,
                           indicatoron=False, selectcolor=BORDER, fg=TEXT, bg=CELL_BG,
                           font=(FONT, -px(16)), relief="flat", pady=px(6)
                           ).pack(side="left", fill="x", expand=True)
        back = tk.Frame(controls, bg=PANEL_BG)
        back.pack(fill="x", pady=(px(10), 0))
        button(back, "返回录像列表", self._back_to_recordings)
        self._seek_replay(0)

    def _back_to_recordings(self):
        self._return_to_room()
        self._open_recordings()

    def _scrub(self, value):
        if self._phase == "replay" and int(value) != self._engine.round_no:
            self._pause_replay()
            self._seek_replay(int(value))

    def _pause_replay(self):
        self._playing = False
        self._cancel_timers()
        self._play_button.configure(text="播放")

    def _toggle_replay(self):
        if self._playing:
            self._pause_replay()
            return
        if self._engine.round_no == self._playback.rounds:
            self._seek_replay(0)
        self._playing = True
        self._play_button.configure(text="暂停")
        self._tick_replay()

    def _tick_replay(self):
        if self._phase != "replay" or not self._playing:
            return
        self._seek_replay(self._engine.round_no + 1)
        if self._playing:
            self._schedule_after(round(500/self._rate.get()), self._tick_replay)

    def _step_replay(self, delta):
        self._pause_replay()
        self._seek_replay(self._engine.round_no + delta)

    def _seek_replay(self, turn):
        try:
            self._engine = self._playback.seek(turn)
        except ValueError as exc:
            self._pause_replay()
            self._play_status.configure(text=str(exc), fg=ERROR)
            return
        self._position.set(self._engine.round_no)
        self._render_game()
        self._render_ranking()
        self._update_info()
        status = f"录像 · 共 {self._playback.rounds} 回合"
        if self._engine.round_no == self._playback.rounds:
            self._pause_replay()
            winners = self._engine.winners
            status = ("、".join(str(i+1) for i in winners)+" 号胜出" if winners
                      else "录像结束 · 提前退出" if not self._engine.game_over else "无胜者")
        self._play_status.configure(text=status, fg=ACCENT)

    def _describe_choice(self, index: int, choice: dict | None) -> tuple[str, str]:
        if choice is None:
            return "未选择", "点击选择"
        kind = choice.get("kind")
        if kind == "human":
            controls = "W A S D" if index == 0 else "↑ ↓ ← →"
            return "玩家", f"{controls} · 点击更换"
        if kind == "ai":
            label = AI_MODE_NAMES.get(choice.get("ai_mode", ""), "AI")
            return label, AI_MODE_HINTS.get(choice.get("ai_mode"), "点击更换")
        return "空", "这个位置无人 · 点击更换"

    def _allowed_options(self, seat_index: int) -> list[tuple[str, tuple[str, str | None]]]:
        options: list[tuple[str, tuple[str, str | None]]] = []
        if seat_index < 2:
            options.append(("玩家", ("human", None)))
        for mode, label in AI_MODE_OPTIONS:
            options.append((label, ("ai", mode)))
        if self.slots == 4 and seat_index == 3:
            options.append(("空", ("empty", None)))
        return options

    def _open_picker(self, seat_index: int) -> None:
        if self._phase != "room":
            return
        self._destroy_picker()
        options = self._allowed_options(seat_index)
        count = len(options)

        panel_w = self.px(880)
        rows = (count+2)//3
        panel_h = self.px(108 + rows*(86 if rows>4 else 98))
        px = self.px

        shadow = tk.Frame(self._frame, bg=PANEL_SHADOW)
        shadow.place(
            relx=0.5,
            rely=0.5,
            anchor="center",
            width=panel_w,
            height=panel_h,
            x=px(9),
            y=px(11),
        )
        panel = tk.Frame(
            self._frame,
            bg=PANEL_BG,
            highlightbackground=BORDER,
            highlightthickness=px(1),
        )
        panel.place(
            relx=0.5,
            rely=0.5,
            anchor="center",
            width=panel_w,
            height=panel_h,
        )
        panel.lift()

        header = tk.Frame(panel, bg=PANEL_BG)
        header.pack(fill="x", padx=px(28), pady=(px(22), px(10)))
        tk.Label(
            header,
            text=f"选择位置 {seat_index + 1}",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 22, "bold"),
        ).pack(side="left")
        close_button = _circle_close_button(
            header,
            px,
            PANEL_BG,
            self._destroy_picker,
            size=34,
        )
        close_button.pack(side="right")

        grid = tk.Frame(panel, bg=PANEL_BG)
        grid.pack(fill="both", expand=True, padx=px(20), pady=(px(2), px(20)))
        for c in range(3):
            grid.columnconfigure(c, weight=1, uniform="columns")
        for r in range(rows):
            grid.rowconfigure(r, weight=1, uniform="rows")
        for j, (label, key) in enumerate(options):
            hint = AI_MODE_HINTS.get(key[1], ("W A S D" if seat_index == 0 else "方向键")
                                     if key[0] == "human" else "三人开局")
            current = self.choices[seat_index] or {}
            chosen = (current.get("kind"), current.get("ai_mode")) == key
            # 玩家和空位各用整行，十二种打法始终呈现为四行三列。
            if key[0] == "ai":
                offset = int(seat_index < 2)
                row, col, span = offset+(j-offset)//3, (j-offset)%3, 1
            else:
                row, col, span = (0 if key[0] == "human" else rows-1), 0, 3
            tk.Button(grid, text=f"{label}\n{hint}", cursor="hand2",
                      font=(FONT, -px(16), "bold"), relief="flat", borderwidth=0,
                      bg=ACCENT if chosen else "#efe8d9", fg="white" if chosen else TEXT,
                      activebackground=ACCENT_HOVER, activeforeground="white",
                      command=lambda k=key: self._choose_choice(seat_index, k)
                      ).grid(row=row, column=col, columnspan=span,
                             padx=px(5), pady=px(5), sticky="nsew")

        self._picker_shadow = shadow
        self._picker_panel = panel

    def _choose_choice(self, seat_index: int, key: tuple[str, str | None]) -> None:
        kind, mode = key
        if kind == "human":
            self.choices[seat_index] = {"kind": "human"}
        elif kind == "ai":
            self.choices[seat_index] = {"kind": "ai", "ai_mode": mode}
        else:
            self.choices[seat_index] = {"kind": "empty"}
        self._normalize_choices()
        self._destroy_picker()
        self._build_room()

    def _normalize_choices(self) -> None:
        # 第二个位置选了玩家而第一个位置没选玩家 → 交换这两个位置的选择。
        if self.slots >= 2:
            second = self.choices[1]
            first = self.choices[0]
            if (
                second is not None
                and second.get("kind") == "human"
                and (first is None or first.get("kind") != "human")
            ):
                self.choices[0], self.choices[1] = self.choices[1], self.choices[0]

    def _start_from_room(self) -> None:
        if any(choice is None for choice in self.choices):
            return
        seats: list[dict] = []
        for choice in self.choices:
            if choice is None:
                return
            if choice.get("kind") == "empty":
                continue
            if choice.get("kind") == "human":
                seats.append({"kind": "human"})
            else:
                seats.append({"kind": "ai", "ai_mode": choice.get("ai_mode")})
        if not seats:
            return
        self._seats_config = seats
        self._player_count = len(seats)
        self._build_game_screen()

    # ------------------------------------------------------------------
    # 对局：初始界面与 start
    # ------------------------------------------------------------------
    def _build_game_screen(self) -> None:
        self._phase = "game_setup"
        self._engine = None
        self._round_active = False
        self._human_indices = [
            index
            for index, seat in enumerate(self._seats_config)
            if seat.get("kind") == "human"
        ]
        self._pending_human = {}
        self._speed = 1.0
        self._round_ms = 500.0
        self._clear_frame()
        self._cancel_timers()
        self._unbind_keys()
        self.host.set_topbar_visible(False)

        self._board_canvas = tk.Canvas(
            self._frame,
            bg=CELL_BG,
            highlightthickness=self.px(2),
            highlightbackground=BORDER,
        )

        self._build_setup_panel()
        self._build_info_panel()

        self._game_start_button = CapsuleButton(
            self._frame,
            text="start",
            command=self._on_start_clicked,
            px=self.px,
            width=300,
            height=105,
            font_size=34,
            primary=True,
            enabled=False,
            surface=CELL_BG,
        )
        self._game_start_button.place(relx=0.5, rely=0.5, anchor="center")

        self._countdown_label = tk.Label(
            self._frame,
            text="",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 90, "bold"),
            padx=self.px(36),
            pady=self.px(12),
            highlightthickness=self.px(1),
            highlightbackground=BORDER,
        )
        self._game_back_button = tk.Canvas(
            self._frame,
            width=self.px(56),
            height=self.px(48),
            bg=BG,
            borderwidth=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self._game_back_button.create_text(
            self.px(28),
            self.px(24),
            text="↩",
            fill=MUTED,
            font=(FONT, 36, "bold"),
        )
        self._game_back_button.bind(
            "<Button-1>",
            lambda _event: self._open_exit_confirm(),
        )
        self._game_back_button.place(
            relx=1.0,
            x=-self.px(24),
            y=self.px(12),
            anchor="ne",
        )
        self.host.update_idletasks()
        self._layout_game()

    def _build_setup_panel(self) -> None:
        px = self.px
        panel = tk.Frame(
            self._frame,
            bg=PANEL_BG,
            highlightbackground=BORDER,
            highlightthickness=px(1),
        )
        inner = tk.Frame(panel, bg=PANEL_BG)
        inner.pack(padx=px(22), pady=px(20))
        tk.Label(
            inner,
            text="对局设置",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 20, "bold"),
        ).pack(anchor="w")
        low, high = BOARD_LIMITS[self._player_count]
        min_b = low
        min_t = ((10 * min_b + 99) // 100) * 100
        tk.Label(
            inner,
            text=f"{self._player_count} 人局 · 棋盘 b：{low}～{high}",
            bg=PANEL_BG,
            fg=MUTED,
            font=(FONT, 12),
        ).pack(anchor="w", pady=(px(4), px(14)))

        tk.Label(
            inner,
            text="棋盘大小 b",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 13, "bold"),
        ).pack(anchor="w")
        self._b_var = tk.StringVar(value=str(min_b))
        self._b_entry = tk.Entry(
            inner,
            textvariable=self._b_var,
            font=(FONT, 18),
            width=10,
            justify="center",
            bg="#fffdf8",
            fg=TEXT,
            relief="flat",
            highlightthickness=px(1),
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            insertbackground=TEXT,
        )
        self._b_entry.pack(fill="x", pady=(px(4), px(12)))

        tk.Label(
            inner,
            text="回合上限 t",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 13, "bold"),
        ).pack(anchor="w")
        self._t_var = tk.StringVar(value=str(min_t))
        self._t_entry = tk.Entry(
            inner,
            textvariable=self._t_var,
            font=(FONT, 18),
            width=10,
            justify="center",
            bg="#fffdf8",
            fg=TEXT,
            relief="flat",
            highlightthickness=px(1),
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            insertbackground=TEXT,
        )
        self._t_entry.pack(fill="x", pady=(px(4), px(6)))

        tk.Label(
            inner,
            text="t 需为 100 的倍数，10b ≤ t ≤ 1000",
            bg=PANEL_BG,
            fg=MUTED,
            font=(FONT, 11),
            wraplength=px(250),
            justify="left",
        ).pack(anchor="w")

        tk.Label(
            inner,
            text="速度 v",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 13, "bold"),
        ).pack(anchor="w", pady=(px(12), 0))
        self._v_var = tk.StringVar(value="1")
        self._v_entry = tk.Entry(
            inner,
            textvariable=self._v_var,
            font=(FONT, 18),
            width=10,
            justify="center",
            bg="#fffdf8",
            fg=TEXT,
            relief="flat",
            highlightthickness=px(1),
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            insertbackground=TEXT,
        )
        self._v_entry.pack(fill="x", pady=(px(4), px(6)))

        tk.Label(
            inner,
            text="v 取 0.5～10，步长 0.1；每回合 = 1/(2v) 秒",
            bg=PANEL_BG,
            fg=MUTED,
            font=(FONT, 11),
            wraplength=px(250),
            justify="left",
        ).pack(anchor="w")

        self._setup_message = tk.Label(
            inner,
            text="参数合法，可以 start 了。",
            bg=PANEL_BG,
            fg=ACCENT,
            font=(FONT, 11),
            wraplength=px(250),
            justify="left",
        )
        self._setup_message.pack(anchor="w", pady=(px(12), 0))

        self._b_var.trace_add("write", self._on_setup_changed)
        self._t_var.trace_add("write", self._on_setup_changed)
        self._v_var.trace_add("write", self._on_setup_changed)
        self._setup_panel = panel

    def _build_info_panel(self) -> None:
        info = tk.Frame(self._frame, bg=BG)
        self._info_line1 = tk.Label(
            info,
            text="",
            bg=BG,
            fg=TEXT,
            font=(FONT, 30, "bold"),
        )
        self._info_line1.pack(anchor="w")
        self._info_line2 = tk.Label(
            info,
            text="",
            bg=BG,
            fg=TEXT,
            font=(FONT, 17, "bold"),
        )
        self._info_line2.pack(anchor="w", pady=(self.px(6), 0))
        self._info_panel = info

    def _layout_game(self) -> None:
        width = self._frame.winfo_width()
        height = self._frame.winfo_height()
        if width <= 10 or height <= 10:
            self._schedule_after(50, self._layout_game)
            return
        panel_w = self.px(280)
        max_by_width = width - 2 * (panel_w + self.px(70))
        max_by_height = height - 2 * self.px(26)
        self._board_max_side = max(
            self.px(200),
            min(max_by_width, max_by_height),
        )
        self._layout_ready = True
        if self._setup_panel is not None:
            self._setup_panel.place(
                x=self.px(36),
                y=self.px(30),
                anchor="nw",
            )
        preview_cells = BOARD_LIMITS[self._player_count][0]
        self._draw_board(preview_cells)
        self._validate_setup()

    def _on_setup_changed(self, *_args) -> None:
        self._validate_setup()

    @staticmethod
    def _parse_speed(text: str) -> float | None:
        try:
            value = Decimal(text.strip())
        except InvalidOperation:
            return None
        if not value.is_finite():
            return None
        if value < Decimal("0.5") or value > Decimal("10"):
            return None
        if (value * 10) != (value * 10).to_integral_value():
            return None
        return float(value)

    def _parse_setup_fields(self):
        b_text = self._b_var.get().strip() if self._b_var is not None else ""
        t_text = self._t_var.get().strip() if self._t_var is not None else ""
        v_text = self._v_var.get().strip() if self._v_var is not None else ""
        if not b_text or not t_text or not v_text:
            return None, "填写 b、t、v 后即可开始", MUTED, False
        try:
            b = int(b_text)
            t = int(t_text)
        except ValueError:
            return None, "b 和 t 都需要填写整数。", ERROR, False
        ok, error = validate_params(self._player_count, b, t)
        if not ok:
            return None, error, ERROR, False
        v = self._parse_speed(v_text)
        if v is None:
            return (
                None,
                "速度 v 必须在 0.5～10 之间，且是 0.1 的倍数。",
                ERROR,
                False,
            )
        return (b, t, v), "参数合法，可以 start 了。", ACCENT, True

    def _validate_setup(self) -> None:
        if (
            self._phase != "game_setup"
            or self._engine is not None
            or not self._layout_ready
            or self._game_start_button is None
        ):
            if self._game_start_button is not None:
                self._game_start_button.set_enabled(False)
            return

        _parsed, message, color, valid = self._parse_setup_fields()
        self._setup_message.configure(text=message, fg=color)
        self._game_start_button.set_enabled(valid)

    def _draw_board(self, cell_count: int) -> None:
        if self._board_canvas is None or self._board_max_side <= 0:
            return
        self._cell_count = cell_count
        self._cell_size = max(6, self._board_max_side // cell_count)
        side = self._cell_size * cell_count
        self._board_canvas.configure(width=side, height=side)
        self._board_canvas.delete("all")
        self._board_canvas.place(relx=0.5, rely=0.5, anchor="center")

        cell_items: dict[tuple[int, int], int] = {}
        canvas = self._board_canvas
        cell_size = self._cell_size
        for x in range(1, cell_count + 1):
            for y in range(1, cell_count + 1):
                x0 = (x - 1) * cell_size
                y0 = (cell_count - y) * cell_size
                item = canvas.create_rectangle(
                    x0,
                    y0,
                    x0 + cell_size,
                    y0 + cell_size,
                    fill=CELL_BG,
                    outline=CELL_LINE,
                    width=1,
                    tags=("cell",),
                )
                cell_items[(x, y)] = item
        self._cell_items = cell_items
        self._rendered_labels = {cell: None for cell in cell_items}
        if self._engine is not None:
            self._render_game()

    def _cell_style(self, label) -> dict:
        if label is None:
            return {"fill": CELL_BG, "outline": CELL_LINE, "width": 1, "dash": ()}
        owner, kind = label
        base = PLAYER_COLORS[owner % len(PLAYER_COLORS)][0]
        if kind == "all":
            return {
                "fill": _blend(base, CELL_BG, 0.58),
                "outline": CELL_LINE,
                "width": 1,
                "dash": (),
            }
        return {
            "fill": _blend(base, CELL_BG, 0.18),
            "outline": base,
            "width": 1,
            "dash": (3, 2),
        }

    def _render_game(self) -> None:
        if self._engine is None or self._board_canvas is None:
            return
        canvas = self._board_canvas
        for cell, item in self._cell_items.items():
            label = self._engine.board.get(cell)
            if self._rendered_labels.get(cell) == label:
                continue
            style = self._cell_style(label)
            canvas.itemconfigure(item, **style)
            self._rendered_labels[cell] = label

        canvas.delete("capital")
        canvas.delete("piece")

        cell_size = self._cell_size
        if cell_size <= 0:
            return

        def center(cell: tuple[int, int]) -> tuple[float, float]:
            x, y = cell
            return (
                (x - 0.5) * cell_size,
                (self._cell_count - y + 0.5) * cell_size,
            )

        # 王城环。
        ring_radius = cell_size * 0.41
        for player in self._engine.players:
            if not player.alive or player.capital is None:
                continue
            cx, cy = center(player.capital)
            canvas.create_oval(
                cx - ring_radius,
                cy - ring_radius,
                cx + ring_radius,
                cy + ring_radius,
                outline=CAPITAL_RING,
                width=max(2, int(round(cell_size * 0.08))),
                tags=("capital",),
            )

        # 角色棋子。
        radius = max(4.0, cell_size * 0.30)
        font_pt = max(7, int(round(cell_size * 0.27)))
        for player in self._engine.players:
            if not player.alive or player.piece is None:
                continue
            accent, _hover = PLAYER_COLORS[player.index % len(PLAYER_COLORS)]
            cx, cy = center(player.piece)
            canvas.create_oval(
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
                fill=accent,
                outline="#fffdf8",
                width=max(1, int(round(cell_size * 0.03))),
                tags=("piece",),
            )
            canvas.create_text(
                cx,
                cy,
                text=str(player.index + 1),
                fill="#ffffff",
                font=(FONT, font_pt, "bold"),
                tags=("piece",),
            )

    def _update_info(self, round_no: int | None = None) -> None:
        if self._engine is None or self._info_line1 is None:
            return
        current = self._engine.round_no if round_no is None else round_no
        self._info_line1.configure(text=f"{self._engine.b}×{self._engine.b}")
        self._info_line2.configure(
            text=f"当前回合：{current} / {self._engine.t}"
        )

    def _on_start_clicked(self) -> None:
        if (
            self._phase != "game_setup"
            or self._engine is not None
            or self._game_start_button is None
        ):
            return
        parsed, message, color, valid = self._parse_setup_fields()
        if not valid or parsed is None:
            self._setup_message.configure(text=message, fg=color)
            return
        b, t, v = parsed

        try:
            engine = TerritoryGame(b, t, self._seats_config)
        except ValueError as exc:
            self._setup_message.configure(text=str(exc), fg=ERROR)
            return

        self._engine = engine
        self._recorder = replay.Recorder(engine)
        self._save_notice = ""
        self._b_value = b
        self._speed = v
        self._round_ms = 1000.0 / (2.0 * v)
        self._human_indices = [
            index
            for index, seat in enumerate(self._seats_config)
            if seat.get("kind") == "human"
        ]
        self._phase = "countdown"
        self._setup_panel.place_forget()
        self._info_panel.place(
            x=self.px(36),
            y=self.px(30),
            anchor="nw",
        )
        self._game_start_button.set_enabled(False)
        self._game_start_button.place_forget()

        self._draw_board(b)
        self._render_game()
        self._create_ranking_panel()
        self._update_info(0)

        self._show_countdown("3")
        self._schedule_after(
            self.COUNTDOWN_MS,
            lambda: self._countdown_step(2),
        )

    def _show_countdown(self, text: str) -> None:
        if self._countdown_label is None:
            return
        self._countdown_label.configure(text=text)
        self._countdown_label.place(relx=0.5, rely=0.5, anchor="center")
        self._countdown_label.lift()

    def _countdown_step(self, value: int) -> None:
        if self._engine is None or self._phase != "countdown":
            return
        if value > 0:
            self._show_countdown(str(value))
            self._schedule_after(
                self.COUNTDOWN_MS,
                lambda: self._countdown_step(value - 1),
            )
            return
        if self._countdown_label is not None:
            self._countdown_label.place_forget()
        self._begin_gameplay()

    # ------------------------------------------------------------------
    # 对局：回合调度与输入
    # ------------------------------------------------------------------
    def _begin_gameplay(self) -> None:
        if self._engine is None:
            return
        self._phase = "running"
        self.host.focus_set()
        self._bind_keys()
        self._start_round()

    def _start_round(self) -> None:
        if self._engine is None or self._phase != "running":
            return
        if self._engine.game_over:
            return
        self._pending_human = {index: None for index in self._human_indices}
        self._engine.begin_round()
        self._round_active = True
        self._update_info()
        self._schedule_after(
            max(1, int(round(self._round_ms))),
            self._finish_round,
        )

    def _finish_round(self) -> None:
        self._round_active = False
        if self._engine is None or self._phase != "running":
            return

        actions: dict[int, str | None] = {}
        for player in self._engine.players:
            if not player.alive:
                continue
            if player.kind == "human":
                actions[player.index] = self._pending_human.get(player.index)
            else:
                actions[player.index] = self._engine.choose_ai_action(player.index)

        self._engine.resolve_round(actions)
        self._recorder.record(actions)
        self._render_game()
        self._update_info()
        self._render_ranking()

        if self._engine.game_over:
            self._round_active = False
            self._phase = "result"
            self._save_recording()
            self._unbind_keys()
            self._show_result()
            return

        self._start_round()

    def _bind_keys(self) -> None:
        self._unbind_keys()
        if not self._human_indices:
            return
        sequences: list[str] = []
        if 0 in self._human_indices:
            sequences.extend(["w", "a", "s", "d", "W", "A", "S", "D"])
        if 1 in self._human_indices:
            sequences.extend(["Up", "Down", "Left", "Right"])
        for seq in sequences:
            funcid = self.host.bind(f"<{seq}>", self._on_key, add="+")
            self._key_binds.append((f"<{seq}>", funcid))

    def _unbind_keys(self) -> None:
        for sequence, funcid in list(self._key_binds):
            try:
                self.host.unbind(sequence, funcid)
            except tk.TclError:
                pass
        self._key_binds.clear()

    def _on_key(self, event) -> None:
        if (
            self._confirm_panel is not None
            or not self._round_active
            or self._phase != "running"
            or self._engine is None
        ):
            return
        symbol = event.keysym
        action = None
        player_index = None
        if 0 in self._human_indices and symbol.lower() in P1_KEYS:
            player_index = 0
            action = P1_KEYS[symbol.lower()]
        elif 1 in self._human_indices and symbol in P2_KEYS:
            player_index = 1
            action = P2_KEYS[symbol]
        if player_index is None or action is None:
            return
        if not self._engine.players[player_index].alive:
            return
        if self._pending_human.get(player_index) is None:
            self._pending_human[player_index] = action

    # ------------------------------------------------------------------
    # 结果与返回房间
    # ------------------------------------------------------------------
    def _player_label(self, player_index: int) -> str:
        if self._engine is None:
            return f"玩家 {player_index + 1}"
        player = self._engine.players[player_index]
        if player.kind == "human":
            return f"玩家 {player_index + 1}"
        return f"{AI_MODE_NAMES.get(player.ai_mode or '', 'AI')} {player_index + 1}"

    def _show_result(self) -> None:
        if self._engine is None:
            return
        if self._result_panel is not None:
            try:
                self._result_panel.destroy()
            except tk.TclError:
                pass

        engine = self._engine
        winners = engine.winners
        if len(winners) == 1:
            winner_text = f"第一名：{self._player_label(winners[0])}"
        elif winners:
            winner_text = "并列第一：" + "、".join(
                self._player_label(index) for index in winners
            )
        else:
            winner_text = "没有获胜者"

        if engine.end_reason == "last":
            reason_text = "其余玩家全部出局"
        elif engine.end_reason == "time":
            reason_text = "回合上限已到，按占地判定"
        else:
            reason_text = "对局结束"

        panel = tk.Frame(
            self._frame,
            bg=PANEL_BG,
            highlightbackground=BORDER,
            highlightthickness=self.px(1),
        )
        content = tk.Frame(panel, bg=PANEL_BG)
        content.pack(padx=self.px(38), pady=self.px(30))
        tk.Label(
            content,
            text="对局结束",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 30, "bold"),
        ).pack()
        tk.Label(
            content,
            text=winner_text,
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 21, "bold"),
            wraplength=self.px(860),
            justify="center",
        ).pack(pady=(self.px(10), self.px(6)))
        tk.Label(
            content,
            text=reason_text,
            bg=PANEL_BG,
            fg=MUTED,
            font=(FONT, 13),
        ).pack(pady=(0, self.px(22)))

        tk.Label(
            content,
            text=self._save_notice + "    点击右上角 ↩ 退出对局",
            bg=PANEL_BG,
            fg=MUTED,
            font=(FONT, 13),
        ).pack()

        panel.place(relx=0.5, rely=0.5, anchor="center")
        panel.lift()
        self._result_panel = panel

    def _ranking_height(self) -> int:
        player_count = len(self._engine.players) if self._engine else 0
        return 44 + player_count * 80 + 8

    def _create_ranking_panel(self) -> None:
        if self._engine is None:
            return
        self._ranking_canvas = tk.Canvas(
            self._frame,
            width=self.px(360),
            height=self.px(self._ranking_height()),
            bg=BG,
            highlightthickness=0,
            borderwidth=0,
        )
        self._ranking_canvas.place(
            relx=1.0,
            x=-self.px(36),
            y=self.px(84),
            anchor="ne",
        )
        self._render_ranking()

    def _render_ranking(self) -> None:
        canvas = self._ranking_canvas
        engine = self._engine
        if canvas is None or engine is None:
            return

        canvas.delete("all")
        width = self.px(360)
        height = self.px(self._ranking_height())
        _fill_rounded(canvas, 0, 0, width, height, self.px(18), BORDER)
        _fill_rounded(
            canvas,
            self.px(1),
            self.px(1),
            width - self.px(1),
            height - self.px(1),
            max(2, self.px(17)),
            PANEL_BG,
        )
        canvas.create_text(
            self.px(20),
            self.px(22),
            text="实时占地排名",
            anchor="w",
            fill=MUTED,
            font=(FONT, 14, "bold"),
        )

        alive_rows: list[tuple[int, int, bool]] = []
        dead_rows: list[tuple[int, int, bool]] = []
        for player in engine.players:
            row = (player.index, engine.land_count(player.index), player.alive)
            if player.alive:
                alive_rows.append(row)
            else:
                dead_rows.append(row)
        alive_rows.sort(key=lambda item: (-item[1], item[0]))
        dead_rows.sort(key=lambda item: item[0])
        ordered = alive_rows + dead_rows
        max_land = max((item[1] for item in alive_rows), default=0) or 1

        for row_index, (index, land, alive_flag) in enumerate(ordered):
            row_y = self.px(44 + row_index * 80)
            accent = PLAYER_COLORS[index % len(PLAYER_COLORS)][0]
            avatar_fill = accent if alive_flag else "#b9b2a5"
            name_fill = TEXT if alive_flag else MUTED

            if alive_flag:
                canvas.create_text(
                    self.px(20),
                    row_y + self.px(23),
                    text=str(row_index + 1),
                    fill=TEXT,
                    font=(FONT, 18, "bold"),
                )

            cx = self.px(54)
            cy = row_y + self.px(22)
            radius = self.px(18)
            canvas.create_oval(
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
                fill=avatar_fill,
                outline="",
            )
            canvas.create_text(
                cx,
                cy,
                text=f"P{index + 1}",
                fill="#fffdf8" if alive_flag else "#f1ece2",
                font=(FONT, 13, "bold"),
            )
            canvas.create_text(
                self.px(80),
                row_y + self.px(22),
                text=self._player_label(index),
                anchor="w",
                fill=name_fill,
                font=(
                    FONT,
                    12 if len(self._player_label(index)) <= 14 else -self.px(14),
                    "bold",
                ),
            )

            if not alive_flag:
                continue

            bar_y0 = row_y + self.px(48)
            bar_y1 = row_y + self.px(60)
            track_x0 = self.px(80)
            track_x1 = self.px(290)
            bar_radius = (bar_y1 - bar_y0) / 2
            _fill_rounded(
                canvas,
                track_x0,
                bar_y0,
                track_x1,
                bar_y1,
                bar_radius,
                "#ece5d8",
            )
            track_width = track_x1 - track_x0
            bar_width = int(track_width * land / max_land)
            if land > 0:
                bar_width = max(bar_width, self.px(6))
                _fill_rounded(
                    canvas,
                    track_x0,
                    bar_y0,
                    track_x0 + min(bar_width, track_width),
                    bar_y1,
                    bar_radius,
                    accent,
                )
            canvas.create_text(
                self.px(344),
                (bar_y0 + bar_y1) / 2,
                text=str(land),
                anchor="e",
                fill=TEXT,
                font=(FONT, 15, "bold"),
            )

    def _open_exit_confirm(self) -> None:
        if self._confirm_panel is not None or self._phase == "room":
            return
        px = self.px
        panel_w = px(520)
        panel_h = px(270)

        shadow = tk.Frame(self._frame, bg=PANEL_SHADOW)
        shadow.place(
            relx=0.5,
            rely=0.5,
            anchor="center",
            width=panel_w,
            height=panel_h,
            x=px(9),
            y=px(11),
        )
        panel = tk.Frame(
            self._frame,
            bg=PANEL_BG,
            highlightbackground=BORDER,
            highlightthickness=px(1),
        )
        panel.place(
            relx=0.5,
            rely=0.5,
            anchor="center",
            width=panel_w,
            height=panel_h,
        )
        panel.lift()

        inner = tk.Frame(panel, bg=PANEL_BG)
        inner.pack(expand=True, padx=px(30), pady=px(22))
        tk.Label(
            inner,
            text="确定退出对局吗？",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 24, "bold"),
        ).pack()
        tk.Label(
            inner,
            text="退出后本局进度不会保留，将返回房间。",
            bg=PANEL_BG,
            fg=MUTED,
            font=(FONT, 12),
        ).pack(pady=(px(8), px(20)))

        buttons = tk.Frame(inner, bg=PANEL_BG)
        buttons.pack()
        CapsuleButton(
            buttons,
            text="继续对局",
            command=self._close_exit_confirm,
            px=px,
            width=170,
            height=62,
            font_size=20,
            primary=True,
            surface=PANEL_BG,
        ).pack(side="left", padx=px(8))
        CapsuleButton(
            buttons,
            text="确认退出",
            command=self._confirm_exit,
            px=px,
            width=170,
            height=62,
            font_size=20,
            primary=False,
            surface=PANEL_BG,
        ).pack(side="left", padx=px(8))

        self._confirm_shadow = shadow
        self._confirm_panel = panel

    def _close_exit_confirm(self) -> None:
        for attr in ("_confirm_panel", "_confirm_shadow"):
            widget = getattr(self, attr, None)
            if widget is not None:
                try:
                    widget.destroy()
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _confirm_exit(self) -> None:
        self._close_exit_confirm()
        self.return_to_room()

    @property
    def in_room(self) -> bool:
        return self._phase == "room"

    def return_to_room(self) -> None:
        self._return_to_room()

    def _return_to_room(self) -> None:
        self._save_recording()
        self._playback = None
        self._cancel_timers()
        self._unbind_keys()
        self._engine = None
        self._round_active = False
        self._phase = "room"
        self._pending_human = {}
        self._build_room()


def create_session(host, mode: str) -> TerritorySession:
    """供目录应用调用的工厂函数。"""
    return TerritorySession(host, mode)
