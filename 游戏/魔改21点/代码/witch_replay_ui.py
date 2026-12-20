"""《魔改21点》对局回放界面：回放列表、节点时间轴与全信息播放。

回放数据由 ``witch_replay.ReplayStore`` 保存；本模块只负责展示。
"""

from __future__ import annotations

import tkinter as tk

from territory_ui import CapsuleButton
from witch_engine import (
    ADD_PACK_NAMES,
    BOON_INFO,
    ENCHANT_NAMES,
    EXTRA_BOONS,
    OP_PACK_NAMES,
    SUIT_NAMES,
    SUIT_SYMBOLS,
    boon_discount_available,
    boon_price_info,
)
from witch_replay import MAX_REPLAYS, ReplayStore
from witch_ui import (
    ACCENT,
    BG,
    BORDER,
    ERROR,
    FONT,
    MUTED,
    PLAYER_COLORS,
    TEXT,
    _flat_button,
)
from witch_visuals import (
    BoonChips,
    BoonListPopup,
    CardHand,
    DeckPopup,
    FloatingTip,
    InfoBlock,
)


PHASE_NAMES = {
    "setup": "初始化",
    "shop": "商店阶段",
    "duel": "对决阶段",
    "round_over": "轮末结算",
    "game_over": "对局结束",
}
KEY_KINDS = {"setup", "shop_open", "duel_start", "settle", "game_over"}


class WitchReplaySession:
    """管理回放列表和单个回放的播放。"""

    BASE_MS = 1100
    SPEEDS = (0.5, 1.0, 2.0, 4.0, 8.0)

    def __init__(self, host, store: ReplayStore | None = None) -> None:
        self.host = host
        self.px = host.px
        self._store = store or ReplayStore()
        self._destroyed = False
        self._frame = tk.Frame(host.content, bg=BG)
        self._frame.place(x=0, y=0, relwidth=1, relheight=1)
        self._tip = FloatingTip(self.host, self._frame, self.px)
        self._deck_popup = DeckPopup(self.host, self._frame, self.px)
        self._boon_popup = BoonListPopup(self.host, self._frame, self.px)

        self._mode = "list"
        self._record: dict | None = None
        self._frames: list[dict] = []
        self._log: list[str] = []
        self._index = 0
        self._playing = False
        self._speed_index = 1
        self._after_id: str | None = None
        self._syncing = False

        self._status_label: tk.Label | None = None
        self._node_label: tk.Label | None = None
        self._event_label: tk.Label | None = None
        self._node_counter: tk.Label | None = None
        self._play_button: tk.Button | None = None
        self._speed_button: tk.Button | None = None
        self._event_listbox: tk.Listbox | None = None
        self._log_text: tk.Text | None = None
        self._scale: tk.Scale | None = None
        self._scale_var: tk.DoubleVar | None = None
        self._canvas: tk.Canvas | None = None
        self._players_inner: tk.Frame | None = None
        self._pack_holder: tk.Frame | None = None

        self._build_list()

    # ------------------------------------------------------------------
    # 基础
    # ------------------------------------------------------------------
    def _clear_frame(self) -> None:
        self._tip.hide()
        self._deck_popup.hide()
        self._boon_popup.hide()
        for child in list(self._frame.winfo_children()):
            try:
                child.destroy()
            except tk.TclError:
                pass
        self._pack_holder = None

    def _cancel_after_only(self) -> None:
        if self._after_id is not None:
            try:
                self._frame.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _stop_playback(self) -> None:
        self._cancel_after_only()
        self._playing = False
        self._update_play_button()

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        self._cancel_after_only()
        try:
            self.host.set_topbar_visible(True)
        except (AttributeError, tk.TclError):
            pass
        self._tip.destroy()
        self._deck_popup.destroy()
        self._boon_popup.destroy()
        try:
            self._frame.destroy()
        except tk.TclError:
            pass
        self._record = None
        self._frames = []
        self._log = []

    def request_back(self) -> None:
        if self._destroyed:
            return
        if self._mode == "play":
            self._build_list()
        else:
            self.host.show_witch_menu()

    # ------------------------------------------------------------------
    # 列表
    # ------------------------------------------------------------------
    @staticmethod
    def _entry_text(entry: dict) -> str:
        when = str(entry.get("saved_at", "")).replace("T", " ")[:19]
        winners = entry.get("winners") or []
        winner_text = "、".join(str(name) for name in winners) if winners else "未记录"
        players = entry.get("players") or []
        player_text = " / ".join(str(p.get("name", "?")) for p in players)
        return (
            f"{when}   ·   共 {entry.get('rounds', 0)} 轮   ·   冠军：{winner_text}\n"
            f"{player_text}   ·   {entry.get('frame_count', 0)} 个回放节点"
        )

    def _build_list(self, error: str = "") -> None:
        self._stop_playback()
        self._mode = "list"
        self._record = None
        self._frames = []
        self._log = []
        self._clear_frame()
        try:
            self.host.set_topbar_visible(True)
        except (AttributeError, tk.TclError):
            pass

        try:
            records = self._store.list_records()
        except Exception as exc:  # 列表读取失败不应导致应用崩溃
            records = []
            error = f"读取回放列表失败：{exc}"

        root = tk.Frame(self._frame, bg=BG)
        root.pack(fill="both", expand=True, padx=self.px(34), pady=(self.px(16), self.px(18)))

        header = tk.Frame(root, bg=BG)
        header.pack(fill="x")
        tk.Label(
            header, text="对局回放", bg=BG, fg=TEXT, font=(FONT, 32, "bold")
        ).pack(side="left")
        tk.Label(
            header,
            text=f"自动保存最近 {MAX_REPLAYS} 场已完成对局 · 当前 {len(records)} 场",
            bg=BG,
            fg=MUTED,
            font=(FONT, 12),
        ).pack(side="right")

        tk.Label(
            root,
            text="点击任意一场查看完整过程；可拖动时间轴、切换节点或调整回放速度。",
            bg=BG,
            fg=MUTED,
            font=(FONT, 12),
        ).pack(anchor="w", pady=(self.px(6), self.px(12)))
        if error:
            tk.Label(
                root, text=error, bg=BG, fg=ERROR, font=(FONT, 11),
                wraplength=self.px(1200), justify="left",
            ).pack(anchor="w", pady=(0, self.px(8)))

        nav = tk.Frame(root, bg=BG)
        nav.pack(side="bottom", fill="x", pady=(self.px(12), 0))
        CapsuleButton(
            nav, text="刷新列表", command=self._build_list, px=self.px,
            width=200, height=58, font_size=18, primary=False,
        ).pack(side="left", padx=(0, self.px(10)))
        CapsuleButton(
            nav, text="返回魔改21点", command=self.host.show_witch_menu, px=self.px,
            width=240, height=58, font_size=18, primary=True,
        ).pack(side="left")

        if not records:
            tk.Label(
                root,
                text="还没有可回放的对局。\n完成一局后会自动出现在这里。",
                bg=BG,
                fg=MUTED,
                font=(FONT, 20),
                justify="center",
            ).pack(expand=True)
            return

        list_wrap = tk.Frame(root, bg=BG)
        list_wrap.pack(fill="both", expand=True)
        canvas = tk.Canvas(list_wrap, bg=BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(list_wrap, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def _on_inner_configure(_event=None) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas_configure(event) -> None:
            canvas.itemconfigure(window_id, width=event.width)

        def _on_wheel(event) -> None:
            canvas.yview_scroll(-1 if getattr(event, "delta", 0) > 0 else 1, "units")

        inner.bind("<Configure>", _on_inner_configure)
        canvas.bind("<Configure>", _on_canvas_configure)
        canvas.bind("<MouseWheel>", _on_wheel)

        for entry in records:
            replay_id = str(entry.get("id", ""))
            row = tk.Button(
                inner,
                text=self._entry_text(entry),
                command=lambda rid=replay_id: self._open_replay(rid),
                bg="#fffdf8",
                fg=TEXT,
                activebackground="#f2ecdf",
                activeforeground=TEXT,
                font=(FONT, 12),
                relief="flat",
                borderwidth=0,
                highlightthickness=self.px(1),
                highlightbackground=BORDER,
                cursor="hand2",
                anchor="w",
                justify="left",
                padx=self.px(18),
                pady=self.px(12),
                wraplength=self.px(1200),
            )
            row.pack(fill="x", padx=self.px(6), pady=self.px(5))

    def _open_replay(self, replay_id: str) -> None:
        try:
            record = self._store.load(replay_id)
        except Exception as exc:
            self._build_list(error=f"读取回放失败：{exc}")
            return
        if not record or not isinstance(record.get("frames"), list) or not record["frames"]:
            self._build_list(error="该回放文件无法读取或内容为空。")
            return
        self._stop_playback()
        self._record = record
        self._frames = record["frames"]
        self._log = record.get("log") if isinstance(record.get("log"), list) else []
        self._index = 0
        self._speed_index = 1
        self._build_playback()

    # ------------------------------------------------------------------
    # 播放界面
    # ------------------------------------------------------------------
    def _build_playback(self) -> None:
        self._stop_playback()
        self._mode = "play"
        self._clear_frame()
        try:
            self.host.set_topbar_visible(True)
        except (AttributeError, tk.TclError):
            pass
        if not self._frames:
            self._build_list()
            return

        root = tk.Frame(self._frame, bg=BG)
        root.pack(fill="both", expand=True, padx=self.px(22), pady=(self.px(8), self.px(10)))

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x")
        self._status_label = tk.Label(
            top, text="", bg=BG, fg=TEXT, font=(FONT, 18, "bold")
        )
        self._status_label.pack(side="left")
        self._node_label = tk.Label(
            top, text="", bg=BG, fg=MUTED, font=(FONT, 13, "bold")
        )
        self._node_label.pack(side="right")
        self._event_label = tk.Label(
            root,
            text="",
            bg=BG,
            fg=ACCENT,
            font=(FONT, 13, "bold"),
            anchor="w",
            justify="left",
            wraplength=self.px(1400),
        )
        self._event_label.pack(fill="x", pady=(self.px(4), self.px(6)))
        self._pack_holder = tk.Frame(root, bg=BG)
        self._pack_holder.pack(fill="x")

        controls = tk.Frame(root, bg=BG)
        controls.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        main = tk.Frame(root, bg=BG)
        main.pack(side="top", fill="both", expand=True)

        right = tk.Frame(main, bg=BG)
        right.pack(side="right", fill="y", padx=(self.px(12), 0))
        tk.Label(
            right, text="节点列表（点击跳转）", bg=BG, fg=TEXT, font=(FONT, 12, "bold")
        ).pack(anchor="w")
        list_frame = tk.Frame(right, bg=BG)
        list_frame.pack(fill="both", expand=True, pady=(self.px(4), self.px(8)))
        self._event_listbox = tk.Listbox(
            list_frame,
            font=(FONT, 9),
            width=44,
            height=28,
            bg="#fffdf8",
            fg=TEXT,
            selectbackground="#dbe9e0",
            selectforeground=TEXT,
            relief="flat",
            borderwidth=0,
            highlightthickness=self.px(1),
            highlightbackground=BORDER,
            activestyle="none",
            exportselection=False,
        )
        event_scroll = tk.Scrollbar(
            list_frame, orient="vertical", command=self._event_listbox.yview
        )
        self._event_listbox.configure(yscrollcommand=event_scroll.set)
        event_scroll.pack(side="right", fill="y")
        self._event_listbox.pack(side="left", fill="both", expand=True)
        for i, frame in enumerate(self._frames):
            self._event_listbox.insert(
                "end", f"{i + 1:03d}. {frame.get('label', '')}"
            )
        self._event_listbox.bind("<<ListboxSelect>>", self._on_event_select)

        tk.Label(
            right, text="本节点日志", bg=BG, fg=TEXT, font=(FONT, 12, "bold")
        ).pack(anchor="w")
        self._log_text = tk.Text(
            right,
            height=7,
            width=44,
            wrap="word",
            font=(FONT, 9),
            bg="#fffdf8",
            fg=TEXT,
            relief="flat",
            borderwidth=0,
            highlightthickness=self.px(1),
            highlightbackground=BORDER,
            padx=self.px(8),
            pady=self.px(6),
        )
        self._log_text.pack(fill="x", pady=(self.px(4), 0))
        self._log_text.configure(state="disabled")

        left = tk.Frame(main, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        self._canvas = tk.Canvas(left, bg=BG, highlightthickness=0)
        player_scroll = tk.Scrollbar(
            left, orient="vertical", command=self._canvas.yview
        )
        self._canvas.configure(yscrollcommand=player_scroll.set)
        player_scroll.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)
        self._players_inner = tk.Frame(self._canvas, bg=BG)
        self._players_window = self._canvas.create_window(
            (0, 0), window=self._players_inner, anchor="nw"
        )
        self._players_inner.bind(
            "<Configure>",
            lambda _event: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas.bind(
            "<Configure>",
            lambda event: self._canvas.itemconfigure(self._players_window, width=event.width),
        )
        self._canvas.bind(
            "<MouseWheel>",
            lambda event: self._canvas.yview_scroll(
                -1 if getattr(event, "delta", 0) > 0 else 1, "units"
            ),
        )
        self._players_inner.grid_columnconfigure(0, weight=1, uniform="player")
        self._players_inner.grid_columnconfigure(1, weight=1, uniform="player")

        button_row = tk.Frame(controls, bg=BG)
        button_row.pack(fill="x")
        buttons = (
            ("返回列表", self._build_list),
            ("起点", lambda: self._jump_endpoint(0)),
            ("上一节点", lambda: self._step(-1)),
            ("播放", self._toggle_play),
            ("下一节点", lambda: self._step(1)),
            ("终点", lambda: self._jump_endpoint(1)),
            ("关键←", lambda: self._jump_key(-1)),
            ("关键→", lambda: self._jump_key(1)),
        )
        for label, command in buttons:
            button = _flat_button(
                button_row, label, command, self.px, primary=False, font_size=11
            )
            button.pack(side="left", padx=self.px(4))
            if label == "播放":
                self._play_button = button
                self._play_button.configure(text="播放")
        self._speed_button = _flat_button(
            button_row, "速度 1×", self._cycle_speed, self.px, primary=False, font_size=11
        )
        self._speed_button.pack(side="left", padx=self.px(4))

        scale_row = tk.Frame(controls, bg=BG)
        scale_row.pack(fill="x", pady=(self.px(6), 0))
        self._scale_var = tk.DoubleVar(value=0)
        self._scale = tk.Scale(
            scale_row,
            from_=0,
            to=max(0, len(self._frames) - 1),
            orient="horizontal",
            resolution=1,
            showvalue=False,
            variable=self._scale_var,
            command=self._on_scale,
            bg=BG,
            activebackground=ACCENT,
            highlightthickness=0,
            troughcolor="#d8d0bf",
            sliderrelief="flat",
        )
        self._scale.pack(side="left", fill="x", expand=True)
        self._node_counter = tk.Label(
            scale_row, text="", bg=BG, fg=MUTED, font=(FONT, 11, "bold")
        )
        self._node_counter.pack(side="right", padx=(self.px(10), 0))
        self._render_frame()

    # ------------------------------------------------------------------
    # 播放控制
    # ------------------------------------------------------------------
    def _update_play_button(self) -> None:
        if self._play_button is not None:
            try:
                self._play_button.configure(text="暂停" if self._playing else "播放")
            except tk.TclError:
                pass

    def _schedule_next(self) -> None:
        self._cancel_after_only()
        if not self._playing or self._destroyed:
            return
        speed = self.SPEEDS[self._speed_index]
        ms = max(80, int(self.BASE_MS / speed))
        self._after_id = self._frame.after(ms, self._play_tick)

    def _play_tick(self) -> None:
        self._after_id = None
        if self._destroyed or not self._playing:
            return
        if self._index >= len(self._frames) - 1:
            self._playing = False
            self._update_play_button()
            return
        self._index += 1
        self._render_frame()
        if self._playing:
            self._schedule_next()

    def _toggle_play(self) -> None:
        if not self._frames:
            return
        if self._playing:
            self._stop_playback()
            return
        if self._index >= len(self._frames) - 1:
            self._index = 0
            self._render_frame()
        self._playing = True
        self._update_play_button()
        self._schedule_next()

    def _set_index(self, index: int, *, user: bool = False) -> None:
        if not self._frames:
            return
        index = max(0, min(len(self._frames) - 1, index))
        if user and self._playing:
            self._playing = False
            self._cancel_after_only()
            self._update_play_button()
        self._index = index
        self._render_frame()

    def _step(self, delta: int) -> None:
        self._set_index(self._index + delta, user=True)

    def _jump_endpoint(self, which: int) -> None:
        self._set_index(0 if which <= 0 else len(self._frames) - 1, user=True)

    def _jump_key(self, direction: int) -> None:
        if not self._frames:
            return
        indexes = (
            range(self._index + 1, len(self._frames))
            if direction > 0
            else range(self._index - 1, -1, -1)
        )
        for index in indexes:
            if self._frames[index].get("kind") in KEY_KINDS:
                self._set_index(index, user=True)
                return
        self._set_index(len(self._frames) - 1 if direction > 0 else 0, user=True)

    def _cycle_speed(self) -> None:
        self._speed_index = (self._speed_index + 1) % len(self.SPEEDS)
        if self._speed_button is not None:
            try:
                self._speed_button.configure(text=f"速度 {self.SPEEDS[self._speed_index]:g}×")
            except tk.TclError:
                pass
        if self._playing:
            self._schedule_next()

    def _on_scale(self, value: str) -> None:
        if self._syncing or not self._frames:
            return
        try:
            index = int(round(float(value)))
        except (TypeError, ValueError):
            return
        self._set_index(index, user=True)

    def _on_event_select(self, _event=None) -> None:
        if self._syncing or self._event_listbox is None:
            return
        selection = self._event_listbox.curselection()
        if selection:
            self._set_index(int(selection[0]), user=True)

    # ------------------------------------------------------------------
    # 渲染
    # ------------------------------------------------------------------
    @staticmethod
    def _map_get(mapping, key, default=None):
        if not isinstance(mapping, dict):
            return default
        if str(key) in mapping:
            return mapping[str(key)]
        if key in mapping:
            return mapping[key]
        return default

    def _card_text(self, card: dict, ace_values: dict | None = None) -> str:
        suit = SUIT_SYMBOLS.get(card.get("suit", ""), "?")
        rank = str(card.get("rank", "?"))
        text = f"{suit}{rank}"
        if rank == "A" and ace_values:
            value = ace_values.get(str(card.get("uid")))
            if value is not None:
                text += f"({value})"
        elif rank.isdigit() and card.get("value_mod"):
            text += f"({int(rank) + int(card.get('value_mod') or 0)})"
        enchant = card.get("enchant")
        if enchant:
            text += f"[{ENCHANT_NAMES.get(enchant, enchant)}]"
        if card.get("temporary"):
            text += "·临时"
        return text

    def _cards_text(self, cards: list[dict], ace_values: dict | None = None) -> str:
        if not cards:
            return "（空）"
        return " ".join(self._card_text(card, ace_values) for card in cards)

    @staticmethod
    def _boon_name(bid: object) -> str:
        return str(BOON_INFO.get(str(bid), {}).get("name", bid))

    def _on_boon_chip_click(self, bid: str, event) -> None:
        self._boon_popup.hide()
        self._deck_popup.hide()
        info = BOON_INFO.get(bid)
        if info is None:
            self._tip.show(event, str(bid), "（无说明）")
            return
        self._tip.show(event, str(info.get("name", bid)), str(info.get("effect", "")))

    def _deck_footer(self, draw_pile: list[dict]) -> str:
        if not draw_pile:
            return "未抽堆：无"
        parts = ["未抽堆（按抽牌顺序）：" + self._cards_text(draw_pile)]
        top = draw_pile[0]
        enchant = top.get("enchant") if isinstance(top, dict) else None
        if enchant:
            parts.append("顶牌附术：" + str(ENCHANT_NAMES.get(enchant, enchant)))
        else:
            parts.append("顶牌附术：无")
        return "   ·   ".join(parts)

    def _on_deck_click(
        self,
        event,
        deck: list[dict],
        draw_pile: list[dict],
        ace_values: dict,
    ) -> str:
        self._tip.hide()
        self._boon_popup.hide()
        self._deck_popup.show(
            event,
            deck,
            ace_values=ace_values,
            footer=self._deck_footer(draw_pile),
        )
        return "break"

    def _on_boon_list_click(self, event, boons, *, title: str = "已购祝福") -> str:
        self._tip.hide()
        self._deck_popup.hide()
        self._boon_popup.show(event, boons, title=title)
        return "break"

    def _offer_price(self, player_state: dict, offer: dict) -> int:
        if offer.get("kind") == "boon":
            return boon_price_info(
                str(offer.get("key", "")),
                bool(player_state.get("discount_available")),
                int(player_state.get("extra_count", 0)),
            )[0]
        return 1 if offer.get("kind") == "add_pack" else 2

    def _offer_title_detail(self, offer: dict) -> tuple[str, str, str]:
        kind = offer.get("kind")
        key = offer.get("key", "")
        if kind == "boon":
            info = BOON_INFO.get(key, {})
            title = str(info.get("name", key))
            tag = "额外祝福" if key in EXTRA_BOONS else "基础祝福"
            return title, info.get("effect", ""), tag
        if kind == "add_pack":
            return ADD_PACK_NAMES.get(key, str(key)), "1金：展示3张，选1张加入牌库（可放弃）", "卡包"
        return (
            OP_PACK_NAMES.get(key, str(key)),
            "2金：查看7张牌（可重复），选牌与操作（可放弃）",
            "操作包",
        )

    def _shop_lines(self, player_state: dict) -> list[str]:
        lines: list[str] = []
        if player_state.get("shop_done"):
            status = "已结束"
        elif player_state.get("shop_active"):
            status = "进行中"
        else:
            status = "未开始"
        discount_available = bool(player_state.get("discount_available"))
        extra_count = player_state.get("extra_count")
        if extra_count is None:
            extra_count = sum(
                1 for bid in player_state.get("boons") or [] if bid in EXTRA_BOONS
            )
        base_count = player_state.get("base_count")
        if base_count is None:
            base_count = sum(
                1 for bid in player_state.get("boons") or [] if bid not in EXTRA_BOONS
            )
        if not discount_available:
            discount = "已用"
        elif boon_discount_available(discount_available, int(base_count), int(extra_count)):
            discount = "可用"
        else:
            discount = "不可用"
        lines.append(
            f"【商店】{status}   ·   刷新 {player_state.get('refresh_count', 0)} 次"
            f"   ·   已购 {player_state.get('purchase_count', 0)}/15   ·   祝福折扣：{discount}"
        )
        slots = player_state.get("shop_slots") or []
        if not slots:
            lines.append("  无商品")
        for i, offer in enumerate(slots):
            if offer is None:
                lines.append(f"  {i + 1}. 已售出 / 空位")
                continue
            title, detail, tag = self._offer_title_detail(offer)
            price = self._offer_price(player_state, offer)
            locked = "【锁定】" if offer.get("locked") else ""
            discount_text = ""
            if offer.get("kind") == "boon":
                _, discounted = boon_price_info(
                    str(offer.get("key", "")), discount_available, int(extra_count)
                )
                discount_text = "（折扣）" if discounted else ""
            lines.append(f"  {i + 1}. {title}{locked} · {price}金{discount_text} · {tag}")
        return lines

    def _player_state_text(self, p: dict, state: dict) -> str:
        index = p.get("index", 0)
        if not p.get("alive"):
            return "已淘汰"
        if state.get("game_over"):
            rank = self._map_get(state.get("final_ranks") or {}, index)
            winners = state.get("winners") or []
            if rank == 1 and index in winners:
                return "获得第一"
            return f"第 {rank} 名" if rank is not None else "已结束"
        if p.get("busted"):
            return "爆牌"
        if p.get("stood"):
            return "已停牌"
        phase = state.get("phase")
        if phase == "shop":
            if p.get("shop_done"):
                return "商店已结束"
            return "商店进行中"
        if phase == "duel":
            return "待行动"
        if phase == "round_over":
            return "轮末结算"
        return PHASE_NAMES.get(phase, "")

    def _build_player_panel(self, p: dict, state: dict, frame: dict) -> tk.Frame:
        index = int(p.get("index", 0))
        panel = tk.Frame(
            self._players_inner,
            bg="#fffdf8",
            highlightbackground=ACCENT if p.get("is_human") else BORDER,
            highlightthickness=self.px(2 if p.get("is_human") else 1),
        )
        inner = tk.Frame(panel, bg="#fffdf8")
        inner.pack(fill="both", expand=True, padx=self.px(12), pady=self.px(10))
        header = tk.Frame(inner, bg="#fffdf8")
        header.pack(fill="x")
        color = PLAYER_COLORS[index % len(PLAYER_COLORS)]
        tk.Label(
            header, text=str(p.get("name", "?")), bg="#fffdf8", fg=color,
            font=(FONT, 16, "bold"),
        ).pack(side="left")
        state_text = self._player_state_text(p, state)
        tk.Label(
            header,
            text=state_text,
            bg="#fffdf8",
            fg=ERROR if state_text in ("已淘汰", "爆牌") else (ACCENT if state_text in ("获得第一", "商店进行中") else MUTED),
            font=(FONT, 10, "bold"),
        ).pack(side="right")

        info_lines = [
            f"身份：{'人类玩家' if p.get('is_human') else 'AI'}   ·   萝卜 {p.get('carrots', 0)}/10"
            f"   ·   金块 {p.get('gold', 0)}"
        ]
        info_lines.append(
            f"上限 {p.get('limit', 0)}   ·   当前点数 {p.get('total_points', 0)}"
            f"   ·   额外点数 {p.get('extra_points', 0)}   ·   最终点数 {p.get('final_score', 0)}"
        )
        if not p.get("alive") and p.get("eliminated_round") is not None:
            info_lines.append(f"淘汰轮次：第 {p.get('eliminated_round')} 轮")

        boons = p.get("boons") or []
        suit_choices = p.get("suit_choices") or {}
        if suit_choices:
            chosen = "  ".join(
                f"{self._boon_name(bid)}={SUIT_NAMES.get(suit, suit)}"
                for bid, suit in suit_choices.items()
            )
            info_lines.append("指定花色：" + chosen)
        used_bust = p.get("used_bust") or []
        if used_bust:
            info_lines.append(
                "本轮已用爆牌：" + "  ".join(self._boon_name(bid) for bid in used_bust)
            )

        summary = state.get("round_summary") or {}
        if frame.get("kind") in ("settle", "game_over") and isinstance(summary, dict) and summary:
            rank = self._map_get(summary.get("ranks") or {}, index)
            if rank is not None:
                rank_text = "爆牌" if str(rank) == "bust" else f"第 {rank} 名"
                score = self._map_get(summary.get("scores") or {}, index, 0)
                gold = self._map_get(summary.get("gold") or {}, index, 0)
                before = self._map_get(summary.get("carrot_before") or {}, index, p.get("carrots", 0))
                after = self._map_get(summary.get("carrot_after") or {}, index, p.get("carrots", 0))
                loss = self._map_get(summary.get("carrot_loss") or {}, index, 0)
                eliminated = index in {
                    int(x) for x in (summary.get("eliminated") or [])
                    if isinstance(x, (int, str)) and str(x).isdigit()
                }
                suffix = " → 淘汰" if eliminated else ""
                info_lines.append(
                    f"本轮结算：{rank_text} · 得分 {score} · 金块 +{gold} · "
                    f"萝卜 {before}→{after}（-{loss}）{suffix}"
                )
        if state.get("game_over"):
            final_rank = self._map_get(state.get("final_ranks") or {}, index)
            if final_rank is not None:
                info_lines.append(f"最终名次：第 {final_rank} 名")

        tail_lines: list[str] = []
        if state.get("phase") == "shop":
            tail_lines.extend(self._shop_lines(p))
        else:
            locked = []
            for i, offer in enumerate(p.get("shop_slots") or []):
                if offer and offer.get("locked"):
                    title, _, _ = self._offer_title_detail(offer)
                    locked.append(f"{i + 1}.{title}")
            if locked:
                tail_lines.append("下一轮保留锁定商品：" + "，".join(locked))

        hand = p.get("hand") or []
        draw_pile = p.get("draw_pile") or []
        deck = p.get("deck") or []
        display_cards = draw_pile if state.get("phase") == "duel" else deck
        ace_values = p.get("ace_values") or {}

        InfoBlock(
            inner,
            "\n".join(info_lines),
            px=self.px,
            bg="#fffdf8",
            fg=TEXT,
            font_size=9,
            font_family=FONT,
            wraplength=self.px(600),
        ).pack(fill="x", pady=(self.px(4), 0))

        tk.Label(
            inner,
            text=f"手牌（{len(hand)}）",
            bg="#fffdf8", fg=TEXT, font=(FONT, 10, "bold"), anchor="w",
        ).pack(fill="x", anchor="w", pady=(self.px(5), 0))
        CardHand(
            inner, hand, px=self.px, ace_values=ace_values,
            card_height=self.px(60), max_per_row=8, bg="#fffdf8",
            empty_text="（尚未抽牌）",
        ).pack(fill="x", anchor="w", pady=(self.px(1), self.px(2)))

        boon_row = tk.Frame(inner, bg="#fffdf8")
        boon_row.pack(fill="x", anchor="w", pady=(self.px(2), 0))
        boon_link = tk.Label(
            boon_row,
            text=f"已购祝福（{len(boons)}）",
            bg="#fffdf8",
            fg=ACCENT,
            font=(FONT, 9, "bold"),
            cursor="hand2",
        )
        boon_link.pack(side="left", anchor="n")
        boon_link.bind(
            "<Button-1>",
            lambda event, ids=boons, name=str(p.get("name", "?")): self._on_boon_list_click(
                event, ids, title=f"{name} · 已购祝福"
            ),
        )
        BoonChips(
            boon_row, boons, px=self.px, bg="#fffdf8",
            chip_height=self.px(23), empty_text="（无）",
            on_click=self._on_boon_chip_click,
        ).pack(side="left", fill="x", expand=True)

        deck_row = tk.Frame(inner, bg="#fffdf8")
        deck_row.pack(fill="x", anchor="w", pady=(self.px(3), 0))
        deck_label = tk.Label(
            deck_row,
            text=f"牌库（{len(display_cards)}）",
            bg="#fffdf8",
            fg=TEXT,
            font=(FONT, 10, "bold"),
            cursor="hand2",
            anchor="w",
        )
        deck_label.pack(side="left")
        deck_label.bind(
            "<Button-1>",
            lambda event, d=display_cards, dp=draw_pile, av=ace_values: self._on_deck_click(
                event, d, dp, av
            ),
        )

        if tail_lines:
            InfoBlock(
                inner,
                "\n".join(tail_lines),
                px=self.px,
                bg="#fffdf8",
                fg=TEXT,
                font_size=9,
                font_family=FONT,
                wraplength=self.px(600),
            ).pack(fill="x", pady=(self.px(5), 0))
        return panel

    def _render_players(self, state: dict, frame: dict) -> None:
        if self._players_inner is None:
            return
        for child in list(self._players_inner.winfo_children()):
            try:
                child.destroy()
            except tk.TclError:
                pass
        for p in state.get("players") or []:
            index = int(p.get("index", 0))
            panel = self._build_player_panel(p, state, frame)
            panel.grid(
                row=index // 2,
                column=index % 2,
                sticky="nsew",
                padx=self.px(6),
                pady=self.px(6),
            )
        self._players_inner.update_idletasks()
        if self._canvas is not None:
            self._canvas.configure(scrollregion=self._canvas.bbox("all"))
            self._canvas.yview_moveto(0.0)

    def _render_pack(self, frame: dict) -> None:
        """显示本节点购买卡牌包时的展示牌、选项与选择结果。"""
        holder = self._pack_holder
        if holder is None:
            return
        for child in list(holder.winfo_children()):
            try:
                child.destroy()
            except tk.TclError:
                pass
        extra = frame.get("extra")
        pack = extra.get("pack") if isinstance(extra, dict) else None
        if not isinstance(pack, dict):
            return

        kind = str(pack.get("kind", ""))
        cards = pack.get("cards") or []
        card_options = pack.get("card_options") or []
        operation_options = pack.get("operation_options") or []
        player_name = str(pack.get("player_name", ""))
        pack_name = str(pack.get("pack_name", "卡包"))
        result_text = str(pack.get("result_text", ""))

        panel = tk.Frame(
            holder,
            bg="#fffdf8",
            highlightbackground=ACCENT,
            highlightthickness=self.px(1),
        )
        panel.pack(fill="x", pady=(0, self.px(5)))
        inner = tk.Frame(panel, bg="#fffdf8")
        inner.pack(fill="x", padx=self.px(14), pady=self.px(8))

        header = tk.Frame(inner, bg="#fffdf8")
        header.pack(fill="x")
        tk.Label(
            header,
            text=f"{player_name} · {pack_name}",
            bg="#fffdf8",
            fg=TEXT,
            font=(FONT, 12, "bold"),
        ).pack(side="left")
        tk.Label(
            header,
            text=result_text,
            bg="#fffdf8",
            fg=ACCENT,
            font=(FONT, 10, "bold"),
        ).pack(side="right")

        option_title = (
            f"展示的卡牌（{len(cards)} 张，选 1 张加入牌库，可放弃）："
            if kind == "add_pack"
            else f"展示的卡牌（{len(cards)} 张，从当前牌库随机查看）："
        )
        tk.Label(
            inner,
            text=option_title,
            bg="#fffdf8",
            fg=MUTED,
            font=(FONT, 9, "bold"),
        ).pack(anchor="w", pady=(self.px(4), self.px(1)))
        CardHand(
            inner,
            cards,
            px=self.px,
            card_height=self.px(66),
            max_per_row=7,
            bg="#fffdf8",
            empty_text="（当前牌库为空）",
        ).pack(fill="x", anchor="w")
        if card_options:
            InfoBlock(
                inner,
                "牌面选项：" + "   ".join(str(item) for item in card_options),
                px=self.px,
                bg="#fffdf8",
                fg=MUTED,
                font_size=9,
                font_family=FONT,
                wraplength=self.px(1100),
            ).pack(fill="x", anchor="w", pady=(self.px(2), 0))
        if operation_options:
            InfoBlock(
                inner,
                "操作选项：" + "、".join(str(item) for item in operation_options),
                px=self.px,
                bg="#fffdf8",
                fg=TEXT,
                font_size=9,
                font_family=FONT,
                wraplength=self.px(1100),
            ).pack(fill="x", anchor="w", pady=(self.px(2), 0))
        if pack.get("selected_card_index") is not None or pack.get("selected_operation_label"):
            parts = []
            if pack.get("selected_card_index") is not None:
                parts.append(
                    f"第 {int(pack.get('selected_card_index')) + 1} 张 {pack.get('selected_card_label') or ''}"
                )
            if pack.get("selected_operation_label"):
                parts.append(f"操作：{pack.get('selected_operation_label')}")
            InfoBlock(
                inner,
                "最终选择：" + " · ".join(parts),
                px=self.px,
                bg="#fffdf8",
                fg=TEXT,
                font_size=9,
                font_family=FONT,
                wraplength=self.px(1100),
            ).pack(fill="x", anchor="w", pady=(self.px(2), 0))

    def _render_frame(self) -> None:
        if not self._frames:
            return
        self._tip.hide()
        self._deck_popup.hide()
        self._boon_popup.hide()
        index = max(0, min(self._index, len(self._frames) - 1))
        self._index = index
        frame = self._frames[index]
        state = frame.get("state") or {}
        phase = state.get("phase", "setup")
        phase_name = PHASE_NAMES.get(phase, str(phase))
        round_no = state.get("round_no", 0)
        if phase == "setup" and not round_no:
            heading = "对局初始化"
        else:
            heading = f"第 {round_no} 轮 · {phase_name}"
        marker_name = state.get("marker_name") or ""
        if marker_name:
            heading += f" · 起始标识：{marker_name}"

        if self._status_label is not None:
            self._status_label.configure(text=heading)
        if self._node_label is not None:
            self._node_label.configure(text=f"节点 {index + 1} / {len(self._frames)}")
        if self._event_label is not None:
            self._event_label.configure(text=str(frame.get("label", "")))
        if self._node_counter is not None:
            self._node_counter.configure(text=f"{index + 1} / {len(self._frames)}")

        self._render_pack(frame)
        self._render_players(state, frame)

        if self._event_listbox is not None:
            self._syncing = True
            try:
                self._event_listbox.selection_clear(0, "end")
                self._event_listbox.selection_set(index)
                self._event_listbox.activate(index)
                self._event_listbox.see(index)
            except tk.TclError:
                pass
            finally:
                self._syncing = False

        if self._scale is not None:
            self._syncing = True
            try:
                self._scale.set(index)
            except tk.TclError:
                pass
            finally:
                self._syncing = False

        if self._log_text is not None:
            prev_len = int(self._frames[index - 1].get("log_len", 0) or 0) if index > 0 else 0
            cur_len = int(frame.get("log_len", 0) or 0)
            logs = self._log[prev_len:cur_len] if cur_len > prev_len else []
            text = "\n".join(str(line) for line in logs) if logs else "（本节点没有新增日志）"
            try:
                self._log_text.configure(state="normal")
                self._log_text.delete("1.0", "end")
                self._log_text.insert("1.0", text)
                self._log_text.configure(state="disabled")
            except tk.TclError:
                pass

        self._update_play_button()
