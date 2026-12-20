"""《魔改21点》的图形化界面控件。

本模块只负责绘制：真正的规则计算仍在 ``witch_engine`` 中。卡牌使用 Tk
Canvas 直接绘制成扑克牌样式，因而能随界面缩放保持清晰，不需要额外的图片
依赖；祝福、牌库背面和商店商品也提供小型图形辅助阅读。
"""

from __future__ import annotations

import math
import re
import tkinter as tk
from tkinter import font as tkfont
from typing import Any, Callable, Mapping

from witch_engine import (
    ADD_PACK_NAMES,
    BOON_INFO,
    ENCHANT_COLORS,
    ENCHANT_NAMES,
    OP_PACK_NAMES,
    SUIT_NAMES,
    SUIT_SYMBOLS,
)


DEFAULT_FONT = "Microsoft YaHei UI"
PANEL_BG = "#fffdf8"
CARD_BG = "#fffefb"
CARD_BORDER = "#c8beae"
CARD_SHADOW = "#ded5c6"
SUIT_COLORS = {
    "spade": "#26302c",
    "club": "#26302c",
    "heart": "#b13b34",
    "diamond": "#b13b34",
}
BOON_COLORS = ("#2f5d50", "#8a5a44", "#3f5674", "#6f5a88", "#a3543f", "#3b7f78", "#7b5ea7")
BOON_LIGHT = ("#e8f1ec", "#f4ece7", "#e9eef7", "#f0ebf7", "#f5eae7", "#e8f3f1", "#efeaf7")


def _attr(card: Any, name: str, default=None):
    if isinstance(card, Mapping):
        return card.get(name, default)
    return getattr(card, name, default)


def _map_get(mapping: Mapping | None, key: Any):
    if not mapping:
        return None
    if key in mapping:
        return mapping[key]
    text = str(key)
    if text in mapping:
        return mapping[text]
    return None


def card_view_info(card: Any, ace_values: Mapping | None = None) -> dict:
    """把引擎 Card 或回放 dict 规范成绘制卡牌所需的信息。"""
    rank = str(_attr(card, "rank", "?"))
    suit = str(_attr(card, "suit", "spade"))
    enchant = _attr(card, "enchant", None)
    value_mod = int(_attr(card, "value_mod", 0) or 0)
    temporary = bool(_attr(card, "temporary", False))
    uid = _attr(card, "uid", None)

    value_label: str | None = None
    if rank == "A":
        ace = _map_get(ace_values, uid)
        if ace is not None:
            value_label = str(ace)
    elif value_mod:
        if rank.isdigit():
            value_label = str(int(rank) + value_mod)
        else:
            value_label = f"{value_mod:+d}"

    if enchant:
        enchant_name = ENCHANT_NAMES.get(enchant, str(enchant))
        enchant_color = ENCHANT_COLORS.get(enchant, "#6f6a60")
    else:
        enchant_name = ""
        enchant_color = ""

    return {
        "rank": rank,
        "suit": suit,
        "enchant": enchant,
        "enchant_name": enchant_name,
        "enchant_color": enchant_color,
        "value_label": value_label,
        "temporary": temporary,
        "uid": uid,
    }


def _rounded_rect(canvas: tk.Canvas, x0, y0, x1, y1, radius, **kwargs):
    """在 Canvas 上画圆角矩形（Tk 没有原生的圆角矩形）。"""
    if x1 <= x0 or y1 <= y0:
        return None
    r = max(0.0, min(float(radius), (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    if r <= 0.5:
        return canvas.create_rectangle(x0, y0, x1, y1, **kwargs)
    points = (
        x0 + r, y0,
        x1 - r, y0, x1, y0, x1, y0 + r,
        x1, y1 - r, x1, y1, x1 - r, y1,
        x0 + r, y1, x0, y1, x0, y1 - r,
        x0, y0 + r, x0, y0,
    )
    return canvas.create_polygon(*points, smooth=True, splinesteps=20, **kwargs)


def _star(canvas: tk.Canvas, cx, cy, outer, fill, points=4, inner_ratio=0.38):
    coords = []
    for i in range(points * 2):
        angle = -math.pi / 2 + i * math.pi / points
        r = outer if i % 2 == 0 else outer * inner_ratio
        coords.extend((cx + math.cos(angle) * r, cy + math.sin(angle) * r))
    return canvas.create_polygon(*coords, fill=fill, outline="")


def _font(family: str, px: float, weight: str = "normal"):
    """使用负字号，让 Canvas 内的字号按像素精确跟随卡牌尺寸。"""
    return (family, -max(6, int(round(px))), weight)


def _measure(family: str, px: float, text: str, weight: str = "bold") -> int:
    try:
        return tkfont.Font(family=family, size=-max(6, int(round(px))), weight=weight).measure(text)
    except tk.TclError:
        return max(1, len(text)) * max(4, int(round(px)) * 0.6)


def _badge(
    canvas: tk.Canvas,
    x: float,
    y: float,
    text: str,
    fill: str,
    family: str,
    font_px: float,
    max_width: float | None = None,
):
    text_w = _measure(family, font_px, text, "bold")
    pad_x = max(3.0, font_px * 0.35)
    width = text_w + pad_x * 2
    if max_width is not None:
        width = min(width, max(1.0, max_width))
    height = max(10.0, font_px * 1.35)
    _rounded_rect(canvas, x, y, x + width, y + height, height / 2, fill=fill, outline="")
    canvas.create_text(
        x + width / 2, y + height / 2, text=text, fill="#ffffff",
        font=_font(family, font_px, "bold"),
    )
    return width, height


class CardHand(tk.Canvas):
    """把一手牌画成半重叠的扑克牌；超过 max_per_row 张自动分两行。"""

    def __init__(
        self,
        parent: tk.Widget,
        cards,
        *,
        px,
        ace_values: Mapping | None = None,
        card_height: int = 64,
        max_per_row: int = 8,
        bg: str = PANEL_BG,
        empty_text: str = "（尚未抽牌）",
        font_family: str = DEFAULT_FONT,
    ) -> None:
        self.px = px
        self.font_family = font_family
        self.cards = [card_view_info(card, ace_values) for card in list(cards or [])]
        self.card_height = max(28, int(card_height))
        self.max_per_row = max(1, int(max_per_row))
        self._empty_text = empty_text
        self._redraw_pending = False
        super().__init__(
            parent, bg=bg, highlightthickness=0, bd=0,
            height=self.card_height,
        )
        self.bind("<Configure>", self._on_configure)
        self.after_idle(self._request_redraw)

    def _on_configure(self, _event=None) -> None:
        self._request_redraw()

    def _request_redraw(self) -> None:
        if self._redraw_pending:
            return
        self._redraw_pending = True
        try:
            self.after_idle(self._redraw_if_alive)
        except tk.TclError:
            self._redraw_pending = False

    def _redraw_if_alive(self) -> None:
        self._redraw_pending = False
        try:
            if self.winfo_exists():
                self._redraw()
        except tk.TclError:
            pass

    def _row_layout(self, cards: list[dict]) -> list[list[dict]]:
        n = len(cards)
        if n <= self.max_per_row:
            return [cards] if cards else []
        rows = min(2, max(1, (n + self.max_per_row - 1) // self.max_per_row))
        if rows == 1:
            return [cards]
        first = (n + 1) // 2
        return [cards[:first], cards[first:]]

    def _redraw(self) -> None:
        self.delete("all")
        width = self.winfo_width()
        if width <= 1:
            width = max(80, int(self.px(420)))
        ch = self.card_height
        card_w = max(24, int(round(ch * 0.70)))
        row_gap = max(2, int(round(ch * 0.10)))

        if not self.cards:
            h = max(22, int(ch * 0.52))
            font_px = max(10, int(ch * 0.24))
            self.create_text(
                0, 0, text=self._empty_text, anchor="nw",
                fill="#8f897e", font=_font(self.font_family, font_px),
            )
            self._set_height(h)
            return

        rows = self._row_layout(self.cards)
        new_h = len(rows) * ch + (len(rows) - 1) * row_gap + 3
        for r, row in enumerate(rows):
            count = len(row)
            if count <= 1:
                step = 0
            else:
                ideal_step = card_w * 0.58
                fit_step = (width - card_w) / (count - 1)
                step = max(1, int(round(min(ideal_step, max(0.0, fit_step)))))
            total = card_w + step * (count - 1)
            x0 = max(0, (width - total) // 2) if total <= width else 0
            y = r * (ch + row_gap)
            for i, card in enumerate(row):
                self._draw_card(x0 + i * step, y, card_w, ch, card)
        self._set_height(new_h)

    def _set_height(self, height: int) -> None:
        try:
            if abs(int(float(self.cget("height"))) - height) > 0:
                self.configure(height=height)
        except (tk.TclError, ValueError):
            pass

    def _draw_card(self, x: float, y: float, w: int, h: int, card: dict) -> None:
        suit = card.get("suit", "spade")
        color = SUIT_COLORS.get(suit, "#26302c")
        rank = card.get("rank", "?")
        symbol = SUIT_SYMBOLS.get(suit, "?")
        family = self.font_family
        border = max(1, int(round(h * 0.018)))
        radius = max(3.0, w * 0.11)

        # 阴影与牌面
        _rounded_rect(self, x + 2, y + 3, x + w + 2, y + h + 3, radius,
                      fill=CARD_SHADOW, outline="")
        _rounded_rect(self, x, y, x + w, y + h, radius,
                      fill=CARD_BG, outline=CARD_BORDER, width=border)
        _rounded_rect(self, x + 2, y + 2, x + w - 2, y + h - 2,
                      max(2.0, radius - 2), fill="", outline="#eee8dc", width=1)

        # 左上角点数与花色（重叠时这部分始终可见）
        rank_px = max(8.0, h * 0.235)
        self.create_text(
            x + w * 0.11, y + h * 0.07, text=rank, anchor="nw",
            fill=color, font=_font(family, rank_px, "bold"),
        )
        self.create_text(
            x + w * 0.14, y + h * 0.325, text=symbol, anchor="nw",
            fill=color, font=_font(family, max(7.0, h * 0.16), "bold"),
        )

        # 中央大花色或字母
        center_text = rank if rank in ("J", "Q", "K") else symbol
        center_px = max(13.0, h * (0.38 if rank in ("J", "Q", "K") else 0.42))
        self.create_text(
            x + w * 0.61, y + h * 0.49, text=center_text, anchor="center",
            fill=color, font=_font(family, center_px, "bold"),
        )

        # 有效点数（A 的 1/11 或受加减影响的数字牌）
        value_label = card.get("value_label")
        if value_label:
            _badge(
                self, x + w * 0.075, y + h * 0.500, str(value_label),
                "#3f5674", family, max(6.5, h * 0.145), max_width=w * 0.53,
            )

        # 临时牌标记
        if card.get("temporary"):
            _badge(
                self, x + w * 0.700, y + h * 0.065, "临",
                "#7b5ea7", family, max(6.5, h * 0.145), max_width=w * 0.26,
            )

        # 卡牌附术：左下色签，半重叠时仍可看到
        enchant_name = card.get("enchant_name")
        if enchant_name:
            _badge(
                self, x + w * 0.07, y + h - max(12.0, h * 0.245),
                enchant_name, card.get("enchant_color") or "#7b5ea7",
                family, max(6.5, h * 0.135), max_width=w * 0.62,
            )


class FloatingTip:
    """点击触发的常驻悬浮说明：显示在点击位置附近，点击其它位置消失。"""

    def __init__(self, host, parent: tk.Widget, px) -> None:
        self.host = host
        self.parent = parent
        self.px = px
        self._tip: tk.Frame | None = None
        self._bind_id = None
        try:
            self._bind_id = self.host.bind("<Button-1>", self._on_host_click, add="+")
        except tk.TclError:
            self._bind_id = None

    def _on_host_click(self, _event=None) -> None:
        self.hide()

    def show(self, event, title: str, body: str) -> None:
        self.hide()
        parent = self.parent
        try:
            if not parent.winfo_exists():
                return
            tip = tk.Frame(
                parent,
                bg=PANEL_BG,
                highlightbackground="#b9afa0",
                highlightthickness=max(1, int(self.px(1))),
            )
            wrap = max(160, int(self.px(290)))
            inner = tk.Frame(tip, bg=PANEL_BG)
            inner.pack(padx=self.px(12), pady=self.px(9))
            tk.Label(
                inner,
                text=title,
                bg=PANEL_BG,
                fg="#25302c",
                font=(DEFAULT_FONT, 11, "bold"),
                anchor="w",
                justify="left",
                wraplength=wrap,
            ).pack(anchor="w")
            if body:
                tk.Label(
                    inner,
                    text=body,
                    bg=PANEL_BG,
                    fg="#5a554d",
                    font=(DEFAULT_FONT, 10),
                    anchor="w",
                    justify="left",
                    wraplength=wrap,
                ).pack(anchor="w", pady=(self.px(4), 0))

            parent.update_idletasks()
            width = max(1, tip.winfo_reqwidth())
            height = max(1, tip.winfo_reqheight())
            root_x = getattr(event, "x_root", None)
            root_y = getattr(event, "y_root", None)
            if root_x is None or root_y is None:
                root_x = parent.winfo_rootx() + self.px(30)
                root_y = parent.winfo_rooty() + self.px(30)
            x = int(root_x - parent.winfo_rootx() + self.px(12))
            y = int(root_y - parent.winfo_rooty() + self.px(14))
            parent_width = max(1, parent.winfo_width())
            parent_height = max(1, parent.winfo_height())
            margin = max(4, int(self.px(8)))
            if x + width + margin > parent_width:
                x = max(margin, parent_width - width - margin)
            if y + height + margin > parent_height:
                y = max(margin, int(root_y - parent.winfo_rooty() - height - self.px(10)))
            x = max(margin, x)
            y = max(margin, y)
            tip.place(x=x, y=y)
            tip.lift()
            self._tip = tip
        except tk.TclError:
            self._tip = None

    def hide(self) -> None:
        tip = self._tip
        self._tip = None
        if tip is not None:
            try:
                if tip.winfo_exists():
                    tip.destroy()
            except tk.TclError:
                pass

    def destroy(self) -> None:
        self.hide()
        if self._bind_id is not None:
            try:
                self.host.unbind("<Button-1>", self._bind_id)
            except (tk.TclError, AttributeError):
                pass
            self._bind_id = None


class InfoBlock(tk.Frame):
    """带字段名加粗的多行信息文字，可选按像素宽度自动换行。"""

    DEFAULT_BOLD_LABELS = (
        "下一轮保留锁定商品",
        "可进行的操作",
        "本轮已用爆牌",
        "已售出 / 空位",
        "已售出",
        "战斗日志",
        "牌面选项",
        "操作选项",
        "最终选择",
        "展示的卡牌",
        "本轮结算",
        "指定花色",
        "额外点数",
        "当前点数",
        "最终点数",
        "淘汰轮次",
        "最终名次",
        "牌库内容",
        "顶牌附术",
        "祝福折扣",
        "身份",
        "金块",
        "萝卜",
        "上限",
        "得分",
        "购买",
        "已购",
        "刷新",
        "牌库",
        "手牌",
        "祝福",
        "未抽堆",
        "商店",
        "操作",
    )

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        *,
        px,
        bg: str = PANEL_BG,
        fg: str = "#25302c",
        font_size: int = 9,
        font_family: str = DEFAULT_FONT,
        bold_labels: tuple[str, ...] | list[str] | None = None,
        wraplength: int | None = None,
    ) -> None:
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0)
        self._px = px
        self._bg = bg
        self._fg = fg
        self._font_size = int(font_size)
        self._wraplength = int(wraplength) if wraplength else None
        self._regular_font = tkfont.Font(family=font_family, size=self._font_size)
        self._bold_font = tkfont.Font(family=font_family, size=self._font_size, weight="bold")
        labels = tuple(bold_labels) if bold_labels is not None else self.DEFAULT_BOLD_LABELS
        labels = tuple(sorted({str(item) for item in labels if item}, key=len, reverse=True))
        self._bold_labels = set(labels)
        if labels:
            self._pattern = re.compile("(" + "|".join(re.escape(item) for item in labels) + ")")
        else:
            self._pattern = None
        self._build(text)

    def _parts(self, line: str) -> list[tuple[str, bool]]:
        if self._pattern is None:
            return [(line, False)]
        result: list[tuple[str, bool]] = []
        for part in self._pattern.split(line):
            if part:
                result.append((part, part in self._bold_labels))
        return result

    def _add_row(self, pieces: list[tuple[str, bool]]) -> None:
        row = tk.Frame(self, bg=self._bg)
        row.pack(anchor="w", fill="x")
        if not pieces:
            tk.Label(
                row, text=" ", bg=self._bg, fg=self._fg,
                font=self._regular_font, padx=0, pady=0, bd=0,
                highlightthickness=0,
            ).pack(side="left", anchor="w")
            return
        for text, is_bold in pieces:
            tk.Label(
                row, text=text, bg=self._bg, fg=self._fg,
                font=self._bold_font if is_bold else self._regular_font,
                anchor="w", justify="left", padx=0, pady=0, bd=0,
                highlightthickness=0,
            ).pack(side="left", anchor="w")

    def _build(self, text: str) -> None:
        for raw_line in str(text).split("\n"):
            pieces = self._parts(raw_line)
            if not pieces:
                self._add_row([])
                continue
            current: list[tuple[str, bool]] = []
            current_width = 0
            for part, is_bold in pieces:
                font = self._bold_font if is_bold else self._regular_font
                part_width = font.measure(part)
                if (
                    self._wraplength
                    and current
                    and current_width + part_width > self._wraplength
                ):
                    self._add_row(current)
                    current = []
                    current_width = 0
                current.append((part, is_bold))
                current_width += part_width
            self._add_row(current)


class DeckPopup:
    """点击“牌库”后弹出的四行牌库展示（按花色分行、按点数排序）。"""

    SUIT_ORDER = ("spade", "heart", "club", "diamond")
    RANK_ORDER = {
        "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7,
        "8": 8, "9": 9, "10": 10, "J": 11, "Q": 12, "K": 13, "A": 14,
    }

    def __init__(self, host, parent: tk.Widget, px, font_family: str = DEFAULT_FONT) -> None:
        self.host = host
        self.parent = parent
        self.px = px
        self.font_family = font_family
        self._popup: tk.Frame | None = None
        self._bind_id = None
        try:
            self._bind_id = self.host.bind("<Button-1>", self._on_host_click, add="+")
        except tk.TclError:
            self._bind_id = None

    def _is_inside(self, widget) -> bool:
        popup = self._popup
        if popup is None:
            return False
        try:
            while widget is not None and not isinstance(widget, str):
                if widget is popup:
                    return True
                widget = getattr(widget, "master", None)
        except tk.TclError:
            return False
        return False

    def _on_host_click(self, event=None) -> None:
        if event is not None and self._is_inside(getattr(event, "widget", None)):
            return
        self.hide()

    def hide(self) -> None:
        popup = self._popup
        self._popup = None
        if popup is not None:
            try:
                if popup.winfo_exists():
                    popup.destroy()
            except tk.TclError:
                pass

    def destroy(self) -> None:
        self.hide()
        if self._bind_id is not None:
            try:
                self.host.unbind("<Button-1>", self._bind_id)
            except (tk.TclError, AttributeError):
                pass
            self._bind_id = None

    def _sort_key(self, info: dict) -> tuple[int, int]:
        rank = str(info.get("rank", ""))
        return self.RANK_ORDER.get(rank, 0), int(info.get("uid") or 0)

    def _grouped(self, deck, ace_values: Mapping | None) -> dict[str, list[dict]]:
        grouped: dict[str, list[dict]] = {suit: [] for suit in self.SUIT_ORDER}
        for card in list(deck or []):
            info = card_view_info(card, ace_values)
            suit = str(info.get("suit", "spade"))
            grouped.setdefault(suit, []).append(info)
        for cards in grouped.values():
            cards.sort(key=self._sort_key)
        return grouped

    def show(
        self,
        event=None,
        deck=None,
        *,
        ace_values: Mapping | None = None,
        footer: str = "",
    ) -> None:
        self.hide()
        parent = self.parent
        try:
            if not parent.winfo_exists():
                return
            parent_w = max(1, int(parent.winfo_width()))
            parent_h = max(1, int(parent.winfo_height()))
            if parent_w <= 1:
                parent_w = max(1, int(self.host.winfo_width()))
            if parent_h <= 1:
                parent_h = max(1, int(self.host.winfo_height()))
            margin = max(6, int(self.px(10)))
            width = min(int(self.px(760)), max(int(self.px(420)), parent_w - 2 * margin))
            inner_pad = int(self.px(16))
            popup = tk.Frame(
                parent,
                bg=PANEL_BG,
                highlightbackground="#b9afa0",
                highlightthickness=max(1, int(self.px(1))),
            )

            header = tk.Frame(popup, bg=PANEL_BG)
            header.pack(fill="x", padx=inner_pad, pady=(self.px(10), self.px(6)))
            tk.Label(
                header, text="牌库", bg=PANEL_BG, fg="#25302c",
                font=(self.font_family, 14, "bold"),
            ).pack(side="left")
            tk.Label(
                header, text=f"（{len(list(deck or []))} 张）", bg=PANEL_BG,
                fg="#6f6a60", font=(self.font_family, 10),
            ).pack(side="left", anchor="s", padx=(self.px(4), 0))
            tk.Label(
                header, text="点击空白处关闭", bg=PANEL_BG, fg="#8f897e",
                font=(self.font_family, 9),
            ).pack(side="right")

            body = tk.Frame(popup, bg=PANEL_BG)
            body.pack(fill="x", padx=inner_pad, pady=(0, self.px(10)))
            grouped = self._grouped(deck, ace_values)
            for suit in self.SUIT_ORDER:
                cards = grouped.get(suit, [])
                row = tk.Frame(body, bg=PANEL_BG)
                row.pack(fill="x", anchor="w", pady=(0, self.px(6)))
                tk.Label(
                    row,
                    text=f"{SUIT_SYMBOLS.get(suit, '?')} {SUIT_NAMES.get(suit, suit)}（{len(cards)}）",
                    bg=PANEL_BG,
                    fg=SUIT_COLORS.get(suit, "#25302c"),
                    font=(self.font_family, 10, "bold"),
                    width=10,
                    anchor="w",
                    justify="left",
                ).pack(side="left", anchor="n", padx=(0, self.px(6)))
                CardHand(
                    row, cards, px=self.px, ace_values=ace_values,
                    card_height=self.px(58), max_per_row=99, bg=PANEL_BG,
                    empty_text="（无）", font_family=self.font_family,
                ).pack(side="left", fill="x", expand=True)

            if footer:
                tk.Label(
                    popup,
                    text=footer,
                    bg=PANEL_BG,
                    fg="#5a554d",
                    font=(self.font_family, 9),
                    justify="left",
                    anchor="w",
                    wraplength=max(100, width - 2 * inner_pad),
                ).pack(fill="x", padx=inner_pad, pady=(0, self.px(10)))

            popup.update_idletasks()
            height = max(1, int(popup.winfo_reqheight()))
            root_x = getattr(event, "x_root", None) if event is not None else None
            root_y = getattr(event, "y_root", None) if event is not None else None
            if root_x is None or root_y is None:
                root_x = parent.winfo_rootx() + self.px(30)
                root_y = parent.winfo_rooty() + self.px(30)
            x = int(root_x - parent.winfo_rootx() + self.px(10))
            y = int(root_y - parent.winfo_rooty() + self.px(14))
            if x + width + margin > parent_w:
                x = parent_w - width - margin
            if y + height + margin > parent_h:
                y = int(root_y - parent.winfo_rooty() - height - self.px(10))
            x = max(margin, min(x, max(margin, parent_w - width - margin)))
            y = max(margin, min(y, max(margin, parent_h - height - margin)))
            popup.place(x=x, y=y, width=width)
            popup.lift()
            self._popup = popup
        except tk.TclError:
            self._popup = None


class BoonListPopup:
    """点击“已购祝福”后显示已购买祝福及其完整效果。"""

    def __init__(self, host, parent: tk.Widget, px, font_family: str = DEFAULT_FONT) -> None:
        self.host = host
        self.parent = parent
        self.px = px
        self.font_family = font_family
        self._popup: tk.Frame | None = None
        self._bind_id = None
        try:
            self._bind_id = self.host.bind("<Button-1>", self._on_host_click, add="+")
        except tk.TclError:
            self._bind_id = None

    def _is_inside(self, widget) -> bool:
        popup = self._popup
        if popup is None:
            return False
        try:
            while widget is not None and not isinstance(widget, str):
                if widget is popup:
                    return True
                widget = getattr(widget, "master", None)
        except tk.TclError:
            return False
        return False

    def _on_host_click(self, event=None) -> None:
        if event is not None and self._is_inside(getattr(event, "widget", None)):
            return
        self.hide()

    def hide(self) -> None:
        popup = self._popup
        self._popup = None
        if popup is not None:
            try:
                if popup.winfo_exists():
                    popup.destroy()
            except tk.TclError:
                pass

    def destroy(self) -> None:
        self.hide()
        if self._bind_id is not None:
            try:
                self.host.unbind("<Button-1>", self._bind_id)
            except (tk.TclError, AttributeError):
                pass
            self._bind_id = None

    def show(
        self,
        event=None,
        boons=None,
        *,
        title: str = "已购祝福",
        empty_text: str = "（尚未购买祝福）",
    ) -> None:
        self.hide()
        parent = self.parent
        try:
            if not parent.winfo_exists():
                return
            parent_w = max(1, int(parent.winfo_width()))
            parent_h = max(1, int(parent.winfo_height()))
            if parent_w <= 1:
                parent_w = max(1, int(self.host.winfo_width()))
            if parent_h <= 1:
                parent_h = max(1, int(self.host.winfo_height()))
            margin = max(6, int(self.px(10)))
            width = min(int(self.px(620)), max(int(self.px(380)), parent_w - 2 * margin))
            inner_pad = int(self.px(16))
            ids = [str(bid) for bid in (boons or [])]
            popup = tk.Frame(
                parent,
                bg=PANEL_BG,
                highlightbackground="#b9afa0",
                highlightthickness=max(1, int(self.px(1))),
            )
            header = tk.Frame(popup, bg=PANEL_BG)
            header.pack(fill="x", padx=inner_pad, pady=(self.px(10), self.px(6)))
            tk.Label(
                header, text=title, bg=PANEL_BG, fg="#25302c",
                font=(self.font_family, 14, "bold"),
            ).pack(side="left")
            tk.Label(
                header, text=f"（{len(ids)} 个）", bg=PANEL_BG, fg="#6f6a60",
                font=(self.font_family, 10),
            ).pack(side="left", anchor="s", padx=(self.px(4), 0))
            tk.Label(
                header, text="点击空白处关闭", bg=PANEL_BG, fg="#8f897e",
                font=(self.font_family, 9),
            ).pack(side="right")
            body = tk.Frame(popup, bg=PANEL_BG)
            body.pack(fill="x", padx=inner_pad, pady=(0, self.px(10)))
            if not ids:
                tk.Label(
                    body, text=empty_text, bg=PANEL_BG, fg="#8f897e",
                    font=(self.font_family, 10), anchor="w",
                ).pack(fill="x", anchor="w")
            else:
                for i, bid in enumerate(ids):
                    info = BOON_INFO.get(bid, {})
                    name = str(info.get("name", bid))
                    effect = str(info.get("effect", "（无说明）"))
                    row = tk.Frame(body, bg=PANEL_BG)
                    row.pack(fill="x", anchor="w", pady=(0, self.px(5)))
                    tk.Label(
                        row, text=name, bg=PANEL_BG,
                        fg=BOON_COLORS[i % len(BOON_COLORS)],
                        font=(self.font_family, 11, "bold"), anchor="w",
                    ).pack(fill="x")
                    tk.Label(
                        row, text=effect, bg=PANEL_BG, fg="#5a554d",
                        font=(self.font_family, 9), anchor="w",
                        justify="left",
                        wraplength=max(160, width - 2 * inner_pad),
                    ).pack(fill="x", pady=(self.px(1), 0))
            popup.update_idletasks()
            height = max(1, int(popup.winfo_reqheight()))
            root_x = getattr(event, "x_root", None) if event is not None else None
            root_y = getattr(event, "y_root", None) if event is not None else None
            if root_x is None or root_y is None:
                root_x = parent.winfo_rootx() + self.px(30)
                root_y = parent.winfo_rooty() + self.px(30)
            x = int(root_x - parent.winfo_rootx() + self.px(10))
            y = int(root_y - parent.winfo_rooty() + self.px(14))
            if x + width + margin > parent_w:
                x = parent_w - width - margin
            if y + height + margin > parent_h:
                y = int(root_y - parent.winfo_rooty() - height - self.px(10))
            x = max(margin, min(x, max(margin, parent_w - width - margin)))
            y = max(margin, min(y, max(margin, parent_h - height - margin)))
            popup.place(x=x, y=y, width=width)
            popup.lift()
            self._popup = popup
        except tk.TclError:
            self._popup = None


class BoonChips(tk.Canvas):
    """用带图标的圆角标签显示祝福，自动换行。"""

    def __init__(
        self,
        parent: tk.Widget,
        boons,
        *,
        px,
        bg: str = PANEL_BG,
        chip_height: int | None = None,
        empty_text: str = "（无）",
        font_family: str = DEFAULT_FONT,
        on_click: Callable[[str, tk.Event], None] | None = None,
    ) -> None:
        self.px = px
        self.font_family = font_family
        self.boons = [str(b) for b in (boons or [])]
        self.chip_height = max(20, int(chip_height if chip_height is not None else px(24)))
        self._empty_text = empty_text
        self._redraw_pending = False
        self._on_click = on_click
        self._chip_hitboxes: list[tuple[float, float, float, float, str]] = []
        super().__init__(
            parent, bg=bg, highlightthickness=0, bd=0, height=self.chip_height,
        )
        self.bind("<Configure>", self._on_configure)
        if on_click is not None:
            self.configure(cursor="hand2")
            self.bind("<Button-1>", self._on_chip_click)
        self.after_idle(self._request_redraw)

    def _on_configure(self, _event=None) -> None:
        self._request_redraw()

    def _request_redraw(self) -> None:
        if self._redraw_pending:
            return
        self._redraw_pending = True
        try:
            self.after_idle(self._redraw_if_alive)
        except tk.TclError:
            self._redraw_pending = False

    def _redraw_if_alive(self) -> None:
        self._redraw_pending = False
        try:
            if self.winfo_exists():
                self._redraw()
        except tk.TclError:
            pass

    def _set_height(self, height: int) -> None:
        try:
            if abs(int(float(self.cget("height"))) - height) > 0:
                self.configure(height=height)
        except (tk.TclError, ValueError):
            pass

    def _redraw(self) -> None:
        self.delete("all")
        self._chip_hitboxes = []
        width = self.winfo_width()
        if width <= 1:
            width = max(120, int(self.px(480)))
        ch = self.chip_height
        if not self.boons:
            font_px = max(9, int(ch * 0.55))
            self.create_text(
                0, 0, text=self._empty_text, anchor="nw",
                fill="#8f897e", font=_font(self.font_family, font_px),
            )
            self._set_height(max(18, int(ch * 0.85)))
            return

        font_px = max(9.0, ch * 0.52)
        icon_d = max(10.0, ch * 0.60)
        pad_x = max(4.0, ch * 0.26)
        icon_gap = max(4.0, ch * 0.22)
        chip_gap = max(4.0, ch * 0.22)
        row_gap = max(3.0, ch * 0.18)

        items: list[tuple[str, str, str, float]] = []
        for idx, bid in enumerate(self.boons):
            name = BOON_INFO.get(bid, {}).get("name", bid)
            text = name
            text_w = _measure(self.font_family, font_px, text, "bold")
            cw = pad_x * 2 + icon_d + icon_gap + text_w
            items.append((bid, text, BOON_COLORS[idx % len(BOON_COLORS)], cw))

        x = 0.0
        y = 0.0
        row_count = 1
        for idx, (bid, text, color, cw) in enumerate(items):
            if x > 0 and x + cw > width:
                x = 0.0
                y += ch + row_gap
                row_count += 1
            light = BOON_LIGHT[idx % len(BOON_LIGHT)]
            _rounded_rect(
                self, x, y, x + cw, y + ch, ch / 2,
                fill=light, outline=color, width=max(1, int(round(ch * 0.05))),
            )
            # 圆形图标里的白色四角星
            cx = x + pad_x + icon_d / 2.0
            cy = y + ch / 2.0
            self.create_oval(
                cx - icon_d / 2.0, cy - icon_d / 2.0,
                cx + icon_d / 2.0, cy + icon_d / 2.0,
                fill=color, outline="",
            )
            _star(self, cx, cy, icon_d * 0.30, "#ffffff")
            self.create_text(
                x + pad_x + icon_d + icon_gap, y + ch / 2.0,
                text=text, anchor="w", fill="#25302c",
                font=_font(self.font_family, font_px, "bold"),
            )
            self._chip_hitboxes.append((x, y, x + cw, y + ch, bid))
            x += cw + chip_gap
        self._set_height(int(round(row_count * ch + (row_count - 1) * row_gap + 2)))

    def _on_chip_click(self, event) -> str | None:
        if self._on_click is None:
            return None
        for x0, y0, x1, y1, bid in self._chip_hitboxes:
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                self._on_click(bid, event)
                return "break"
        return None


class CardBackStack(tk.Canvas):
    """牌库的小卡背图：几张叠放的背面朝上的牌。"""

    def __init__(
        self,
        parent: tk.Widget,
        *,
        px,
        bg: str = PANEL_BG,
        height: int = 52,
        count: int = 1,
        top_enchant: str | None = None,
        font_family: str = DEFAULT_FONT,
    ) -> None:
        self.px = px
        self.font_family = font_family
        self._bg = bg
        self._height = max(26, int(height))
        self._count = int(count)
        self._top_enchant = top_enchant
        self._offset = max(2, int(round(self._height * 0.065)))
        self._base_h = self._height - 2 * self._offset
        self._base_w = max(18, int(round(self._base_h * 0.70)))
        width = self._base_w + 2 * self._offset + 1
        super().__init__(
            parent, bg=bg, width=width, height=self._height,
            highlightthickness=0, bd=0,
        )
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        bw, bh, off = self._base_w, self._base_h, self._offset
        empty = self._count <= 0
        back_fill = "#ddd5c6" if empty else "#2f5d50"
        inner = "#eee9dd" if empty else "#6b9384"
        glyph = "#f6f1e7" if not empty else "#fbf8f1"
        for i in range(2, -1, -1):
            x = i * off
            y = (2 - i) * off
            _rounded_rect(
                self, x, y, x + bw, y + bh, max(3, bw * 0.12),
                fill=back_fill, outline="#f4eee2", width=max(1, int(round(bh * 0.035))),
            )
            _rounded_rect(
                self, x + 3, y + 3, x + bw - 3, y + bh - 3,
                max(2, bw * 0.08), fill="", outline=inner, width=1,
            )
        # 最上面一张牌的中心符号
        cx = bw / 2.0
        cy = 2 * off + bh / 2.0
        self.create_text(
            cx, cy, text="♠", fill=glyph,
            font=_font(self.font_family, max(10.0, bh * 0.42), "bold"),
        )
        if self._top_enchant:
            color = ENCHANT_COLORS.get(self._top_enchant, "#7b5ea7")
            r = max(3.0, bh * 0.12)
            self.create_oval(
                cx + bw * 0.30 - r, 2 * off + bh * 0.17 - r,
                cx + bw * 0.30 + r, 2 * off + bh * 0.17 + r,
                fill=color, outline="#fffdf8", width=1,
            )


class OfferIcon(tk.Canvas):
    """商店商品的小插图：祝福徽记、卡包或操作包。"""

    def __init__(
        self,
        parent: tk.Widget,
        kind: str,
        key: str,
        *,
        px,
        bg: str = PANEL_BG,
        size: int | None = None,
        font_family: str = DEFAULT_FONT,
    ) -> None:
        self.kind = "add_pack" if kind == "add_pack" else ("op_pack" if kind == "op_pack" else "boon")
        self.key = str(key)
        self.font_family = font_family
        self._size = max(24, int(size if size is not None else px(44)))
        self._bg = bg
        super().__init__(
            parent, bg=bg, width=self._size, height=self._size,
            highlightthickness=0, bd=0,
        )
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        s = self._size
        if self.kind == "boon":
            color = BOON_COLORS[sum(ord(ch) for ch in self.key) % len(BOON_COLORS)]
            r = s * 0.43
            cx = cy = s / 2.0
            self.create_oval(
                cx - r, cy - r, cx + r, cy + r,
                fill="#f7f2e8", outline=color, width=max(2, int(round(s * 0.065))),
            )
            self.create_oval(
                cx - r * 0.68, cy - r * 0.68, cx + r * 0.68, cy + r * 0.68,
                fill=color, outline="",
            )
            _star(self, cx, cy, r * 0.52, "#fffdf8")
            return

        # 卡包和操作包：用几张迷你牌背面作图形。
        base = s
        if self.kind == "add_pack":
            pack_colors = ("#3f5674", "#3b7f78", "#8a5a44")
            back_x, back_y = 0.20 * base, 0.28 * base
            card_w, card_h = 0.34 * base, 0.46 * base
            _rounded_rect(self, 0.04 * base, 0.04 * base, 0.96 * base, 0.96 * base,
                          base * 0.18, fill="#e7efe9", outline="")
            for idx, color in enumerate(pack_colors):
                x = base * 0.15 + idx * base * 0.13
                y = base * 0.17 + (2 - idx) * base * 0.045
                _rounded_rect(self, x, y, x + card_w, y + card_h,
                              base * 0.06, fill=color, outline="#fffdf8",
                              width=max(1, int(round(base * 0.03))))
            cx, cy = base * 0.79, base * 0.22
            self.create_oval(cx - base * 0.10, cy - base * 0.10, cx + base * 0.10, cy + base * 0.10,
                             fill="#fffdf8", outline="#b7c7bc")
            self.create_text(cy * 0 + cx, cy, text="+", fill="#2f5d50",
                             font=_font(self.font_family, base * 0.24, "bold"))
        else:
            _rounded_rect(self, 0.04 * base, 0.04 * base, 0.96 * base, 0.96 * base,
                          base * 0.18, fill="#eef0f7", outline="")
            _rounded_rect(self, 0.16 * base, 0.20 * base, 0.72 * base, 0.84 * base,
                          base * 0.10, fill="#3f5674", outline="#fffdf8",
                          width=max(1, int(round(base * 0.035))))
            _star(self, base * 0.44, base * 0.52, base * 0.25, "#f7e7b0")
            cx, cy = base * 0.76, base * 0.34
            self.create_oval(cx - base * 0.10, cy - base * 0.10, cx + base * 0.10, cy + base * 0.10,
                             fill="#fffdf8", outline="#d1ccbe")
            self.create_text(cx, cy, text="✦", fill="#b48a2e",
                             font=_font(self.font_family, base * 0.24, "bold"))


__all__ = [
    "BoonListPopup",
    "BoonChips",
    "CardBackStack",
    "CardHand",
    "DeckPopup",
    "FloatingTip",
    "InfoBlock",
    "OfferIcon",
    "card_view_info",
]
