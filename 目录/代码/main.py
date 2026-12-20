"""博弈问题 - 游戏目录界面（全屏高清版）。

桌面快捷方式启动这个文件后，会全屏显示游戏目录：
每个游戏对应一个按钮，点进去是它的玩法子应用；
按钮列末尾还有一个“……”按钮，用来提示后续还会加入更多游戏。
目前 领土对决 与 魔改21点 都已提供房间与基础对局。
"""

from pathlib import Path
import sys
import tkinter as tk
import tkinter.font as tkfont

sys.dont_write_bytecode = True

try:
    import ctypes
except ImportError:  # pragma: no cover - Windows 下总能导入
    ctypes = None

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GAMES_DIR = PROJECT_ROOT / "游戏"
TERRITORY_CODE_DIR = GAMES_DIR / "领土对决" / "代码"
WITCH_CODE_DIR = GAMES_DIR / "魔改21点" / "代码"
if str(TERRITORY_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(TERRITORY_CODE_DIR))
if str(WITCH_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(WITCH_CODE_DIR))

from territory_ui import TerritorySession  # noqa: E402
from witch_ui import WITCH_RULES_TEXT, WitchSession  # noqa: E402
from witch_replay_ui import WitchReplaySession  # noqa: E402

BG = "#f3eee3"
TEXT = "#25302c"
MUTED = "#6f6a60"
ACCENT = "#2f5d50"
ACCENT_HOVER = "#3e7564"
BORDER = "#ded7c8"
FONT = "Microsoft YaHei UI"
SHADOW_TARGET = "#6b604d"
TOAST_BG = "#d7d0c1"
PANEL_BG = "#fbf8f1"
PANEL_SHADOW = "#d8d0bf"
RULES_TEXT = """【目标】
活到最后，或在对局结束时占领最多的格子。

【基本操作】
· 每局 2～4 名玩家（最多 2 名真人，其余由 AI 补足）；每人有一座王城和一枚棋子。每 0.5 秒结算一个回合。
· 玩家 1：WASD 移动；玩家 2（如果有真人）：方向键移动。每回合按下的第一个方向键决定行动，之后再按无效；整个回合没有按键则原地不动。

【占格与圈地】
· 走进无主格或对手的格子时，该格会变成你的临时格；若对手正站在上面，对手会被送回王城。
· 走进自己的格子会触发圈地：所有自己的临时格变成自己的格，被自己的格子围住的区域也归你。围地只按上下左右判断，棋盘边缘不能当墙。
· 被圈住的区域内，对手的自己的格、临时格和王城都会归你；圈到对手的王城时，对手立即阵亡。
· 圈地时若拿走了对手的临时格，对手失去其余全部临时格并回到王城。

【回城与阵亡】
· 对手踩到你的任意临时格时，你失去全部临时格并立刻回到王城；如果你脚下的格子被对手占去，也会立刻回到王城。
· 在棋盘边缘朝棋盘外移动会跨出棋盘，失去全部临时格并回到王城，但不会失去自己的格。
· 王城被对手踩到只是“沦陷”；只有当王城被对手圈成自己的格时，你才阵亡。回到自己的王城会立刻收复它。
· 阵亡后，你剩余的格子变为无主格，可以继续观战或退出对局。

【胜负】
· 只剩一名玩家时，该玩家立即获胜。
· 否则到达回合上限时，自己的格与临时格数量最多的玩家获胜；数量相同则平局。
"""

# 目录里优先按这个顺序显示；以后新加的游戏若不在其中，会按名称排在后面。
GAME_ORDER = ["领土对决", "魔改21点"]

# 每个游戏卡片一套颜色：(正常, 按下/悬停)
GAME_PALETTES = [
    ("#2f5d50", "#3e7564"),
    ("#8a5a44", "#a06c54"),
    ("#3f5674", "#506b8d"),
    ("#6f5a88", "#836da0"),
]


def enable_high_dpi() -> None:
    """让 Windows 把窗口按真实 DPI 绘制，避免高分屏发虚。"""
    if sys.platform != "win32" or ctypes is None:
        return

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except (AttributeError, OSError):
        pass

    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


def discover_games() -> list[str]:
    """扫描 游戏/ 下的子文件夹，优先按 GAME_ORDER 指定的顺序排列。"""
    if not GAMES_DIR.is_dir():
        return []
    names = [
        folder.name
        for folder in GAMES_DIR.iterdir()
        if folder.is_dir() and not folder.name.startswith((".", "_"))
    ]
    ordered = [name for name in GAME_ORDER if name in names]
    others = sorted(name for name in names if name not in GAME_ORDER)
    return ordered + others


def _blend(color_a: str, color_b: str, ratio: float) -> str:
    """混色：ratio=0 返回 color_a，ratio=1 返回 color_b。"""
    point_a = tuple(int(color_a[i:i + 2], 16) for i in (1, 3, 5))
    point_b = tuple(int(color_b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(
        f"{round(a + (b - a) * ratio):02x}" for a, b in zip(point_a, point_b)
    )


def _draw_pill(
    canvas: tk.Canvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    fill: str,
) -> None:
    """在任意 Canvas 上画一枚两端为半圆的胶囊。"""
    radius = (y1 - y0) / 2
    canvas.create_oval(x0, y0, x0 + radius * 2, y1, fill=fill, outline=fill)
    canvas.create_oval(x1 - radius * 2, y0, x1, y1, fill=fill, outline=fill)
    canvas.create_rectangle(x0 + radius, y0, x1 - radius, y1, fill=fill, outline=fill)


class PillButton(tk.Canvas):
    """白色圆角长条按钮：柔和投影，悬停时轻轻浮起。"""

    WIDTH = 560
    HEIGHT = 104
    PAD_X = 18
    PAD_TOP = 6
    PAD_BOTTOM = 18
    FONT_SIZE = 28
    DOT_COUNT = 6
    DOT_RADIUS = 5
    DOT_PITCH = 20

    # (投影向下偏移, 向外扩张, 阴影浓度)：由外到内一层层加深。
    SHADOW_LAYERS = (
        (11.0, 5.0, 0.06),
        (8.0, 4.0, 0.10),
        (5.0, 2.5, 0.14),
        (2.0, 1.0, 0.18),
    )

    def __init__(self, parent, *, text, command, px, font_family, dots: bool = False):
        self._px = px
        self._text = text
        self._command = command
        self._dots = dots
        self._hovered = False
        self._font = tkfont.Font(family=font_family, size=self.FONT_SIZE, weight="bold")

        width = px(self.WIDTH + self.PAD_X * 2)
        height = px(self.HEIGHT + self.PAD_TOP + self.PAD_BOTTOM)
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=BG,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        px = self._px
        lift = 2.0 if self._hovered else 0.0
        x0 = px(self.PAD_X)
        x1 = x0 + px(self.WIDTH)
        y0 = px(self.PAD_TOP) - px(lift)
        y1 = y0 + px(self.HEIGHT)

        # 影子：外圈淡、内圈浓，紧贴按钮下缘的一层最深。
        shadow_shift = px(lift * 0.7)
        shadow_scale = 1.15 if self._hovered else 1.0
        for offset, expand, strength in self.SHADOW_LAYERS:
            color = _blend(BG, SHADOW_TARGET, strength * shadow_scale)
            self._pill(
                x0 - px(expand),
                y0 + px(offset) + shadow_shift - px(expand),
                x1 + px(expand),
                y1 + px(offset) + shadow_shift + px(expand),
                color,
            )

        body_fill = "#ffffff" if self._hovered else "#fffdf8"
        border_fill = "#d8cebc" if self._hovered else "#e5ddce"
        border = max(1, px(1))
        self._pill(x0, y0, x1, y1, border_fill)
        self._pill(x0 + border, y0 + border, x1 - border, y1 - border, body_fill)

        center_y = (y0 + y1) / 2
        if self._dots:
            self._draw_dots((x0 + x1) / 2, center_y)
        else:
            self.create_text(
                (x0 + x1) / 2,
                center_y,
                text=self._text,
                font=self._font,
                fill=TEXT,
                anchor="center",
            )

    def _draw_dots(self, center_x: float, center_y: float) -> None:
        """画一排水平居中、等距的大圆点。"""
        px = self._px
        radius = px(self.DOT_RADIUS)
        pitch = px(self.DOT_PITCH)
        first_x = center_x - pitch * (self.DOT_COUNT - 1) / 2
        for index in range(self.DOT_COUNT):
            x = first_x + index * pitch
            self.create_oval(
                x - radius,
                center_y - radius,
                x + radius,
                center_y + radius,
                fill=TEXT,
                outline=TEXT,
                tags="dot",
            )

    def _pill(self, x0: float, y0: float, x1: float, y1: float, fill: str) -> None:
        _draw_pill(self, x0, y0, x1, y1, fill)

    def _on_enter(self, _event=None) -> None:
        if not self._hovered:
            self._hovered = True
            self._draw()

    def _on_leave(self, _event=None) -> None:
        if self._hovered:
            self._hovered = False
            self._draw()

    def _on_click(self, _event=None) -> None:
        self._command()


class GameDirectoryApp(tk.Tk):
    TOAST_VISIBLE_MS = 1000
    TOAST_FADE_MS = 320
    TOAST_FAST_FADE_MS = 120
    TOAST_FADE_STEPS = 8

    def __init__(self):
        enable_high_dpi()
        super().__init__()

        self.title("游戏目录")
        self.configure(bg=BG)
        self._view = "directory"
        self._toast = None
        self._toast_after = None
        self._toast_text = "正在收集中"
        self._toast_phase = None
        self._toast_opacity = 0.0
        self._rules_window = None
        self._rules_shadow = None
        self._rules_text = None
        self._rules_close = None
        self._game_session = None
        self._ui_scale = max(1.0, self.winfo_fpixels("1i") / 96.0)

        # 显式设置 Tk 的缩放，point 单位的字体会跟着 DPI 一起变大。
        try:
            self.tk.call("tk", "scaling", self.winfo_fpixels("1i") / 72.0)
        except tk.TclError:
            pass

        try:
            self.attributes("-fullscreen", True)
        except tk.TclError:
            self.state("zoomed")

        self.bind("<Escape>", self._on_escape)

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self._build_topbar()

        self.content = tk.Frame(self, bg=BG)
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.show_directory()

    def px(self, value: float) -> int:
        """按屏幕 DPI 缩放像素尺寸。"""
        return int(round(value * self._ui_scale))

    def _on_title_click(self, _event=None) -> None:
        if self._view != "directory":
            self._go_back()

    def _go_back(self) -> None:
        if self._view == "directory":
            self.destroy()
            return
        if self._view == "territory_room" and self._game_session is not None:
            if self._game_session.in_room:
                self.show_territory_menu()
            return
        if self._view == "witch_room" and self._game_session is not None:
            if self._game_session.in_room:
                self.show_witch_menu()
            else:
                self._game_session.request_back()
            return
        if self._view == "witch_replay" and self._game_session is not None:
            self._game_session.request_back()
            return
        self.show_directory()

    def _set_page_title(self, text: str) -> None:
        self.page_title.configure(
            text=text,
            cursor="arrow" if text == "游戏目录" else "hand2",
        )
        if self._view == "directory":
            self.page_action.itemconfigure(
                self.page_action_text,
                text="退出",
                font=(FONT, 18, "bold"),
                fill=MUTED,
            )
        else:
            self.page_action.itemconfigure(
                self.page_action_text,
                text="↩",
                font=(FONT, 36, "bold"),
                fill=MUTED,
            )

    def _on_page_action(self, _event=None) -> None:
        self._go_back()

    def _build_topbar(self) -> None:
        top_area = tk.Frame(self, bg=BG)
        top_area.grid(row=0, column=0, sticky="ew")
        self._top_area = top_area

        topbar = tk.Frame(top_area, bg=BG)
        topbar.pack(fill="x", padx=self.px(50), pady=(self.px(26), self.px(12)))
        topbar.grid_columnconfigure(0, weight=1)

        self.page_title = tk.Label(
            topbar,
            text="游戏目录",
            bg=BG,
            fg=TEXT,
            font=(FONT, 32, "bold"),
        )
        self.page_title.grid(row=0, column=0, sticky="w")
        self.page_title.bind("<Button-1>", self._on_title_click)

        self.page_action = tk.Canvas(
            topbar,
            width=self.px(56),
            height=self.px(48),
            bg=BG,
            borderwidth=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.page_action.grid(row=0, column=1, sticky="ne")
        self.page_action_text = self.page_action.create_text(
            self.px(28),
            self.px(24),
            text="退出",
            fill=MUTED,
            font=(FONT, 18, "bold"),
        )
        self.page_action.bind("<Button-1>", self._on_page_action)

        tk.Frame(
            top_area,
            bg=BORDER,
            height=max(1, self.px(1)),
        ).pack(fill="x", padx=self.px(50))

    def set_topbar_visible(self, visible: bool) -> None:
        if visible:
            self._top_area.grid()
        else:
            self._top_area.grid_remove()

    def _clear(self) -> None:
        if self._game_session is not None:
            self._game_session.destroy()
            self._game_session = None
        self._close_rules()
        self._cancel_toast()
        for widget in self.content.winfo_children():
            widget.destroy()

    def _cancel_toast_timer(self) -> None:
        if self._toast_after is not None:
            try:
                self.after_cancel(self._toast_after)
            except tk.TclError:
                pass
            self._toast_after = None

    def _cancel_toast(self) -> None:
        self._cancel_toast_timer()
        if self._toast is not None:
            try:
                self._toast.destroy()
            except tk.TclError:
                pass
            self._toast = None
        self._toast_phase = None
        self._toast_opacity = 0.0

    def _create_toast(self, text: str) -> None:
        self._cancel_toast_timer()
        self._toast_text = text
        toast = tk.Canvas(
            self.content,
            width=self.px(320),
            height=self.px(88),
            bg=BG,
            bd=0,
            highlightthickness=0,
        )
        self._toast = toast
        self._toast_phase = "visible"
        toast.place(relx=0.5, rely=0.84, anchor="center")
        toast.tk.call("raise", toast._w)
        self._paint_toast(1.0)
        self._toast_after = self.after(self.TOAST_VISIBLE_MS, self._on_visible_end)

    def _on_visible_end(self) -> None:
        self._toast_after = None
        self._begin_fade(fast=False, restart=False)

    def _show_toast(self, text: str = "正在收集中") -> None:
        """首次点击显示提示；提示还在时再次点击，先迅速淡出再重新弹出一次。"""
        if self._toast is None:
            self._create_toast(text)
            return
        self._toast_text = text
        if self._toast_phase == "fading_fast":
            return
        self._begin_fade(fast=True, restart=True)

    def _begin_fade(self, *, fast: bool, restart: bool) -> None:
        self._cancel_toast_timer()
        toast = self._toast
        if toast is None:
            return
        steps = self.TOAST_FADE_STEPS
        duration = self.TOAST_FAST_FADE_MS if fast else self.TOAST_FADE_MS
        delay = max(1, duration // steps)
        start_opacity = self._toast_opacity
        self._toast_phase = "fading_fast" if fast else "fading"

        def step(index: int) -> None:
            self._toast_after = None
            if self._toast is not toast or not toast.winfo_exists():
                return
            if index >= steps:
                self._paint_toast(0.0)
                toast.destroy()
                self._toast = None
                self._toast_phase = None
                self._toast_opacity = 0.0
                if restart:
                    self._create_toast(self._toast_text)
                return
            self._paint_toast(max(0.0, start_opacity * (1 - index / steps)))
            self._toast_after = self.after(delay, lambda: step(index + 1))

        self._toast_after = self.after(delay, lambda: step(1))

    def _paint_toast(self, opacity: float) -> None:
        self._toast_opacity = opacity
        toast = self._toast
        if toast is None or not toast.winfo_exists():
            return
        toast.delete("all")
        width = self.px(320)
        x0, x1 = self.px(20), width - self.px(20)
        y0, y1 = self.px(10), self.px(74)

        # 浅色提示条下方的柔和影子；淡出时和文字一起向背景色过渡。
        for offset, expand, strength in (
            (8.0, 3.0, 0.10),
            (5.0, 2.0, 0.15),
            (2.0, 1.0, 0.20),
        ):
            _draw_pill(
                toast,
                x0 - self.px(expand),
                y0 + self.px(offset) - self.px(expand),
                x1 + self.px(expand),
                y1 + self.px(offset) + self.px(expand),
                _blend(BG, SHADOW_TARGET, strength * opacity),
            )
        _draw_pill(
            toast,
            x0,
            y0,
            x1,
            y1,
            _blend(BG, SHADOW_TARGET, 0.30 * opacity),
        )
        border = max(1, self.px(1))
        _draw_pill(
            toast,
            x0 + border,
            y0 + border,
            x1 - border,
            y1 - border,
            _blend(BG, TOAST_BG, opacity),
        )
        toast.create_text(
            width / 2,
            (y0 + y1) / 2,
            text=self._toast_text,
            font=(FONT, 14, "bold"),
            fill=_blend(BG, TEXT, opacity),
            anchor="center",
        )

    def _make_primary_button(
        self,
        parent: tk.Widget,
        text: str,
        command,
        *,
        font_size: int = 14,
        bg: str = ACCENT,
        hover: str = ACCENT_HOVER,
        padx: int = 28,
        pady: int = 12,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=(FONT, font_size, "bold"),
            bg=bg,
            fg="#ffffff",
            activebackground=hover,
            activeforeground="#ffffff",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            cursor="hand2",
            padx=self.px(padx),
            pady=self.px(pady),
        )

    def _color_for(self, name: str) -> tuple[str, str]:
        games = discover_games()
        index = games.index(name) if name in games else 0
        return GAME_PALETTES[index % len(GAME_PALETTES)]

    def _on_escape(self, _event=None) -> str:
        if self._rules_window is not None:
            self._close_rules()
            return "break"
        self._go_back()
        return "break"

    def show_directory(self) -> None:
        self._view = "directory"
        self._clear()
        self._set_page_title("游戏目录")

        view = tk.Frame(self.content, bg=BG)
        view.grid(row=0, column=0)

        games = discover_games()
        if not games:
            tk.Label(
                view,
                text="还没有找到游戏",
                bg=BG,
                fg=TEXT,
                font=(FONT, 20, "bold"),
            ).pack(pady=(self.px(54), self.px(8)))
            tk.Label(
                view,
                text="在「游戏」文件夹里新建一个子文件夹，它就会变成按钮喵～",
                bg=BG,
                fg=MUTED,
                font=(FONT, 12),
                wraplength=self.px(680),
                justify="center",
            ).pack()
            return

        buttons = tk.Frame(view, bg=BG)
        buttons.pack()

        for name in games:
            if name == "领土对决":
                action = self.show_territory_menu
            elif name == "魔改21点":
                action = self.show_witch_menu
            else:
                action = lambda n=name: self.show_game_placeholder(n)
            button = PillButton(
                buttons,
                text=name,
                command=action,
                px=self.px,
                font_family=FONT,
            )
            button.pack()

        future_button = PillButton(
            buttons,
            text="……",
            dots=True,
            command=lambda: self._show_toast("正在收集中"),
            px=self.px,
            font_family=FONT,
        )
        future_button.pack()

    def show_territory_menu(self) -> None:
        self._view = "territory_menu"
        self._clear()
        self._set_page_title("领土对决")

        view = tk.Frame(self.content, bg=BG)
        view.grid(row=0, column=0)

        buttons = tk.Frame(view, bg=BG)
        buttons.pack()

        for label in ("双人对决", "多人混战", "玩法说明"):
            if label == "玩法说明":
                action = self._show_rules
            elif label == "双人对决":
                action = lambda: self.show_territory_room("duel")
            else:
                action = lambda: self.show_territory_room("melee")
            button = PillButton(
                buttons,
                text=label,
                command=action,
                px=self.px,
                font_family=FONT,
            )
            button.pack()

    def show_territory_room(self, mode: str) -> None:
        """进入领土对决的房间界面；mode 为 duel 或 melee。"""
        self._view = "territory_room"
        self._clear()
        self._set_page_title("领土对决")
        self._game_session = TerritorySession(self, mode)

    def show_witch_menu(self) -> None:
        self._view = "witch_menu"
        self._clear()
        self._set_page_title("魔改21点")

        view = tk.Frame(self.content, bg=BG)
        view.grid(row=0, column=0)

        buttons = tk.Frame(view, bg=BG)
        buttons.pack()

        for label in ("四人混战", "对局回放", "玩法说明"):
            if label == "玩法说明":
                action = self._show_witch_rules
            elif label == "对局回放":
                action = self.show_witch_replays
            else:
                action = self.show_witch_room
            button = PillButton(
                buttons,
                text=label,
                command=action,
                px=self.px,
                font_family=FONT,
            )
            button.pack()

    def show_witch_room(self) -> None:
        """进入魔改21点的房间界面。"""
        self._view = "witch_room"
        self._clear()
        self._set_page_title("魔改21点")
        self._game_session = WitchSession(self)

    def show_witch_replays(self) -> None:
        """进入魔改21点的对局回放列表。"""
        self._view = "witch_replay"
        self._clear()
        self._set_page_title("对局回放")
        self._game_session = WitchReplaySession(self)

    def _show_witch_rules(self) -> None:
        self._show_rules(WITCH_RULES_TEXT, "魔改21点玩法说明")

    def _on_rules_close(self, _event=None) -> None:
        self._close_rules()

    def _close_rules(self) -> None:
        for attr in ("_rules_window", "_rules_shadow"):
            widget = getattr(self, attr, None)
            if widget is not None:
                try:
                    widget.destroy()
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        self._rules_text = None
        self._rules_close = None

    def _show_rules(self, rules_text: str | None = None, title: str = "玩法说明") -> None:
        """在当前游戏页面上方弹出居中的玩法说明悬浮窗。"""
        if self._rules_window is not None:
            self._rules_window.lift()
            return

        self._cancel_toast()
        panel_bg = PANEL_BG

        shadow = tk.Frame(self.content, bg=PANEL_SHADOW)
        shadow.place(
            relx=0.5,
            rely=0.5,
            anchor="center",
            relwidth=0.62,
            relheight=0.72,
            x=self.px(9),
            y=self.px(11),
        )

        panel = tk.Frame(
            self.content,
            bg=panel_bg,
            highlightbackground=BORDER,
            highlightthickness=self.px(1),
        )
        panel.place(
            relx=0.5,
            rely=0.5,
            anchor="center",
            relwidth=0.62,
            relheight=0.72,
        )
        panel.lift()

        header = tk.Frame(panel, bg=panel_bg)
        header.pack(
            fill="x",
            padx=self.px(30),
            pady=(self.px(22), self.px(10)),
        )

        tk.Label(
            header,
            text=title,
            bg=panel_bg,
            fg=TEXT,
            font=(FONT, 24, "bold"),
        ).pack(side="left")

        close_button = tk.Canvas(
            header,
            width=self.px(42),
            height=self.px(42),
            bg=panel_bg,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        circle = close_button.create_oval(
            self.px(3),
            self.px(3),
            self.px(39),
            self.px(39),
            outline=MUTED,
            fill=panel_bg,
            width=max(1, self.px(1.5)),
        )
        cross_width = max(1, self.px(2))
        close_button.create_line(
            self.px(14),
            self.px(14),
            self.px(28),
            self.px(28),
            fill=MUTED,
            width=cross_width,
            capstyle="round",
        )
        close_button.create_line(
            self.px(28),
            self.px(14),
            self.px(14),
            self.px(28),
            fill=MUTED,
            width=cross_width,
            capstyle="round",
        )
        close_button.bind("<Button-1>", self._on_rules_close)
        close_button.bind(
            "<Enter>",
            lambda _event: close_button.itemconfigure(circle, fill="#eee8dc"),
        )
        close_button.bind(
            "<Leave>",
            lambda _event: close_button.itemconfigure(circle, fill=panel_bg),
        )
        close_button.pack(side="right")

        body = tk.Frame(panel, bg=panel_bg)
        body.pack(
            fill="both",
            expand=True,
            padx=self.px(30),
            pady=(0, self.px(28)),
        )

        scrollbar = tk.Scrollbar(
            body,
            orient="vertical",
            width=self.px(12),
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            elementborderwidth=0,
            bg="#ddd5c7",
            troughcolor="#f7f3ea",
            activebackground="#c8beac",
        )
        scrollbar.pack(side="right", fill="y", padx=(self.px(10), 0))

        text = tk.Text(
            body,
            wrap="word",
            bg="#fffdf8",
            fg=TEXT,
            font=(FONT, 15),
            relief="flat",
            borderwidth=0,
            highlightthickness=self.px(1),
            highlightbackground=BORDER,
            highlightcolor=BORDER,
            padx=self.px(22),
            pady=self.px(18),
            spacing1=self.px(2),
            spacing3=self.px(8),
            yscrollcommand=scrollbar.set,
        )
        scrollbar.configure(command=text.yview)
        text.insert("1.0", rules_text if rules_text is not None else RULES_TEXT)
        text.configure(state="disabled")
        text.pack(side="left", fill="both", expand=True)
        text.focus_set()

        self._rules_window = panel
        self._rules_shadow = shadow
        self._rules_text = text
        self._rules_close = close_button

    def show_game_placeholder(self, name: str) -> None:
        self._view = "placeholder"
        self._clear()
        self._set_page_title(name)

        base, hover = self._color_for(name)
        view = tk.Frame(self.content, bg=BG)
        view.grid(row=0, column=0)

        tk.Label(
            view,
            text="玩法占位页",
            bg=BG,
            fg=base,
            font=(FONT, 12, "bold"),
        ).pack()

        tk.Label(
            view,
            text=name,
            bg=BG,
            fg=base,
            font=(FONT, 88, "bold"),
        ).pack(pady=(self.px(2), 0))

        tk.Label(
            view,
            text="这个游戏的玩法还在准备中",
            bg=BG,
            fg=TEXT,
            font=(FONT, 22, "bold"),
        ).pack(pady=(self.px(10), self.px(8)))

        tk.Label(
            view,
            text="等游戏内容做好后，这里就会变成真正的玩法子应用喵～",
            bg=BG,
            fg=MUTED,
            font=(FONT, 12),
            wraplength=self.px(680),
            justify="center",
        ).pack()

        back_button = self._make_primary_button(
            view,
            "返回目录",
            self.show_directory,
            font_size=14,
            bg=base,
            hover=hover,
            padx=34,
            pady=14,
        )
        back_button.pack(pady=(self.px(36), 0))

        tk.Label(
            view,
            text="按 Esc 也可以返回",
            bg=BG,
            fg=MUTED,
            font=(FONT, 10),
        ).pack(pady=(self.px(14), 0))


def main() -> None:
    app = GameDirectoryApp()
    app.mainloop()


if __name__ == "__main__":
    main()
