"""《魔改21点》房间、商店、对局与规则说明界面。

界面由目录应用（main.py）启动。规则引擎位于 witch_engine.py。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

from territory_ui import CapsuleButton, _circle_close_button
from witch_replay import ReplayStore
from witch_visuals import (
    BoonChips,
    BoonListPopup,
    CardHand,
    DeckPopup,
    FloatingTip,
    InfoBlock,
    OfferIcon,
)
from witch_engine import (
    AI_MODEL_NAMES,
    ENCHANT_NAMES,
    OPERATION_NAMES,
    OP_PACK_NAMES,
    ADD_PACK_NAMES,
    BOON_INFO,
    SUITS,
    SUIT_NAMES,
    Card,
    DecisionProvider,
    Player,
    WitchGame,
    boon_discount_available,
    boon_price_info,
    card_label,
)


BG = "#f3eee3"
TEXT = "#25302c"
MUTED = "#6f6a60"
ACCENT = "#2f5d50"
ACCENT_HOVER = "#3e7564"
BORDER = "#ded7c8"
FONT = "Microsoft YaHei UI"
PANEL_BG = "#fbf8f1"
PANEL_SHADOW = "#d8d0bf"
ERROR = "#a3543f"

PLAYER_COLORS = ("#2f5d50", "#8a5a44", "#3f5674", "#6f5a88")

WITCH_RULES_TEXT = """【游戏目标】
4 人混战。每人初始 10 点萝卜点（上限 10），萝卜点归 0 即淘汰；最后剩下的玩家获胜。若同一轮剩余的玩家全部归 0，则并列第一。

【每轮流程】
· 开局每人从标准扑克牌中获得 10 张作为牌库，初始 3 个金块。第 1 轮没有商店，起始玩家随机决定；从第 2 轮起，起始玩家依次传给下一位存活玩家，每轮先进入商店，再进行对决。
· 每轮对决开始时，所有存活玩家先按起始顺序自动抽 1 张牌，然后进入第 1 回合，所有人同时选择“抽牌”或“停牌”，按起始顺序结算。
· 每次选择限时 10 秒，超时自动抽牌，不能抽牌则自动停牌。每轮最多 30 回合。
· 手牌达到 15 张时自动停牌；手牌为 0 时仍可继续抽牌。停牌后本轮不能再抽牌，但仍会受到其他玩家效果影响。
· 全员停牌/爆牌或打满 30 回合后，本轮结束。按最终点数排名并结算金块和萝卜点，随后进入下一轮。
· 每轮抽出的牌只在本轮离开牌库，下一轮会回到牌库；被卡包、操作包或祝福永久删除、修改的牌会保留变化（回溯、裁军丢弃的牌下轮仍会回到牌库）。

【点数与爆牌】
· 数字牌为牌面 2～10；J、Q、K 是肖像牌；A 既不是数字牌也不是肖像牌，计分时可自动作为 1 或 11。默认点数上限为 21。
· 当前点数超过上限即爆牌。停牌或爆牌后仍可能被其他玩家效果影响；爆牌时可用祝福救回，仍爆牌则本轮锁定。
· 额外点数不计入爆牌，只在结算排名时加到点数上。“本轮”加成只在本轮有效，永久加成会保留到后续轮次。
· 牌面的点数或花色被效果改变时，牌的其他属性保持不变。

【名次与奖励】
· 按最终点数排名；同分并列，后续名次顺延（例如并列第 1 后的下一位为第 3 名）。第 1 名不扣萝卜点，其余玩家按下述数额扣点；爆牌玩家单独按爆牌档结算。
· 金块：第 1 名 +6/+8/+9/+10，第 2 名 +5/+7/+8/+9，第 3/4 名 +4/+6/+7/+8，爆牌 +3/+5/+6/+7（依次对应第 1～5 轮、第 6 轮、第 7 轮、第 8 轮起）。
· 萝卜点扣除：非第 1 名第 1 轮扣 1 点，第 2～3 轮扣 2 点，第 4 轮起扣 3 点；爆牌玩家固定扣点。恢复萝卜点先于本轮扣点结算，萝卜点上限为 10。

【商店】
· 第 2 轮商店固定提供 3 个基础祝福；第 3 轮起每轮有 5 个商品位，可出现基础祝福、加牌包、操作包或额外祝福。基础祝福最多 4 个、额外祝福最多 2 个，均不可重复；基础祝福未满 4 个时不会出现额外祝福。
· 祝福基础价 6 金（当轮首个祝福折扣价 3 金）；额外祝福 10 金，仅第一个额外祝福可享折扣价 6 金。每轮买下第一个祝福后，本轮其余祝福恢复原价。刷新价格依次为 0、1、2、3、3……；每轮最多购买 15 件商品，刷新和锁定不计入。商店限时 60 秒。
· 商品可以锁定，锁定后保留到下一轮；刷新只更换未锁定商品。卡包与操作包没有折扣。
· 每次为你随机生成商店中的基础祝福时，按已拥有的普通祝福在各图鉴类别中的数量调整权重：常规牌类拥有 0/1/2/至少 3 个时为 2/1.5/1/0.75；同花、彩花、777、肖像牌各类别拥有 0/1/至少 2 个时为 1/2/3；大牌组类别拥有 0/1/至少 2 个时为 1/1.5/2。各类别独立计算，额外祝福不受影响。

【卡包、操作包与附术】
· 加牌包 1 金：打开后从 3 张候选牌中选 1 张加入牌库，也可以放弃。候选牌按点数、肖像、花色或是否带附术分为多种卡包。
· 操作包 2 金：从你的牌库中查看 7 张牌，选 1 张进行一次变化，也可以放弃。变化包括变为 A、变为 7、改花色、改附术或删除该牌；有随机变化、花色变化、附术变化三种操作包。
· 附术：多彩（可视为任意花色）；黄金（抽到时获得 5 金块，随后失去该附术）；回溯（抽到时可选择弃牌，附术保留）；王国（抽到时本轮点数上限 +3，随后失去该附术）。一张牌最多有 1 个附术。
· 购买商品会立即触发相应祝福；点击祝福或卡包可以查看具体效果。

【操作与信息】
· 点击座位可选择 DeepSeek 或 GPT 两种本地电脑策略。位置 1 还可选择真人玩家，四个位置都选电脑时可以观战。
· 对决中点击“抽牌”或“停牌”。商店中点击商品购买，或使用刷新、锁定、结束商店。点击“牌库”可以用卡牌图片查看牌库内容；点击“已购祝福”可以查看当前已购买的祝福与效果。
· 回放中点击各玩家的“已购祝福”可以查看该玩家已购买的祝福与效果。
· 对决阶段所有玩家信息可见；商店阶段只能看到自己的牌库和信息。
"""


# ---------------------------------------------------------------------------
# 界面辅助
# ---------------------------------------------------------------------------

def _flat_button(
    parent: tk.Widget,
    text: str,
    command,
    px,
    *,
    primary: bool = False,
    enabled: bool = True,
    width: int | None = None,
    font_size: int = 12,
    wraplength: int | None = None,
) -> tk.Button:
    bg = ACCENT if primary else "#fffdf8"
    hover = ACCENT_HOVER if primary else "#f2ecdf"
    fg = "#ffffff" if primary else TEXT
    if not enabled:
        bg = "#e7e0d3"
        hover = bg
        fg = "#928a7d"
    button = tk.Button(
        parent,
        text=text,
        command=command if enabled else (lambda: None),
        font=(FONT, font_size, "bold" if primary else "normal"),
        bg=bg,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        cursor="hand2" if enabled else "arrow",
        padx=px(14),
        pady=px(8),
        wraplength=px(wraplength or 0),
        state="normal" if enabled else "disabled",
        disabledforeground=fg,
    )
    if width:
        button.configure(width=width)
    return button


class _TkDecisionProvider(DecisionProvider):
    def __init__(self, session: "WitchSession") -> None:
        self.session = session

    def choose_recall(self, player, card, game):
        result = self.session._ask_options(
            "回溯",
            f"抽到了 {card_label(card)}，可以选择弃掉这张牌（不加点，也不触发后续效果）。",
            [("保留此牌", False), ("弃掉此牌（回溯）", True)],
        )
        return bool(result)

    def choose_view_card(self, player, cards, game):
        if len(cards) <= 1:
            return 0
        result = self.session._ask_options(
            "入伍检查",
            "从查看的 3 张牌中必须选择 1 张作为本次要抽的牌（其中 1 张为牌堆顶，另外 2 张随机）：",
            [(card_label(c), i) for i, c in enumerate(cards)],
        )
        return result if isinstance(result, int) and 0 <= result < len(cards) else 0

    def choose_suit(self, player, boon_id, game):
        result = self.session._ask_options(
            "指定花色",
            f"选择「{BOON_INFO[boon_id]['name']}」要指定的花色：",
            [(SUIT_NAMES[s], s) for s in SUITS],
        )
        return result if result in SUITS else "spade"

    def choose_add_pack_card(self, player, cards, game):
        options = [(card_label(c), i) for i, c in enumerate(cards)]
        options.append(("放弃选牌", None))
        result = self.session._ask_options("加牌包", "选择 1 张牌加入牌库，或放弃：", options)
        return result if isinstance(result, int) and 0 <= result < len(cards) else None

    def choose_operation(self, player, cards, options, game):
        if not cards or not options:
            return (None, None)
        card_options = [(f"{i + 1}. {card_label(c)}", i) for i, c in enumerate(cards)]
        card_options.append(("放弃", None))
        op_names = "、".join(OPERATION_NAMES.get(op, op) for op in options)
        card_idx = self.session._ask_options(
            "操作包·选牌",
            "选择要操作的牌：",
            card_options,
            note=f"可进行的操作：{op_names}",
        )
        if not isinstance(card_idx, int) or card_idx < 0 or card_idx >= len(cards):
            return (None, None)
        op_options = [(OPERATION_NAMES.get(op, op), op) for op in options]
        op_options.append(("放弃", None))
        op = self.session._ask_options("操作包·操作", f"对 {card_label(cards[card_idx])} 使用哪种操作？", op_options)
        if op not in options:
            return (None, None)
        return (card_idx, op)

    def choose_delete_cards(self, player, cards, count, reason, game):
        """逐步让玩家选择要删除的牌；返回选中牌在 cards 中的原始下标。"""
        remaining = list(range(len(cards)))
        chosen: list[int] = []
        source_notes = {
            "授勋": "【授勋】：每轮开始时，若牌库中只有肖像牌，每有 1 张，本轮额外点数 +1。获得该祝福时，删除 2 张非肖像牌。",
            "精英化": "【精英化】：获得该祝福时，若牌库有 ≥12 张牌，删除 3 张牌，获得 3 张带有随机附术的 A。",
        }
        for n in range(count):
            if not remaining:
                break
            options = [(f"{i + 1}. {card_label(cards[i])}", i) for i in remaining]
            picked = self.session._ask_options(
                f"{reason} · 选择删除的牌",
                f"请选择要删除的第 {n + 1} 张牌（共需删除 {count} 张）：",
                options,
                note=source_notes.get(reason),
            )
            if not isinstance(picked, int) or picked not in remaining:
                break
            chosen.append(picked)
            remaining.remove(picked)
        return chosen


# ---------------------------------------------------------------------------
# 会话
# ---------------------------------------------------------------------------

class WitchSession:
    """从房间到一局结束的界面会话。"""

    SHOP_SECONDS = 60
    SHOP_AI_WAIT_MS = 450
    DUEL_AI_WAIT_MS = 420
    SUMMARY_AI_WAIT_MS = 1200

    def __init__(self, host) -> None:
        self.host = host
        self.px = host.px
        self._destroyed = False
        self._frame = tk.Frame(host.content, bg=BG)
        self._frame.place(x=0, y=0, relwidth=1, relheight=1)
        self._tip = FloatingTip(self.host, self._frame, self.px)
        self._deck_popup = DeckPopup(self.host, self._frame, self.px)
        self._boon_popup = BoonListPopup(self.host, self._frame, self.px)

        self._phase = "room"
        self._seats = ["human", "deepseek", "deepseek", "deepseek"]
        self._game: WitchGame | None = None
        self._provider = _TkDecisionProvider(self)
        self._auto_after: str | None = None
        self._shop_timer: str | None = None
        self._dialog_depth = 0
        self._dialogs: list[tk.Toplevel] = []
        self._confirm_panel: tk.Frame | None = None
        self._confirm_shadow: tk.Frame | None = None
        self._seat_picker_panel: tk.Frame | None = None
        self._seat_picker_shadow: tk.Frame | None = None
        self._shop_open = False
        self._shop_remaining = self.SHOP_SECONDS
        self._shop_countdown_label: tk.Label | None = None
        self._busy = False
        self._replay_saved = False
        self._replay_save_note = ""
        self._build_room()

    # ------------------------------------------------------------------
    # 基础
    # ------------------------------------------------------------------
    def _cancel_auto(self) -> None:
        if self._auto_after is not None:
            try:
                self._frame.after_cancel(self._auto_after)
            except tk.TclError:
                pass
            self._auto_after = None

    def _cancel_shop_timer(self) -> None:
        if self._shop_timer is not None:
            try:
                self._frame.after_cancel(self._shop_timer)
            except tk.TclError:
                pass
            self._shop_timer = None

    def _schedule_auto(self, ms: int, callback) -> None:
        self._cancel_auto()
        def run() -> None:
            self._auto_after = None
            if self._destroyed:
                return
            callback()
        self._auto_after = self._frame.after(ms, run)

    def _schedule_shop_tick(self, ms: int) -> None:
        self._cancel_shop_timer()
        def run() -> None:
            self._shop_timer = None
            if self._destroyed:
                return
            self._shop_tick()
        self._shop_timer = self._frame.after(ms, run)

    def _destroy_dialogs(self) -> None:
        for dialog in list(self._dialogs):
            try:
                if dialog.winfo_exists():
                    dialog.destroy()
            except tk.TclError:
                pass
        self._dialogs.clear()

    def _cancel_all(self) -> None:
        self._cancel_auto()
        self._cancel_shop_timer()
        self._shop_open = False
        self._destroy_dialogs()
        self._close_confirm()
        self._destroy_seat_picker()

    def _clear_frame(self) -> None:
        self._tip.hide()
        self._deck_popup.hide()
        self._boon_popup.hide()
        self._close_confirm()
        self._destroy_seat_picker()
        for child in list(self._frame.winfo_children()):
            try:
                child.destroy()
            except tk.TclError:
                pass
        self._shop_countdown_label = None

    def _close_confirm(self) -> None:
        for attr in ("_confirm_panel", "_confirm_shadow"):
            widget = getattr(self, attr)
            if widget is not None:
                try:
                    if widget.winfo_exists():
                        widget.destroy()
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _destroy_seat_picker(self) -> None:
        for attr in ("_seat_picker_panel", "_seat_picker_shadow"):
            widget = getattr(self, attr)
            if widget is not None:
                try:
                    if widget.winfo_exists():
                        widget.destroy()
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _set_phase(self, phase: str) -> None:
        self._phase = phase

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        self._cancel_all()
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
        self._game = None

    # ------------------------------------------------------------------
    # 祝福/商品说明悬浮框
    # ------------------------------------------------------------------
    def _on_boon_chip_click(self, bid: str, event) -> None:
        self._boon_popup.hide()
        self._deck_popup.hide()
        info = BOON_INFO.get(bid)
        if info is None:
            self._tip.show(event, str(bid), "（无说明）")
            return
        self._tip.show(event, str(info.get("name", bid)), str(info.get("effect", "")))

    def _on_shop_offer_click(self, offer, event):
        self._boon_popup.hide()
        self._deck_popup.hide()
        if offer.kind == "boon":
            info = BOON_INFO.get(offer.key, {})
            title = str(info.get("name", offer.key))
            detail = str(info.get("effect", ""))
        elif offer.kind == "add_pack":
            title = ADD_PACK_NAMES.get(offer.key, str(offer.key))
            detail = self._game.offer_detail(offer) if self._game is not None else ""
        else:
            title = OP_PACK_NAMES.get(offer.key, str(offer.key))
            detail = self._game.offer_detail(offer) if self._game is not None else ""
        self._tip.show(event, title, detail)
        return "break"

    def _deck_footer(self, player: Player) -> str:
        if player.draw_pile:
            top = player.draw_pile[0]
            top_enchant = ENCHANT_NAMES[top.enchant] if top.enchant else "无"
            return f"未抽堆 {len(player.draw_pile)} 张   ·   顶牌附术：{top_enchant}"
        return "未抽堆 0 张   ·   顶牌附术：无（牌堆已空）"

    def _on_deck_click(self, event, deck, *, ace_values=None, footer: str = "") -> str:
        self._tip.hide()
        self._boon_popup.hide()
        self._deck_popup.show(event, deck, ace_values=ace_values, footer=footer)
        return "break"

    def _on_boon_list_click(self, event, boons, *, title: str = "已购祝福") -> str:
        self._tip.hide()
        self._deck_popup.hide()
        self._boon_popup.show(event, boons, title=title)
        return "break"

    @property
    def in_room(self) -> bool:
        return self._phase == "room"

    def return_to_room(self) -> None:
        self._return_to_room()

    def _return_to_room(self) -> None:
        self._cancel_all()
        self._game = None
        self._set_phase("room")
        self._build_room()

    # ------------------------------------------------------------------
    # 房间
    # ------------------------------------------------------------------
    def _build_room(self) -> None:
        self._cancel_all()
        self._set_phase("room")
        self._shop_open = False
        self.host.set_topbar_visible(True)
        self._clear_frame()

        holder = tk.Frame(self._frame, bg=BG)
        holder.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            holder, text="四人混战", bg=BG, fg=TEXT, font=(FONT, 40, "bold")
        ).pack()

        tk.Label(
            holder,
            text="4 人混战 · 点击座位切换玩家或电脑策略。\n位置 1 可选真人，所有位置都可选 DeepSeek 或 GPT。",
            bg=BG,
            fg=MUTED,
            font=(FONT, 13),
            justify="center",
        ).pack(pady=(self.px(8), self.px(26)))

        seats = tk.Frame(holder, bg=BG)
        seats.pack()
        for i in range(4):
            is_first = i == 0
            current = self._seats[i]
            if current == "human":
                main_text = "玩家"
            elif current == "deepseek":
                main_text = AI_MODEL_NAMES["deepseek"]
            else:
                main_text = AI_MODEL_NAMES["gpt"]
            card = tk.Frame(
                seats,
                bg="#fffdf8",
                highlightbackground=ACCENT if is_first else BORDER,
                highlightthickness=self.px(2 if is_first else 1),
                width=self.px(220),
                height=self.px(230),
            )
            card.pack_propagate(False)
            card.pack(side="left", padx=self.px(9))
            tk.Label(
                card, text=f"位置 {i + 1}", bg="#fffdf8", fg=MUTED, font=(FONT, 12, "bold")
            ).pack(pady=(self.px(18), self.px(20)))
            main = tk.Label(
                card,
                text=main_text,
                bg="#fffdf8",
                fg=TEXT,
                font=(FONT, 28, "bold"),
                justify="center",
            )
            main.pack(expand=True)
            for widget in (card, *card.winfo_children()):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _event, seat_idx=i: self._open_seat_picker(seat_idx))

        tk.Label(
            holder,
            text="祝福、卡包和操作包的详细规则可以在“玩法说明”里查看。",
            bg=BG,
            fg=MUTED,
            font=(FONT, 11),
        ).pack(pady=(self.px(22), self.px(10)))

        CapsuleButton(
            holder,
            text="开始游戏",
            command=self._start_game,
            px=self.px,
            width=260,
            height=70,
            font_size=24,
            primary=True,
        ).pack(pady=(self.px(8), 0))

    def _open_seat_picker(self, seat_idx: int) -> None:
        if self._phase != "room":
            return
        self._destroy_seat_picker()
        if seat_idx == 0:
            options = [
                ("human", "玩家"),
                ("deepseek", AI_MODEL_NAMES["deepseek"]),
                ("gpt", AI_MODEL_NAMES["gpt"]),
            ]
        else:
            options = [
                ("deepseek", AI_MODEL_NAMES["deepseek"]),
                ("gpt", AI_MODEL_NAMES["gpt"]),
            ]

        px = self.px
        panel_w = px(680)
        panel_h = px(270 if seat_idx == 0 else 250)
        shadow = tk.Frame(self._frame, bg=PANEL_SHADOW)
        shadow.place(
            relx=0.5, rely=0.5, anchor="center",
            width=panel_w, height=panel_h, x=px(9), y=px(11),
        )
        panel = tk.Frame(
            self._frame,
            bg=PANEL_BG,
            highlightbackground=BORDER,
            highlightthickness=px(1),
        )
        panel.place(relx=0.5, rely=0.5, anchor="center", width=panel_w, height=panel_h)
        panel.lift()

        header = tk.Frame(panel, bg=PANEL_BG)
        header.pack(fill="x", padx=px(26), pady=(px(20), px(8)))
        tk.Label(
            header,
            text=f"选择位置 {seat_idx + 1}",
            bg=PANEL_BG,
            fg=TEXT,
            font=(FONT, 22, "bold"),
        ).pack(side="left")
        _circle_close_button(
            header, px, PANEL_BG, self._destroy_seat_picker, size=34
        ).pack(side="right")

        grid = tk.Frame(panel, bg=PANEL_BG)
        grid.pack(fill="both", expand=True, padx=px(18), pady=(px(4), px(20)))
        for col in range(len(options)):
            grid.columnconfigure(col, weight=1, uniform="seat_options")
        grid.rowconfigure(0, weight=1)
        for j, (kind, label) in enumerate(options):
            chosen = self._seats[seat_idx] == kind
            tk.Button(
                grid,
                text=label,
                cursor="hand2",
                font=(FONT, -px(17), "bold"),
                relief="flat",
                borderwidth=0,
                bg=ACCENT if chosen else "#efe8d9",
                fg="white" if chosen else TEXT,
                activebackground=ACCENT_HOVER,
                activeforeground="white",
                wraplength=px(180),
                command=lambda k=kind: self._choose_seat(seat_idx, k),
            ).grid(row=0, column=j, padx=px(5), pady=px(5), sticky="nsew")
        self._seat_picker_shadow = shadow
        self._seat_picker_panel = panel

    def _choose_seat(self, seat_idx: int, kind: str) -> None:
        if self._phase != "room":
            return
        allowed = {"human", "deepseek", "gpt"} if seat_idx == 0 else {"deepseek", "gpt"}
        if kind not in allowed:
            return
        self._seats[seat_idx] = kind
        self._destroy_seat_picker()
        self._build_room()

    def _start_game(self) -> None:
        kinds = list(self._seats)
        self._game = WitchGame(kinds, provider=self._provider, record_replay=True)
        self._replay_saved = False
        self._replay_save_note = ""
        self._game.start_game()
        self._set_phase("duel" if self._game.phase == "duel" else "shop")
        self._dispatch_phase()

    # ------------------------------------------------------------------
    # 流程调度
    # ------------------------------------------------------------------
    def _dispatch_phase(self) -> None:
        if self._destroyed or self._game is None:
            return
        phase = self._game.phase
        if phase == "shop":
            if self._human_can_shop():
                self._build_shop_screen()
            else:
                self._build_waiting_screen("其他玩家正在商店……")
                self._schedule_auto(self.SHOP_AI_WAIT_MS, self._auto_finish_shop)
        elif phase == "duel":
            self._build_duel_screen()
        elif phase == "round_over":
            self._build_round_summary_screen()
        elif phase == "game_over":
            self._build_game_over_screen()
        else:
            self._build_waiting_screen("正在准备对局……")
            self._schedule_auto(self.SHOP_AI_WAIT_MS, self._auto_finish_shop)

    def _human_can_shop(self) -> bool:
        if self._game is None or self._game.human_index is None:
            return False
        return self._game.players[self._game.human_index].alive

    def _build_waiting_screen(self, text: str) -> None:
        self._cancel_auto()
        self._cancel_shop_timer()
        self._shop_open = False
        self._clear_frame()
        self.host.set_topbar_visible(True)
        holder = tk.Frame(self._frame, bg=BG)
        holder.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(holder, text=text, bg=BG, fg=TEXT, font=(FONT, 24, "bold")).pack()

    def _auto_finish_shop(self) -> None:
        if self._destroyed or self._game is None or self._game.phase != "shop":
            return
        self._game.complete_shop_phase()
        self._dispatch_phase()

    # ------------------------------------------------------------------
    # 商店
    # ------------------------------------------------------------------
    def _build_shop_screen(self) -> None:
        self._cancel_auto()
        self._cancel_shop_timer()
        self._shop_open = True
        self._shop_remaining = self.SHOP_SECONDS
        self._set_phase("shop")
        self.host.set_topbar_visible(True)
        self._render_shop_content()
        self._schedule_shop_tick(1000)

    def _render_shop_content(self) -> None:
        self._clear_frame()
        if self._game is None or self._game.human_index is None:
            return
        p = self._game.players[self._game.human_index]
        holder = tk.Frame(self._frame, bg=BG)
        holder.pack(fill="both", expand=True, padx=self.px(34), pady=(self.px(14), self.px(18)))

        tk.Label(
            holder,
            text=f"第 {self._game.round_no} 轮 · 你的商店",
            bg=BG,
            fg=TEXT,
            font=(FONT, 28, "bold"),
        ).pack(anchor="w")

        info = tk.Frame(holder, bg=BG)
        info.pack(fill="x", pady=(self.px(8), self.px(14)))
        if not p.discount_available:
            discount_status = "已用"
        elif boon_discount_available(p.discount_available, p.base_count(), p.extra_count()):
            discount_status = "可用"
        else:
            discount_status = "不可用"
        InfoBlock(
            info,
            f"金块 {p.gold}   ·   购买 {p.purchase_count}/15   ·   "
            f"祝福折扣：{discount_status}",
            px=self.px,
            bg=BG,
            fg=TEXT,
            font_size=14,
            font_family=FONT,
        ).pack(side="left")
        deck_link = tk.Label(
            info,
            text=f"牌库（{len(p.deck)}）",
            bg=BG,
            fg=ACCENT,
            font=(FONT, 14, "bold"),
            cursor="hand2",
        )
        deck_link.pack(side="left", padx=(self.px(22), 0))
        deck_link.bind(
            "<Button-1>",
            lambda event, player=p: self._on_deck_click(
                event,
                player.deck,
                ace_values=player.ace_values,
                footer=self._deck_footer(player),
            ),
        )
        bought_link = tk.Label(
            info,
            text=f"已购祝福（{len(p.boons)}）",
            bg=BG,
            fg=ACCENT,
            font=(FONT, 14, "bold"),
            cursor="hand2",
        )
        bought_link.pack(side="left", padx=(self.px(22), 0))
        bought_link.bind(
            "<Button-1>",
            lambda event, player=p: self._on_boon_list_click(
                event, player.boons, title="已购祝福"
            ),
        )
        self._shop_countdown_label = tk.Label(
            info,
            text=f"倒计时：{self._shop_remaining} 秒",
            bg=BG,
            fg=ERROR if self._shop_remaining <= 10 else MUTED,
            font=(FONT, 14, "bold"),
        )
        self._shop_countdown_label.pack(side="right")

        slots_frame = tk.Frame(holder, bg=BG)
        slots_frame.pack(fill="x", pady=(self.px(4), self.px(12)))
        slots = p.shop_slots
        count = max(1, len(slots))
        for col in range(count):
            slots_frame.grid_columnconfigure(col, weight=1, uniform="offer")
        for i in range(len(slots)):
            self._build_offer_card(slots_frame, p, i).grid(
                row=0, column=i, sticky="nsew", padx=self.px(7)
            )
        if not slots:
            tk.Label(
                slots_frame, text="没有可购买的商品", bg=BG, fg=MUTED, font=(FONT, 13)
            ).grid(row=0, column=0)

        refresh_cost = self._game.refresh_cost(p)
        bottom = tk.Frame(holder, bg=BG)
        bottom.pack(fill="x", pady=(self.px(10), 0))

        refresh = tk.Button(
            bottom,
            text=f"刷新商店（{refresh_cost} 金）",
            command=self._on_refresh_shop,
            font=(FONT, 14, "bold"),
            bg="#fffdf8",
            fg=TEXT if p.gold >= refresh_cost else "#928a7d",
            activebackground="#f2ecdf",
            relief="flat",
            borderwidth=0,
            highlightbackground=BORDER,
            highlightthickness=self.px(1),
            cursor="hand2" if p.gold >= refresh_cost else "arrow",
            padx=self.px(20),
            pady=self.px(10),
            state="normal" if p.gold >= refresh_cost else "disabled",
            disabledforeground="#928a7d",
        )
        refresh.pack(side="left")

        CapsuleButton(
            bottom,
            text="结束商店",
            command=self._finish_shop,
            px=self.px,
            width=200,
            height=62,
            font_size=20,
            primary=True,
        ).pack(side="right")

        notice_text = self._game.log[-1] if self._game.log else ""
        tk.Label(
            holder,
            text=notice_text,
            bg=BG,
            fg=MUTED,
            font=(FONT, 11),
            anchor="w",
            justify="left",
            wraplength=self.px(1280),
        ).pack(fill="x", pady=(self.px(12), 0))

    def _build_offer_card(self, parent: tk.Widget, p: Player, slot_idx: int) -> tk.Frame:
        offer = p.shop_slots[slot_idx]
        card = tk.Frame(
            parent,
            bg="#fffdf8",
            highlightbackground=ACCENT if offer is not None and offer.locked else BORDER,
            highlightthickness=self.px(2 if offer is not None and offer.locked else 1),
        )
        inner = tk.Frame(card, bg="#fffdf8")
        inner.pack(fill="both", expand=True, padx=self.px(14), pady=self.px(12))
        if offer is None:
            tk.Label(
                inner, text="已售出 / 空位", bg="#fffdf8", fg=MUTED, font=(FONT, 13)
            ).pack(pady=self.px(28))
            return card

        if offer.kind == "boon":
            tag = "额外祝福" if offer.key in ("R95", "R96", "R98", "R99") else "基础祝福"
            title = BOON_INFO[offer.key]["name"]
            detail = BOON_INFO[offer.key]["effect"]
        else:
            tag = "卡包"
            title = ADD_PACK_NAMES[offer.key] if offer.kind == "add_pack" else OP_PACK_NAMES[offer.key]
            detail = self._game.offer_detail(offer)
        head = tk.Frame(inner, bg="#fffdf8")
        head.pack(fill="x")
        icon = OfferIcon(
            head, offer.kind, offer.key, px=self.px, bg="#fffdf8", size=self.px(42)
        )
        icon.pack(side="left", anchor="n", padx=(0, self.px(9)))
        icon.configure(cursor="hand2")
        icon.bind("<Button-1>", lambda event, o=offer: self._on_shop_offer_click(o, event))
        head_text = tk.Frame(head, bg="#fffdf8")
        head_text.pack(side="left", fill="x", expand=True)
        tag_label = tk.Label(
            head_text, text=tag, bg="#fffdf8", fg=MUTED, font=(FONT, 10, "bold")
        )
        tag_label.pack(anchor="w")
        tag_label.configure(cursor="hand2")
        tag_label.bind("<Button-1>", lambda event, o=offer: self._on_shop_offer_click(o, event))
        title_label = tk.Label(
            head_text, text=title, bg="#fffdf8", fg=TEXT, font=(FONT, 15, "bold"),
            wraplength=self.px(170), justify="left", anchor="w"
        )
        title_label.pack(anchor="w", pady=(self.px(1), self.px(2)))
        title_label.configure(cursor="hand2")
        title_label.bind("<Button-1>", lambda event, o=offer: self._on_shop_offer_click(o, event))

        if offer.kind == "boon":
            price, discounted = boon_price_info(
                offer.key, p.discount_available, p.extra_count()
            )
            price_text = f"{price} 金" + ("（折扣）" if discounted else "")
        else:
            price = self._game.offer_price(p, offer)
            price_text = f"{price} 金"
        tk.Label(
            inner, text=price_text, bg="#fffdf8", fg=ACCENT, font=(FONT, 13, "bold")
        ).pack(anchor="w", pady=(self.px(8), self.px(6)))

        enabled = p.purchase_count < 15 and p.gold >= price
        # 祝福上限与规则校验交给引擎，界面仅做价格灰化。
        buy = _flat_button(
            inner,
            "购买",
            lambda idx=slot_idx: self._on_buy_slot(idx),
            self.px,
            primary=True,
            enabled=enabled,
            width=10,
            font_size=12,
        )
        buy.pack(fill="x")
        lock_text = "解锁" if offer.locked else "锁定"
        lock = _flat_button(
            inner, lock_text, lambda idx=slot_idx: self._on_lock_slot(idx), self.px,
            enabled=True, width=10, font_size=11,
        )
        lock.pack(fill="x", pady=(self.px(5), 0))
        return card

    def _shop_tick(self) -> None:
        if self._destroyed or not self._shop_open or self._game is None or self._game.phase != "shop":
            return
        if self._confirm_panel is not None or self._dialog_depth > 0 or self._busy:
            self._schedule_shop_tick(100)
            return
        self._shop_remaining -= 1
        if self._shop_countdown_label is not None:
            try:
                self._shop_countdown_label.configure(
                    text=f"倒计时：{max(0, self._shop_remaining)} 秒",
                    fg=ERROR if self._shop_remaining <= 10 else MUTED,
                )
            except tk.TclError:
                pass
        if self._shop_remaining <= 0:
            self._finish_shop()
        else:
            self._schedule_shop_tick(1000)

    def _on_buy_slot(self, slot_idx: int) -> None:
        if self._busy or self._game is None or self._game.phase != "shop":
            return
        if self._game.human_index is None:
            return
        self._busy = True
        try:
            self._game.buy_offer(self._game.human_index, slot_idx)
        finally:
            self._busy = False
        if self._game.phase == "shop" and self._shop_open:
            self._render_shop_content()
        else:
            self._dispatch_phase()

    def _on_lock_slot(self, slot_idx: int) -> None:
        if self._busy or self._game is None or self._game.phase != "shop":
            return
        if self._game.human_index is None:
            return
        self._game.toggle_lock(self._game.human_index, slot_idx)
        if self._shop_open:
            self._render_shop_content()

    def _on_refresh_shop(self) -> None:
        if self._busy or self._game is None or self._game.phase != "shop":
            return
        if self._game.human_index is None:
            return
        self._game.refresh_shop(self._game.human_index)
        if self._shop_open:
            self._render_shop_content()

    def _finish_shop(self) -> None:
        if self._game is None or self._game.phase != "shop":
            return
        self._cancel_auto()
        self._cancel_shop_timer()
        self._shop_open = False
        self._game.complete_shop_phase()
        self._dispatch_phase()

    # ------------------------------------------------------------------
    # 对局
    # ------------------------------------------------------------------
    def _build_duel_screen(self) -> None:
        self._cancel_auto()
        self._cancel_shop_timer()
        self._shop_open = False
        self._set_phase("duel")
        self._clear_frame()
        if self._game is None:
            return
        game = self._game
        self.host.set_topbar_visible(True)

        root = tk.Frame(self._frame, bg=BG)
        root.pack(fill="both", expand=True, padx=self.px(26), pady=(self.px(4), self.px(14)))

        status = tk.Frame(root, bg=BG)
        status.pack(fill="x")
        current_turn = min(game.turn_no + 1, 30) if game.phase == "duel" else game.turn_no
        leader = game.players[game.marker].name
        tk.Label(
            status,
            text=f"第 {game.round_no} 轮   ·   第 {current_turn}/30 回合   ·   起始标识：{leader}",
            bg=BG,
            fg=TEXT,
            font=(FONT, 15, "bold"),
        ).pack(side="left")
        tk.Label(
            status,
            text="点数上限与额外点数已计入面板；所有玩家信息均可见。",
            bg=BG,
            fg=MUTED,
            font=(FONT, 10),
        ).pack(side="right")

        panels = tk.Frame(root, bg=BG)
        panels.pack(fill="both", expand=True, pady=(self.px(8), self.px(8)))
        for c in range(2):
            panels.grid_columnconfigure(c, weight=1, uniform="player")
        for r in range(2):
            panels.grid_rowconfigure(r, weight=1, uniform="player")
        for p in game.players:
            self._build_player_panel(panels, p).grid(
                row=p.index // 2, column=p.index % 2, sticky="nsew",
                padx=self.px(7), pady=self.px(6),
            )

        bottom = tk.Frame(root, bg=BG)
        bottom.pack(fill="x", pady=(self.px(2), 0))
        self._build_duel_controls(bottom, game)
        self._build_log_box(bottom, game)

        if game.phase == "duel" and not game.human_can_act():
            self._schedule_auto(self.DUEL_AI_WAIT_MS, self._auto_duel_step)

    def _build_player_panel(self, parent: tk.Widget, p: Player) -> tk.Frame:
        game = self._game
        assert game is not None
        highlight = ACCENT if p.is_human else BORDER
        panel = tk.Frame(
            parent, bg="#fffdf8", highlightbackground=highlight,
            highlightthickness=self.px(2 if p.is_human else 1),
        )
        inner = tk.Frame(panel, bg="#fffdf8")
        inner.pack(fill="both", expand=True, padx=self.px(14), pady=self.px(10))

        if not p.alive:
            state = "淘汰"
        elif p.busted:
            state = "爆牌"
        elif p.stood:
            state = "已停牌"
        elif p.is_human and game.human_can_act():
            state = "等待你选择"
        else:
            state = "待行动"
        header = tk.Frame(inner, bg="#fffdf8")
        header.pack(fill="x")
        color = PLAYER_COLORS[p.index % len(PLAYER_COLORS)]
        tk.Label(
            header, text=p.name, bg="#fffdf8", fg=color, font=(FONT, 17, "bold")
        ).pack(side="left")
        tk.Label(
            header, text=state, bg="#fffdf8",
            fg=ERROR if state in ("淘汰", "爆牌") else (ACCENT if state == "等待你选择" else MUTED),
            font=(FONT, 11, "bold"),
        ).pack(side="right")

        InfoBlock(
            inner,
            f"萝卜 {p.carrots}/10   ·   金块 {p.gold}   ·   上限 {p.limit()}   ·   "
            f"当前点数 {p.total_points()}   ·   额外点数 {p.extra_points}",
            px=self.px,
            bg="#fffdf8",
            fg=TEXT,
            font_size=11,
            font_family=FONT,
        ).pack(fill="x", pady=(self.px(4), self.px(2)))

        tk.Label(
            inner,
            text=f"手牌（{len(p.hand)}）",
            bg="#fffdf8", fg=TEXT, font=(FONT, 10, "bold"), anchor="w",
        ).pack(fill="x", anchor="w", pady=(self.px(4), 0))
        CardHand(
            inner, p.hand, px=self.px, ace_values=p.ace_values,
            card_height=self.px(64), max_per_row=8, bg="#fffdf8",
            empty_text="（尚未抽牌）",
        ).pack(fill="x", anchor="w", pady=(self.px(1), self.px(2)))

        boon_row = tk.Frame(inner, bg="#fffdf8")
        boon_row.pack(fill="x", anchor="w", pady=(self.px(2), 0))
        tk.Label(
            boon_row, text="祝福：", bg="#fffdf8", fg=TEXT, font=(FONT, 9, "bold")
        ).pack(side="left", anchor="n")
        BoonChips(
            boon_row, p.boons, px=self.px, bg="#fffdf8",
            chip_height=self.px(24), empty_text="（无）",
            on_click=self._on_boon_chip_click,
        ).pack(side="left", fill="x", expand=True)

        deck_row = tk.Frame(inner, bg="#fffdf8")
        deck_row.pack(fill="x", anchor="w", pady=(self.px(3), 0))
        deck_label = tk.Label(
            deck_row,
            text=f"牌库（{len(p.draw_pile)}）",
            bg="#fffdf8",
            fg=TEXT,
            font=(FONT, 10, "bold"),
            cursor="hand2",
            anchor="w",
        )
        deck_label.pack(side="left")
        deck_label.bind(
            "<Button-1>",
            lambda event, player=p: self._on_deck_click(
                event,
                player.draw_pile,
                ace_values=player.ace_values,
                footer=self._deck_footer(player),
            ),
        )
        return panel

    def _build_duel_controls(self, parent: tk.Widget, game: WitchGame) -> None:
        controls = tk.Frame(parent, bg=BG)
        controls.pack(side="left", padx=(0, self.px(16)))
        if game.human_can_act():
            human = game.players[game.human_index]
            draw_enabled = bool(human.draw_pile)
            CapsuleButton(
                controls,
                text="抽牌",
                command=lambda: self._on_human_action("draw"),
                px=self.px,
                width=140,
                height=58,
                font_size=20,
                primary=True,
                enabled=draw_enabled,
            ).pack(side="left", padx=(0, self.px(8)))
            CapsuleButton(
                controls,
                text="停牌",
                command=lambda: self._on_human_action("stand"),
                px=self.px,
                width=140,
                height=58,
                font_size=20,
                primary=False,
            ).pack(side="left")
        else:
            if game.human_index is None:
                text = "电脑对局进行中……"
            else:
                human = game.players[game.human_index]
                if not human.alive:
                    text = "你已被淘汰，正在观战……"
                elif human.stood:
                    text = "你已停牌，等待其他玩家……"
                elif human.busted:
                    text = "你已锁定爆牌，等待本轮结束……"
                else:
                    text = "等待电脑行动……"
            tk.Label(controls, text=text, bg=BG, fg=MUTED, font=(FONT, 13, "bold")).pack(anchor="w")

    def _build_log_box(self, parent: tk.Widget, game: WitchGame) -> None:
        box = tk.Frame(
            parent, bg="#fffdf8", highlightbackground=BORDER, highlightthickness=self.px(1)
        )
        box.pack(side="left", fill="both", expand=True)
        lines = game.log[-4:] if game.log else ["对局开始"]
        tk.Label(
            box,
            text="\n".join(lines),
            bg="#fffdf8",
            fg=MUTED,
            font=(FONT, 9),
            justify="left",
            anchor="w",
            wraplength=self.px(700),
        ).pack(fill="both", expand=True, padx=self.px(10), pady=self.px(6))

    def _on_human_action(self, action: str) -> None:
        if self._busy or self._destroyed or self._game is None or self._game.phase != "duel":
            return
        if not self._game.human_can_act():
            return
        self._busy = True
        try:
            self._game.resolve_cycle(action)
        finally:
            self._busy = False
        self._dispatch_phase()

    def _auto_duel_step(self) -> None:
        if self._destroyed or self._game is None or self._game.phase != "duel":
            return
        if self._confirm_panel is not None:
            self._schedule_auto(150, self._auto_duel_step)
            return
        self._game.resolve_cycle(None)
        self._dispatch_phase()

    # ------------------------------------------------------------------
    # 轮末与结算
    # ------------------------------------------------------------------
    def _build_round_summary_screen(self) -> None:
        self._cancel_auto()
        self._cancel_shop_timer()
        self._shop_open = False
        self._set_phase("round_over")
        self._clear_frame()
        if self._game is None:
            return
        game = self._game
        summary = game.round_summary or {}

        holder = tk.Frame(self._frame, bg=BG)
        holder.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            holder, text=f"第 {game.round_no} 轮结束", bg=BG, fg=TEXT, font=(FONT, 32, "bold")
        ).pack(pady=(0, self.px(6)))
        tk.Label(
            holder, text="萝卜点归零者已淘汰；存活者领取本轮金块并进入下一轮商店。",
            bg=BG, fg=MUTED, font=(FONT, 12)
        ).pack(pady=(0, self.px(18)))

        lines: list[str] = []
        ranks = summary.get("ranks", {})
        order = sorted(
            ranks,
            key=lambda idx: (99 if ranks[idx] == "bust" else int(ranks[idx]), idx),
        )
        for idx in order:
            p = game.players[idx]
            rank = ranks[idx]
            rank_text = "爆牌" if rank == "bust" else f"第 {rank} 名"
            score = summary.get("scores", {}).get(idx, p.final_score())
            gold = summary.get("gold", {}).get(idx, 0)
            loss = summary.get("carrot_loss", {}).get(idx, 0)
            before = summary.get("carrot_before", {}).get(idx, p.carrots)
            after = summary.get("carrot_after", {}).get(idx, p.carrots)
            eliminated = idx in summary.get("eliminated", [])
            suffix = "  → 淘汰" if eliminated else ""
            lines.append(
                f"{rank_text}  ·  {p.name}  ·  得分 {score}  ·  金块 +{gold}  ·  "
                f"萝卜 {before}→{after}（-{loss}）{suffix}"
            )
        panel = tk.Frame(
            holder, bg="#fffdf8", highlightbackground=BORDER, highlightthickness=self.px(1)
        )
        panel.pack(fill="x", pady=(0, self.px(20)))
        tk.Label(
            panel,
            text="\n".join(lines),
            bg="#fffdf8",
            fg=TEXT,
            font=(FONT, 12),
            justify="left",
            anchor="w",
            wraplength=self.px(820),
            padx=self.px(18),
            pady=self.px(14),
        ).pack()

        human_alive = game.human_index is not None and game.players[game.human_index].alive
        if human_alive:
            CapsuleButton(
                holder,
                text="进入下一轮",
                command=self._on_next_round,
                px=self.px,
                width=240,
                height=68,
                font_size=22,
                primary=True,
            ).pack()
        else:
            tk.Label(
                holder, text="电脑对局自动继续……", bg=BG, fg=MUTED, font=(FONT, 12)
            ).pack()
            self._schedule_auto(self.SUMMARY_AI_WAIT_MS, self._on_next_round)

    def _on_next_round(self) -> None:
        if self._game is None or self._game.phase != "round_over":
            return
        self._game.advance_round()
        self._dispatch_phase()

    def _build_game_over_screen(self) -> None:
        self._cancel_auto()
        self._cancel_shop_timer()
        self._shop_open = False
        self._set_phase("game_over")
        self._clear_frame()
        if self._game is None:
            return
        game = self._game
        self._save_replay()

        holder = tk.Frame(self._frame, bg=BG)
        holder.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(
            holder, text="对局结束", bg=BG, fg=TEXT, font=(FONT, 40, "bold")
        ).pack()
        winners = "、".join(game.players[i].name for i in game.winners) or "无人"
        tk.Label(
            holder,
            text=f"获得第一：{winners}",
            bg=BG,
            fg=ACCENT,
            font=(FONT, 24, "bold"),
        ).pack(pady=(self.px(10), self.px(18)))

        rows: list[str] = []
        for p in sorted(game.players, key=lambda q: (game.final_ranks.get(q.index, 99), q.index)):
            rank = game.final_ranks.get(p.index, "?")
            rank_text = "第 1 名" if rank == 1 and p.index in game.winners else (
                f"并列第 1 名" if rank == 1 else f"第 {rank} 名"
            )
            rows.append(
                f"{rank_text}  ·  {p.name}  ·  萝卜 {p.carrots}  ·  金块 {p.gold}  ·  "
                f"祝福 {len(p.boons)} 个"
            )
        panel = tk.Frame(
            holder, bg="#fffdf8", highlightbackground=BORDER, highlightthickness=self.px(1)
        )
        panel.pack(pady=(0, self.px(20)))
        tk.Label(
            panel,
            text="\n".join(rows),
            bg="#fffdf8",
            fg=TEXT,
            font=(FONT, 12),
            justify="left",
            anchor="w",
            padx=self.px(20),
            pady=self.px(14),
        ).pack()

        if self._replay_save_note:
            tk.Label(
                holder,
                text=self._replay_save_note,
                bg=BG,
                fg=ERROR if "失败" in self._replay_save_note else MUTED,
                font=(FONT, 11),
            ).pack(pady=(0, self.px(12)))

        buttons = tk.Frame(holder, bg=BG)
        buttons.pack()
        CapsuleButton(
            buttons,
            text="返回房间",
            command=self._return_to_room,
            px=self.px,
            width=220,
            height=66,
            font_size=21,
            primary=True,
        ).pack(side="left", padx=self.px(8))
        CapsuleButton(
            buttons,
            text="返回目录",
            command=self.host.show_directory,
            px=self.px,
            width=220,
            height=66,
            font_size=21,
            primary=False,
        ).pack(side="left", padx=self.px(8))

    def _save_replay(self) -> None:
        if self._replay_saved or self._game is None or not self._game.game_over:
            return
        try:
            ReplayStore().save_game(self._game)
            self._replay_saved = True
            self._replay_save_note = "本局回放已自动保存，可在「对局回放」中查看。"
        except Exception as exc:  # 保存失败不应阻止结算界面显示
            self._replay_saved = False
            self._replay_save_note = f"回放保存失败：{exc}"

    # ------------------------------------------------------------------
    # 退出确认
    # ------------------------------------------------------------------
    def request_back(self) -> None:
        if self._destroyed:
            return
        if self._phase == "room":
            self.host.show_witch_menu()
            return
        if self._confirm_panel is not None:
            self._close_confirm()
            return

        px = self.px
        shadow = tk.Frame(self._frame, bg=PANEL_SHADOW)
        shadow.place(
            relx=0.5, rely=0.5, anchor="center", width=px(520), height=px(270),
            x=px(9), y=px(11),
        )
        panel = tk.Frame(
            self._frame, bg=PANEL_BG, highlightbackground=BORDER,
            highlightthickness=px(1),
        )
        panel.place(relx=0.5, rely=0.5, anchor="center", width=px(520), height=px(270))
        panel.lift()
        inner = tk.Frame(panel, bg=PANEL_BG)
        inner.pack(expand=True, padx=px(28), pady=px(20))
        tk.Label(
            inner, text="确定退出对局吗？", bg=PANEL_BG, fg=TEXT, font=(FONT, 24, "bold")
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
            buttons, text="继续对局", command=self._close_confirm, px=px,
            width=170, height=62, font_size=20, primary=True, surface=PANEL_BG,
        ).pack(side="left", padx=px(8))
        CapsuleButton(
            buttons, text="确认退出", command=self._confirm_exit, px=px,
            width=170, height=62, font_size=20, primary=False, surface=PANEL_BG,
        ).pack(side="left", padx=px(8))
        self._confirm_shadow = shadow
        self._confirm_panel = panel

    def _confirm_exit(self) -> None:
        self._close_confirm()
        self._return_to_room()

    # ------------------------------------------------------------------
    # 对话框（给玩家做选择用）
    # ------------------------------------------------------------------
    def _ask_options(
        self,
        title: str,
        message: str,
        options: list[tuple[str, object]],
        note: str | None = None,
    ):
        if self._destroyed:
            return None
        dialog = tk.Toplevel(self.host)
        dialog.title(title)
        dialog.configure(bg=BG)
        dialog.transient(self.host)
        dialog.resizable(False, False)
        frame = tk.Frame(dialog, bg=BG)
        frame.pack(padx=self.px(24), pady=self.px(18))
        tk.Label(
            frame, text=title, bg=BG, fg=TEXT, font=(FONT, 20, "bold")
        ).pack(anchor="w")
        tk.Label(
            frame, text=message, bg=BG, fg=MUTED, font=(FONT, 11),
            wraplength=self.px(560), justify="left", anchor="w",
        ).pack(anchor="w", pady=(self.px(8), self.px(6) if note else self.px(14)))
        if note:
            InfoBlock(
                frame,
                note,
                px=self.px,
                bg=BG,
                fg=TEXT,
                font_size=11,
                font_family=FONT,
                wraplength=self.px(560),
            ).pack(fill="x", anchor="w", pady=(0, self.px(12)))

        result = {"value": None}
        buttons = tk.Frame(frame, bg=BG)
        buttons.pack(fill="x")
        cols = 1
        if len(options) > 4:
            cols = 2
        for c in range(cols):
            buttons.grid_columnconfigure(c, weight=1)
        for idx, (text, value) in enumerate(options):
            def choose(v=value):
                result["value"] = v
                self._close_dialog(dialog)
            button = _flat_button(
                buttons, text, choose, self.px, primary=False, enabled=True,
                font_size=12, wraplength=240,
            )
            button.grid(row=idx // cols, column=idx % cols, sticky="ew",
                        padx=self.px(5), pady=self.px(5))

        self._dialogs.append(dialog)
        self._dialog_depth += 1
        try:
            dialog.update_idletasks()
            w = dialog.winfo_reqwidth()
            h = dialog.winfo_reqheight()
            x = self.host.winfo_rootx() + max(0, (self.host.winfo_width() - w) // 2)
            y = self.host.winfo_rooty() + max(0, (self.host.winfo_height() - h) // 2)
            dialog.geometry(f"+{x}+{y}")
            dialog.protocol("WM_DELETE_WINDOW", lambda: self._close_dialog(dialog, None))
            dialog.grab_set()
            dialog.focus_set()
            self.host.wait_window(dialog)
        except tk.TclError:
            pass
        finally:
            self._dialog_depth = max(0, self._dialog_depth - 1)
            if dialog in self._dialogs:
                self._dialogs.remove(dialog)
            try:
                if dialog.winfo_exists():
                    dialog.destroy()
            except tk.TclError:
                pass
        return result["value"]

    def _close_dialog(self, dialog: tk.Toplevel, value=None) -> None:
        try:
            if dialog.winfo_exists():
                dialog.destroy()
        except tk.TclError:
            pass


def create_session(host) -> WitchSession:
    return WitchSession(host)
