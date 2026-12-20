"""《魔改21点》规则引擎。

引擎不依赖 tkinter：界面通过 WitchGame 的方法推进流程，并对玩家需要选择的
地方注入 DecisionProvider。所有随机都由注入的 random.Random 产生，便于测试。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import count
import random


RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")
NUMERIC_RANKS = ("2", "3", "4", "5", "6", "7", "8", "9", "10")
PORTRAIT_RANKS = ("J", "Q", "K")
TEN_RANKS = ("10", "J", "Q", "K")
SUITS = ("spade", "heart", "club", "diamond")
SUIT_NAMES = {"spade": "黑桃", "heart": "红桃", "club": "梅花", "diamond": "方块"}
SUIT_SYMBOLS = {"spade": "♠", "heart": "♥", "club": "♣", "diamond": "♦"}
ENCHANTS = ("colorful", "gold", "recall", "kingdom")
ENCHANT_NAMES = {"colorful": "多彩", "gold": "黄金", "recall": "回溯", "kingdom": "王国"}
ENCHANT_COLORS = {"colorful": "#7b5ea7", "gold": "#b48a2e", "recall": "#3b7f78", "kingdom": "#a3543f"}

# AI 模型名称只用于界面与对局显示；具体策略在 witch_ai.py 中。
AI_MODELS = ("deepseek", "gpt")
AI_MODEL_NAMES = {
    "deepseek": "DeepSeek",
    "gpt": "GPT",
}
AI_MODEL_SHORT_NAMES = {"deepseek": "DeepSeek", "gpt": "GPT"}

BASE_CARD_UID = count(1)

BASE_BOONS = [
    "R21", "R22", "R23", "R24", "R25", "R26", "R27",
    "R31", "R32", "R33", "R34", "R35", "R36", "R37",
    "R41", "R42", "R43", "R44", "R45", "R46", "R47",
    "R51", "R52", "R53", "R54", "R55", "R56", "R61",
    "R62", "R63", "R64", "R65", "R66", "R71", "R72",
    "R73", "R74", "R75", "R76", "R77", "R81", "R82",
    "R83", "R84", "R85", "R86", "R87", "R91", "R92",
    "R93", "R94",
]
EXTRA_BOONS = ["R95", "R96", "R98", "R99"]
ALL_BOONS = BASE_BOONS + EXTRA_BOONS

BOON_NAMES = {
    "R21": "众魂", "R22": "忌惮", "R23": "簇拥", "R24": "一即为三",
    "R25": "双生子", "R26": "末位之金", "R27": "换血",
    "R31": "食腐者", "R32": "歌利亚", "R33": "不义之财",
    "R34": "玫瑰回应", "R35": "虚张声势", "R36": "夺城", "R37": "复生",
    "R41": "联姻", "R42": "授勋", "R43": "众王之礼", "R44": "暴君",
    "R45": "传承", "R46": "三位魔王", "R47": "列王",
    "R51": "7的执着", "R52": "7的赠物", "R53": "7的引力",
    "R54": "7的解放", "R55": "7的挽歌", "R56": "7的膨胀",
    "R61": "扩军", "R62": "新兵训练", "R63": "入伍检查",
    "R64": "精英化", "R65": "兵源完备", "R66": "消耗战",
    "R71": "“变形”", "R72": "“汇聚”", "R73": "“集群”",
    "R74": "“壮大”", "R75": "“同化”", "R76": "“分支”",
    "R77": "“积累”", "R81": "花车游行", "R82": "绯色之形",
    "R83": "黑色幽默", "R84": "昭示赤诚", "R85": "昭示哀悼",
    "R86": "昭示规则", "R87": "昭示奔放", "R91": "容器扩张",
    "R92": "数值膨胀", "R93": "金块增殖", "R94": "永续支票",
    "R95": "裁军", "R96": "命结", "R98": "消费主义", "R99": "孤注一掷",
}

BOON_EFFECTS = {
    "R21": "结算时若手牌≥4张，为每张没有附术的手牌随机赋予1种附术；已有附术的跳过。",
    "R22": "点数上限-5；自己抽牌时，所有玩家本轮点数上限+2。",
    "R23": "获得时立刻永久获得额外点数+2；结算时手牌每有5张，本轮额外点数+2、获得2金块。",
    "R24": "自己抽牌时，向你的牌库洗入1张点数为3、带随机附术的临时牌。",
    "R25": "自己抽牌时，若新牌牌面已在手牌中，本轮额外点数+1；否则本轮点数上限+1。",
    "R26": "结算时若手牌达到上限（15张），本轮额外点数+10。",
    "R27": "自己抽牌时，若新牌是点数<5的数字牌，获得1金块；若≥5，该牌牌面永久-1。",
    "R31": "获得时及每次进入商店时：点数上限+2，并获得1张牌面为10、带随机附术的牌。",
    "R32": "点数上限+5；自己抽到数字牌时，当前点数+10。",
    "R33": "对决阶段开始时（每轮开始）获得9金块；自己抽牌时失去2金块，只从本轮这9金奖励中扣。",
    "R34": "点数上限+3；每轮开始时，将你牌库中最大的数字牌复制给所有其他玩家（并列随机；复制牌带复制属性）。",
    "R35": "点数上限+25；自己抽牌时，本轮点数上限-5。",
    "R36": "自己抽到数字牌且牌面≥8时，本轮点数上限+4。",
    "R37": "每轮1次：自己抽牌导致爆牌时，恢复1萝卜点、点数上限+2、获得3金块。",
    "R41": "结算时若手牌有≥2张肖像牌，本轮额外点数+3、获得3金块；否则将牌库随机1张牌变为随机肖像牌（优先非肖像牌）。",
    "R42": "每轮开始时，若牌库中只有肖像牌，每有1张，本轮额外点数+1；获得时由玩家选择删除2张非肖像牌（不足则全删）。",
    "R43": "结算时手牌每有1张肖像牌，获得2金块；获得时获得2张带随机附术的肖像牌。",
    "R44": "每轮1次：自己抽牌导致爆牌且超出点数上限≥9点时，本轮点数上限+10。",
    "R45": "自己抽牌时，若连续抽到肖像牌（至少两张），本轮额外点数+3；若新牌无附术，赋予该牌黄金。",
    "R46": "结算时若手牌恰好为J、Q、K各1张，将你的点数变为66，并恢复2萝卜点。",
    "R47": "自己抽牌时，若手牌中只有肖像牌（在裁军丢弃之前判定），本轮点数上限+3、获得1金块；每轮限3次。",
    "R51": "结算时若手牌中有7，赋予牌库随机1张牌附术·回溯；每次进入商店时，使牌库随机1张牌牌面变为7。",
    "R52": "结算时若手牌中有7，获得2金块；若有≥2张7，强制将手牌中所有7的附术改为黄金。",
    "R53": "获得时及每次进入商店时：你所有<7的数字牌牌面+1，所有>7的数字牌牌面-1。",
    "R54": "结算时若当前点数恰好为21，将其翻倍为42，额外获得3金块；判定不含额外点数。",
    "R55": "每轮1次：自己抽牌导致爆牌且点数≤24时，阻止爆牌、将点数设为21，并使牌库随机1张牌牌面变为7。",
    "R56": "结算时若手牌非空且全为7，获得2张带随机附术的牌面7；否则删除手牌中所有非7牌（永久，并立即扣除其已计入最终点数；不影响爆牌结果）。",
    "R61": "每当你获得1张卡牌，额外获得1张它的复制品（复制牌仍算获得，但不再触发扩军）；获得时立刻获得1张带附术·回溯的A。",
    "R62": "点数上限-4；每当你获得1张卡牌（含复制牌），有50%概率使点数上限+1。",
    "R63": "自己抽牌时若剩余牌堆≥12张：查看牌堆顶1张和随机2张，必须三选一作为本次抽牌；未选中的2张随机放回牌堆。",
    "R64": "获得时若牌库≥12张：由玩家选择删除3张牌，获得3张带随机附术的A。",
    "R65": "每轮开始时，你牌库每有5张牌，本轮点数上限+2。",
    "R66": "结算时，牌库中每有3张未抽出的牌，本轮额外点数+1。",
    "R71": "首次获得时选择一个花色；随机将牌库中1张牌变为该花色，并使点数上限+1；每次进入商店时重复该效果（即使牌库为空也+1）。",
    "R72": "获得时选择一个花色；每当你获得该花色的牌（含复制牌），点数上限+1，获得1金块。",
    "R73": "结算时若手牌非空且所有牌花色相同，本轮额外点数+6、获得4金块。",
    "R74": "获得时选择一个花色；每当你抽到该花色的牌，本轮点数上限+1，获得1金块。",
    "R75": "每轮开始时，若牌库非空且所有牌花色相同，本轮额外点数+8。",
    "R76": "获得时选择一个花色；每轮开始时，你牌库中每有2张该花色的牌，本轮点数上限+1、本轮额外点数+1。",
    "R77": "自己抽牌时，若连续抽到相同花色（至少两张，仅统计本轮），本轮额外点数+1、获得1金块。",
    "R81": "结算时手牌中每有1种花色，本轮额外点数+1；每次进入商店时，给牌库随机1张牌附术·多彩（尽量选择无附术牌）。",
    "R82": "自己抽到红桃或方片时，每满足一种花色条件，本轮点数上限+1。",
    "R83": "自己抽到黑桃或梅花时，每满足一种花色条件，本轮点数上限+1。",
    "R84": "自己抽到红桃时本轮额外点数+1；结算时若手牌有≥3张红桃牌，给牌库随机1张牌附术·多彩（尽量选择无附术牌）。",
    "R85": "自己抽到黑桃时本轮额外点数+1；结算时若手牌有≥3张黑桃牌，使牌库中随机2张数字牌牌面-1（不足2张能减多少减多少；牌面2会变为A）。",
    "R86": "自己抽到方片时本轮额外点数+1；结算时若手牌有≥3张方片牌，点数上限+1。",
    "R87": "自己抽到梅花时本轮额外点数+1；结算时若手牌有≥3张梅花牌，获得1张带附术·多彩的A。",
    "R91": "点数上限+4。",
    "R92": "获得时立刻永久获得额外点数+3，之后每轮不再清零。",
    "R93": "每次结算时获得3金块。",
    "R94": "获得时及每次进入商店时：给牌库随机1张牌附术·黄金（尽量选择无附术牌，否则随机替换附术）。",
    "R95": "手牌上限固定为3；抽入第4张牌时，按丢弃前手牌完成所有抽牌时效果后，丢弃最早抽到的牌并立即扣除其已计入的点数；该牌下轮回牌库。",
    "R96": "获得时立刻永久获得点数上限+3；每轮1次：自己抽牌导致爆牌时阻止爆牌，并将超出上限的部分变为当前点数。",
    "R98": "每次购买商品时（购买它自己这一笔不触发），有50%概率使额外点数+1；触发后立刻生效并整局永久累计。",
    "R99": "获得时立刻永久获得点数上限+6和额外点数+6；持有期间无法再获得金块（已有金块可正常使用）。",
}

BOON_INFO = {
    bid: {
        "id": bid,
        "name": BOON_NAMES[bid],
        "effect": BOON_EFFECTS[bid],
        "extra": bid in EXTRA_BOONS,
        "occupy": bid not in EXTRA_BOONS,
    }
    for bid in ALL_BOONS
}


# 普通祝福的六个图鉴类别。大牌组由“大牌组1”和“大牌组2”合并而成。
BOON_CATEGORIES: dict[str, tuple[str, ...]] = {
    "常规牌": ("R32", "R33", "R34", "R35", "R91", "R92", "R93", "R94"),
    "同花": ("R71", "R72", "R73", "R74", "R75", "R76", "R77"),
    "彩花": ("R81", "R82", "R83", "R84", "R85", "R86", "R87"),
    "777": ("R51", "R52", "R53", "R54", "R55", "R56"),
    "肖像牌": ("R41", "R42", "R43", "R44", "R45", "R46", "R47"),
    "大牌组": (
        "R21", "R22", "R23", "R24", "R25", "R26", "R27", "R31",
        "R36", "R37", "R61", "R62", "R63", "R64", "R65", "R66",
    ),
}
BOON_CATEGORY_BY_ID = {
    bid: category
    for category, members in BOON_CATEGORIES.items()
    for bid in members
}
BOON_CATEGORY_WEIGHT_TIERS: dict[str, tuple[float, ...]] = {
    "常规牌": (2.0, 1.5, 1.0, 0.75),
    "同花": (1.0, 2.0, 3.0),
    "彩花": (1.0, 2.0, 3.0),
    "777": (1.0, 2.0, 3.0),
    "肖像牌": (1.0, 2.0, 3.0),
    "大牌组": (1.0, 1.5, 2.0),
}


def boon_category_weight(category: str, owned_count: int) -> float:
    """某类别已拥有 N 张祝福时，该类别剩余祝福的抽取权重。"""
    tiers = BOON_CATEGORY_WEIGHT_TIERS.get(category)
    if not tiers:
        return 1.0
    return tiers[min(max(0, owned_count), len(tiers) - 1)]


def boon_offer_weights(
    owned_boons: Iterable[str], boon_ids: Iterable[str]
) -> dict[str, float]:
    """按已拥有的普通祝福类别，返回候选基础祝福的抽取权重。

    每个类别分别计数；同一类别只会按其已拥有数量取对应档位，不叠加。
    额外祝福没有图鉴类别，权重恒为 1。
    """
    owned_counts = Counter(
        BOON_CATEGORY_BY_ID[bid]
        for bid in owned_boons
        if bid in BOON_CATEGORY_BY_ID
    )
    weights: dict[str, float] = {}
    for bid in boon_ids:
        category = BOON_CATEGORY_BY_ID.get(bid)
        if category is None:
            weights[bid] = 1.0
        else:
            weights[bid] = boon_category_weight(category, owned_counts[category])
    return weights


def boon_price_info(
    boon_id: str, discount_available: bool, extra_count: int
) -> tuple[int, bool]:
    """返回（价格，是否享受折扣）。

    每轮第一次购买祝福享有折扣；但不占槽位的祝福只有第一个能享受
    额外祝福的 10→6 折扣，第二个额外祝福始终是原价 10。
    """
    extra = boon_id in EXTRA_BOONS
    discounted = bool(discount_available) and (not extra or extra_count == 0)
    if extra:
        return (6 if discounted else 10), discounted
    return (3 if discounted else 6), discounted


def boon_discount_available(
    discount_available: bool, base_count: int, extra_count: int
) -> bool:
    """当前是否还有任何可能生效的祝福折扣。"""
    return bool(discount_available) and (base_count < 4 or extra_count == 0)


PERMANENT_LIMIT_AT_ACQUIRE = {
    "R22": -5, "R32": 5, "R34": 3, "R35": 25,
    "R62": -4, "R91": 4, "R96": 3, "R99": 6,
}

PERMANENT_EXTRA_AT_ACQUIRE = {"R23": 2, "R92": 3, "R99": 6}

ADD_PACK_WEIGHTS = {
    "small": 1.0, "big": 1.0, "portrait": 1.0,
    "spade": 1.0, "heart": 1.0, "club": 1.0, "diamond": 1.0,
    "enhanced": 0.2,
}
ADD_PACK_NAMES = {
    "small": "小牌包", "big": "大牌包", "portrait": "肖像牌包",
    "spade": "黑桃牌包", "heart": "红桃牌包", "club": "梅花牌包",
    "diamond": "方块牌包", "enhanced": "附术牌包",
}
OP_PACK_WEIGHTS = {"random": 1.0, "change": 1.0, "enchant": 1.0}
OP_PACK_NAMES = {"random": "随机操作包", "change": "花色变化包", "enchant": "附术包"}

SUIT_OPS = ("to_spade", "to_heart", "to_club", "to_diamond")
ENCHANT_OPS = ("enchant_colorful", "enchant_gold", "enchant_recall", "enchant_kingdom")
OPERATIONS = ("to_A", "delete") + SUIT_OPS + ENCHANT_OPS + ("to_7",)
OPERATION_NAMES = {
    "to_A": "变为A", "delete": "删除",
    "to_spade": "变为黑桃", "to_heart": "变为红桃",
    "to_club": "变为梅花", "to_diamond": "变为方块",
    "enchant_colorful": "附上多彩", "enchant_gold": "附上黄金",
    "enchant_recall": "附上回溯", "enchant_kingdom": "附上王国",
    "to_7": "变为7点",
}

DRAW_TRIGGER_BOONS = (
    "R22", "R24", "R25", "R27", "R33", "R36", "R45", "R47",
    "R74", "R77", "R82", "R83", "R84", "R85", "R86", "R87",
)
SHOP_ENTRY_BOONS = ("R31", "R51", "R53", "R71", "R81", "R94")
ROUND_START_BOONS = ("R33", "R34", "R42", "R65", "R75", "R76")
SETTLEMENT_BOONS = (
    "R21", "R23", "R26", "R41", "R43", "R46", "R51", "R52",
    "R54", "R56", "R66", "R73", "R81", "R84", "R85", "R86",
    "R87", "R93",
)
BUST_BOONS_ORDER = ("R96", "R55", "R37", "R44")


@dataclass
class Card:
    rank: str
    suit: str
    enchant: str | None = None
    value_mod: int = 0
    temporary: bool = False
    uid: int = field(default_factory=lambda: next(BASE_CARD_UID))
    copied: bool = False

    def copy(self) -> "Card":
        return Card(
            self.rank, self.suit, self.enchant, self.value_mod, self.temporary,
            copied=self.copied,
        )


@dataclass
class ShopOffer:
    kind: str  # boon / add_pack / op_pack
    key: str
    locked: bool = False


@dataclass
class Player:
    index: int
    name: str
    is_human: bool
    ai_kind: str = "deepseek"
    carrots: int = 10
    gold: int = 3
    alive: bool = True
    deck: list[Card] = field(default_factory=list)
    boons: list[str] = field(default_factory=list)

    draw_pile: list[Card] = field(default_factory=list)
    hand: list[Card] = field(default_factory=list)
    points_base: int = 0
    ace_values: dict[int, int] = field(default_factory=dict)
    extra_points: int = 0
    permanent_extra: int = 0
    r33_credit: int = 0
    perm_limit_mod: int = 0
    round_limit_mod: int = 0

    stood: bool = False
    busted: bool = False
    used_bust: set[str] = field(default_factory=set)
    round_group_count: int = 0
    r47_count: int = 0
    last_draw_suit: str | None = None
    last_draw_suits: set[str] | None = None
    last_draw_portrait: bool = False

    suit_choices: dict[str, str] = field(default_factory=dict)

    shop_slots: list[ShopOffer | None] = field(default_factory=list)
    shop_active: bool = False
    shop_done: bool = False
    refresh_count: int = 0
    purchase_count: int = 0
    discount_available: bool = True

    eliminated_round: int | None = None
    elimination_seq: int | None = None

    def total_points(self) -> int:
        return self.points_base + sum(self.ace_values.values())

    def limit(self) -> int:
        return 21 + self.perm_limit_mod + self.round_limit_mod

    def final_score(self) -> int:
        return self.total_points() + self.extra_points

    def base_count(self) -> int:
        return sum(1 for b in self.boons if b in BASE_BOONS)

    def extra_count(self) -> int:
        return sum(1 for b in self.boons if b in EXTRA_BOONS)


class DecisionProvider:
    """界面需要实现的同步决策接口；只在 is_human 玩家身上调用。"""

    def choose_recall(self, player: Player, card: Card, game: "WitchGame") -> bool:
        return False

    def choose_view_card(self, player: Player, cards: list[Card], game: "WitchGame") -> int:
        return 0

    def choose_suit(self, player: Player, boon_id: str, game: "WitchGame") -> str:
        return "spade"

    def choose_add_pack_card(self, player: Player, cards: list[Card], game: "WitchGame") -> int | None:
        return 0 if cards else None

    def choose_operation(
        self, player: Player, cards: list[Card], options: list[str], game: "WitchGame"
    ) -> tuple[int | None, str | None]:
        return (0, options[0]) if cards and options else (None, None)

    def choose_delete_cards(
        self, player: Player, cards: list[Card], count: int, reason: str, game: "WitchGame"
    ) -> list[int]:
        return list(range(min(count, len(cards))))


# ---------------------------------------------------------------------------
# 卡牌辅助函数
# ---------------------------------------------------------------------------

def is_numeric(card: Card) -> bool:
    return card.rank in NUMERIC_RANKS


def is_portrait(card: Card) -> bool:
    return card.rank in PORTRAIT_RANKS


def card_effective_value(card: Card) -> int:
    """非 A 牌的有效点数。A 不在这里处理。"""
    if card.rank in NUMERIC_RANKS:
        return int(card.rank)
    if card.rank in PORTRAIT_RANKS:
        return 10
    raise ValueError("A 牌的数值由玩家手牌上下文决定")


def card_suits(card: Card) -> set[str]:
    return set(SUITS) if card.enchant == "colorful" else {card.suit}


def card_has_suit(card: Card, suit: str) -> bool:
    return suit in card_suits(card)


def is_seven(card: Card) -> bool:
    return is_numeric(card) and card_effective_value(card) == 7


def card_label(card: Card) -> str:
    base = SUIT_SYMBOLS[card.suit] + card.rank
    if card.enchant:
        base += f"[{ENCHANT_NAMES[card.enchant]}]"
    return base


def cards_label(cards: list[Card]) -> str:
    return " ".join(card_label(c) for c in cards) if cards else "（空）"


def weighted_choice(rng: random.Random, weights: dict[str, float]) -> str:
    keys = list(weights)
    total = sum(weights.values())
    roll = rng.random() * total
    acc = 0.0
    for key in keys:
        acc += weights[key]
        if roll < acc:
            return key
    return keys[-1]


class WitchGame:
    """四人对局引擎。"""

    def __init__(
        self,
        player_kinds: list[str] | None = None,
        *,
        seed: int | None = None,
        provider: DecisionProvider | None = None,
        record_replay: bool = False,
    ) -> None:
        if player_kinds is None:
            player_kinds = ["human", "deepseek", "deepseek", "deepseek"]
        normalized: list[str] = []
        for kind in player_kinds:
            kind = "deepseek" if kind == "ai" else kind
            if kind not in ("human", "deepseek", "gpt"):
                raise ValueError("必须恰好 4 名玩家，种类只能为 human、deepseek 或 gpt。")
            normalized.append(kind)
        if len(normalized) != 4:
            raise ValueError("必须恰好 4 名玩家，种类只能为 human、deepseek 或 gpt。")
        player_kinds = normalized

        self.rng = random.Random(seed)
        self.provider = provider
        self.players: list[Player] = []
        for i, kind in enumerate(player_kinds):
            is_human = kind == "human"
            if is_human:
                name = "玩家"
                ai_kind = "deepseek"
            else:
                name = f"{AI_MODEL_NAMES[kind]} {i + 1}"
                ai_kind = kind
            self.players.append(Player(index=i, name=name, is_human=is_human, ai_kind=ai_kind))
        self.human_index = next((i for i, p in enumerate(self.players) if p.is_human), None)

        self.phase = "setup"
        self.round_no = 0
        self.marker = 0
        self.turn_no = 0
        self.game_over = False
        self.winners: list[int] = []
        self.final_ranks: dict[int, int] = {}
        self.round_summary: dict | None = None
        self.log: list[str] = []
        self.elimination_counter = 0
        self.stock: dict[str, int] = {bid: 2 for bid in BASE_BOONS}
        self.record_replay = bool(record_replay)
        self.replay_frames: list[dict] = []
        self._replay_seq = 0
        self._deal_initial_decks()

    # ------------------------------------------------------------------
    # 初始化/对外状态
    # ------------------------------------------------------------------
    def _deal_initial_decks(self) -> None:
        cards = [Card(rank, suit) for suit in SUITS for rank in RANKS]
        self.rng.shuffle(cards)
        for i, p in enumerate(self.players):
            p.deck = cards[i * 10:(i + 1) * 10]

    def clone_for_ai(self) -> "WitchGame":
        """给 AI 做单次抽牌推演用的轻量克隆；不复刻回放、日志和界面 provider。"""
        from copy import copy as shallow_copy, deepcopy

        clone = shallow_copy(self)
        clone.rng = random.Random()
        clone.rng.setstate(self.rng.getstate())
        clone.players = deepcopy(self.players)
        clone.log = []
        clone.replay_frames = []
        clone.record_replay = False
        clone.provider = None
        clone.stock = dict(self.stock)
        clone._replay_seq = 0
        return clone

    def _log(self, text: str) -> None:
        self.log.append(text)

    @staticmethod
    def _replay_safe(value):
        """把状态值递归转成 JSON 可序列化的形式（不改动原对象）。"""
        if isinstance(value, dict):
            return {str(k): WitchGame._replay_safe(v) for k, v in value.items()}
        if isinstance(value, (set, frozenset)):
            return [WitchGame._replay_safe(v) for v in sorted(value, key=str)]
        if isinstance(value, (list, tuple)):
            return [WitchGame._replay_safe(v) for v in value]
        return value

    @staticmethod
    def _snapshot_card(card: Card) -> dict:
        return {
            "rank": card.rank,
            "suit": card.suit,
            "enchant": card.enchant,
            "value_mod": card.value_mod,
            "temporary": card.temporary,
            "uid": card.uid,
            "copied": card.copied,
        }

    def _snapshot_player(self, p: Player) -> dict:
        return {
            "index": p.index,
            "name": p.name,
            "is_human": p.is_human,
            "carrots": p.carrots,
            "gold": p.gold,
            "alive": p.alive,
            "boons": list(p.boons),
            "deck": [self._snapshot_card(c) for c in p.deck],
            "draw_pile": [self._snapshot_card(c) for c in p.draw_pile],
            "hand": [self._snapshot_card(c) for c in p.hand],
            "points_base": p.points_base,
            "ace_values": {str(uid): value for uid, value in p.ace_values.items()},
            "extra_points": p.extra_points,
            "permanent_extra": p.permanent_extra,
            "r33_credit": p.r33_credit,
            "perm_limit_mod": p.perm_limit_mod,
            "round_limit_mod": p.round_limit_mod,
            "total_points": p.total_points(),
            "limit": p.limit(),
            "final_score": p.final_score(),
            "stood": p.stood,
            "busted": p.busted,
            "used_bust": sorted(p.used_bust),
            "round_group_count": p.round_group_count,
            "r47_count": p.r47_count,
            "last_draw_suit": p.last_draw_suit,
            "last_draw_suits": sorted(p.last_draw_suits) if p.last_draw_suits is not None else None,
            "last_draw_portrait": p.last_draw_portrait,
            "suit_choices": dict(p.suit_choices),
            "shop_slots": [
                None if offer is None else {
                    "kind": offer.kind,
                    "key": offer.key,
                    "locked": offer.locked,
                }
                for offer in p.shop_slots
            ],
            "shop_active": p.shop_active,
            "shop_done": p.shop_done,
            "refresh_count": p.refresh_count,
            "purchase_count": p.purchase_count,
            "discount_available": p.discount_available,
            "eliminated_round": p.eliminated_round,
            "elimination_seq": p.elimination_seq,
            "base_count": p.base_count(),
            "extra_count": p.extra_count(),
        }

    def snapshot_state(self) -> dict:
        """返回可用于回放的完整对局状态（只含普通 dict/list/标量）。"""
        return {
            "phase": self.phase,
            "round_no": self.round_no,
            "marker": self.marker,
            "marker_name": self.players[self.marker].name if self.players else "",
            "turn_no": self.turn_no,
            "game_over": self.game_over,
            "winners": list(self.winners),
            "final_ranks": {str(k): v for k, v in self.final_ranks.items()},
            "human_index": self.human_index,
            "round_summary": self._replay_safe(self.round_summary),
            "stock": dict(self.stock),
            "players": [self._snapshot_player(p) for p in self.players],
        }

    def _replay_mark(
        self, kind: str, label: str, extra: dict | None = None,
    ) -> None:
        """在关键节点记录一帧；只有开启回放录制时才会占用内存。"""
        if not self.record_replay:
            return
        self._replay_seq += 1
        frame = {
            "seq": self._replay_seq,
            "kind": kind,
            "label": label,
            "log_len": len(self.log),
            "state": self.snapshot_state(),
        }
        if extra is not None:
            frame["extra"] = self._replay_safe(extra)
        self.replay_frames.append(frame)

    def alive_players(self) -> list[Player]:
        return [p for p in self.players if p.alive]

    def _ordered(self, players: list[Player] | None = None) -> list[Player]:
        pool = self.alive_players() if players is None else players
        wanted = {p.index for p in pool}
        out: list[Player] = []
        for offset in range(4):
            p = self.players[(self.marker + offset) % 4]
            if p.index in wanted:
                out.append(p)
        return out

    def _next_alive_after(self, index: int) -> int:
        for offset in range(1, 5):
            p = self.players[(index + offset) % 4]
            if p.alive:
                return p.index
        return index

    def _has(self, p: Player, bid: str) -> bool:
        return bid in p.boons

    def _ai_strategy(self, p: Player):
        from witch_ai import get_strategy

        return get_strategy(p.ai_kind)

    def _set_total(self, p: Player, value: int) -> None:
        p.points_base = value - sum(p.ace_values.values())

    def _optimize_aces(self, p: Player) -> None:
        ace_uids = [c.uid for c in p.hand if c.rank == "A"]
        if not ace_uids:
            p.ace_values.clear()
            return
        p.ace_values = {uid: p.ace_values.get(uid, 1) for uid in ace_uids}
        limit = p.limit()
        base = p.points_base
        n = len(ace_uids)
        if base + n > limit:
            k = 0
        else:
            k = min(n, (limit - base - n) // 10)
        for i, uid in enumerate(ace_uids):
            p.ace_values[uid] = 11 if i < k else 1

    def _change_limit(self, p: Player, delta: int, *, permanent: bool = False, reason: str = "") -> None:
        if permanent:
            p.perm_limit_mod += delta
        else:
            p.round_limit_mod += delta
        self._optimize_aces(p)
        if reason:
            self._log(f"{p.name} {reason}（上限 {delta:+d}）")

    def _add_gold(self, p: Player, amount: int, reason: str = "") -> int:
        if amount > 0 and self._has(p, "R99"):
            self._log(f"{p.name} 的「孤注一掷」阻止了金块获取（{reason or amount}）")
            return 0
        before = p.gold
        p.gold = max(0, p.gold + amount)
        if reason:
            self._log(f"{p.name} 金块{amount:+d}（{reason}）")
        return p.gold - before

    def _heal_carrot(self, p: Player, amount: int) -> None:
        if amount <= 0:
            return
        p.carrots = min(10, p.carrots + amount)

    def _static_extra(self, p: Player) -> int:
        return p.permanent_extra

    def _grant_permanent_extra(self, p: Player, amount: int, reason: str = "") -> None:
        if amount <= 0:
            return
        p.permanent_extra += amount
        p.extra_points += amount
        if reason:
            self._log(f"{p.name} 的「{reason}」永久额外点数 +{amount}")

    def _discard_oldest(self, p: Player) -> None:
        if not p.hand:
            return
        old = p.hand.pop(0)
        if old.rank == "A":
            p.ace_values.pop(old.uid, None)
        else:
            p.points_base -= card_effective_value(old)
        self._optimize_aces(p)
        self._log(f"{p.name} 因裁军弃掉 {card_label(old)}")

    def _delete_hand_card(self, p: Player, card: Card) -> None:
        """结算类效果永久删除一张手牌，并同步扣除它已经计入的点数。"""
        if card not in p.hand:
            return
        p.hand.remove(card)
        if card in p.deck:
            p.deck.remove(card)
        if card.rank == "A":
            # 不重新优化其余 A，只扣掉这张 A 当时按 1/11 计入的那个值。
            p.ace_values.pop(card.uid, None)
        else:
            p.points_base -= card_effective_value(card)
        self._log(f"{p.name} 永久删除了手牌 {card_label(card)}")

    # ------------------------------------------------------------------
    # 牌堆/卡牌增减
    # ------------------------------------------------------------------
    def _new_card(self, rank: str | None = None, suit: str | None = None, enchant: str | None = None) -> Card:
        return Card(
            rank if rank is not None else self.rng.choice(RANKS),
            suit if suit is not None else self.rng.choice(SUITS),
            enchant,
        )

    def _gain_card(
        self,
        p: Player,
        card: Card,
        *,
        trigger: bool = True,
        source: str = "",
        to_draw_pile: bool = False,
        copied: bool = False,
    ) -> None:
        # 一即为三的临时牌要洗入当前剩余牌堆，而不是进入整副牌库；
        # 但它与正常获得卡牌一样，会触发扩军/新兵训练/汇聚等效果。
        if copied:
            card.copied = True
        if to_draw_pile:
            p.draw_pile.insert(self.rng.randrange(len(p.draw_pile) + 1), card)
        else:
            p.deck.append(card)
        if source:
            self._log(f"{p.name} 获得卡牌 {card_label(card)}（{source}）")
        if trigger:
            self._trigger_gain_effects(p, card, to_draw_pile)

    def _trigger_gain_effects(self, p: Player, card: Card, to_draw_pile: bool) -> None:
        # 按已拥有祝福的获取顺序触发“获得卡牌”类效果。
        # 复制牌带有 copied 标记：仍算获得（可触发新兵训练、汇聚），但不再触发扩军。
        for bid in list(p.boons):
            if bid == "R61":
                if card.copied:
                    continue
                clone = card.copy()
                clone.copied = True
                if to_draw_pile:
                    p.draw_pile.insert(self.rng.randrange(len(p.draw_pile) + 1), clone)
                else:
                    p.deck.append(clone)
                self._log(f"{p.name} 的「扩军」追加了 {card_label(clone)} 的副本")
                self._trigger_gain_effects(p, clone, to_draw_pile)
            elif bid == "R62":
                if self.rng.random() < 0.5:
                    self._change_limit(p, 1, permanent=True, reason="「新兵训练」判定成功")
            elif bid == "R72":
                suit = p.suit_choices.get("R72")
                if suit and card_has_suit(card, suit):
                    self._change_limit(p, 1, permanent=True, reason="「汇聚」得到指定花色")
                    self._add_gold(p, 1, reason="「汇聚」")

    def _ensure_suit(self, p: Player, bid: str) -> str:
        if bid in p.suit_choices:
            return p.suit_choices[bid]
        if p.is_human and self.provider is not None:
            suit = self.provider.choose_suit(p, bid, self)
        else:
            suit = self._ai_choose_suit(p, bid)
        if suit not in SUITS:
            suit = self._ai_choose_suit(p, bid)
        p.suit_choices[bid] = suit
        self._log(f"{p.name} 为「{BOON_NAMES[bid]}」指定 {SUIT_NAMES[suit]}")
        return suit

    def _random_deck_card(self, p: Player, predicate=None) -> Card | None:
        pool = [c for c in p.deck if predicate is None or predicate(c)]
        return self.rng.choice(pool) if pool else None

    def _pick_card(self, cards: list[Card], *, prefer=None) -> Card | None:
        pool = list(cards)
        if not pool:
            return None
        if prefer is not None:
            preferred = [c for c in pool if prefer(c)]
            if preferred:
                pool = preferred
        return self.rng.choice(pool)

    def _pick_card_effective(self, cards: list[Card], predicate) -> Card | None:
        """只在效果确实会改变这张牌的候选中均匀随机。"""
        pool = [c for c in cards if predicate(c)]
        return self.rng.choice(pool) if pool else None

    def _enchant_target(self, cards: list[Card], enchant: str) -> Card | None:
        """赋予附术：优先未附术牌；若全有附术，再选附术不是目标附术的牌。"""
        empty = [c for c in cards if c.enchant is None]
        eligible = empty if empty else [c for c in cards if c.enchant != enchant]
        if not eligible:
            return None
        card = self.rng.choice(eligible)
        card.enchant = enchant
        return card

    def _shift_card_face(self, card: Card, delta: int) -> bool:
        """把数字牌改成新牌面点数；降到1时改为A。"""
        if card.rank not in NUMERIC_RANKS:
            return False
        value = int(card.rank) + delta
        if value == 1:
            card.rank = "A"
        elif 2 <= value <= 10:
            card.rank = str(value)
        else:
            return False
        card.value_mod = 0
        return True

    def _set_rank_seven(self, card: Card) -> None:
        card.rank = "7"
        card.value_mod = 0

    def _add_enchant_to_random(self, p: Player, enchant: str) -> Card | None:
        card = self._random_deck_card(p)
        if card is None:
            return None
        card.enchant = enchant
        return card

    def _add_card_ten_points(self, p: Player, source: str) -> None:
        card = Card("10", self.rng.choice(SUITS), self.rng.choice(ENCHANTS))
        self._gain_card(p, card, trigger=True, source=source)

    def _gain_recall_ace(self, p: Player, source: str) -> None:
        self._gain_card(p, Card("A", self.rng.choice(SUITS), "recall"), trigger=True, source=source)

    def _gain_portrait(self, p: Player, source: str) -> None:
        self._gain_card(
            p,
            Card(self.rng.choice(PORTRAIT_RANKS), self.rng.choice(SUITS), self.rng.choice(ENCHANTS)),
            trigger=True, source=source,
        )

    def _gain_enchanted_ace(self, p: Player, source: str) -> None:
        self._gain_card(p, Card("A", self.rng.choice(SUITS), self.rng.choice(ENCHANTS)), trigger=True, source=source)

    # ------------------------------------------------------------------
    # 祝福获得与阶段触发
    # ------------------------------------------------------------------
    def _acquire_boon(self, p: Player, bid: str) -> None:
        if bid in p.boons:
            return
        p.boons.append(bid)
        self._log(f"{p.name} 获得祝福 {BOON_NAMES[bid]}")
        extra = PERMANENT_EXTRA_AT_ACQUIRE.get(bid)
        if extra:
            self._grant_permanent_extra(p, extra, BOON_NAMES[bid])
        delta = PERMANENT_LIMIT_AT_ACQUIRE.get(bid)
        if delta:
            self._change_limit(p, delta, permanent=True)
        if bid in ("R71", "R72", "R74", "R76"):
            self._ensure_suit(p, bid)

        if bid == "R31":
            self._change_limit(p, 2, permanent=True)
            self._add_card_ten_points(p, "食腐者")
        elif bid == "R42":
            non_portraits = [c for c in p.deck if not is_portrait(c)]
            for card in self._ask_delete_cards(p, non_portraits, 2, "授勋"):
                if card in p.deck:
                    p.deck.remove(card)
                    self._log(f"{p.name} 的「授勋」移除了 {card_label(card)}")
        elif bid == "R43":
            for _ in range(2):
                self._gain_portrait(p, "众王之礼")
        elif bid == "R53":
            self._adjust_sevens_deck(p)
        elif bid == "R61":
            self._gain_recall_ace(p, "扩军")
        elif bid == "R64":
            if len(p.deck) >= 12:
                to_remove = self._ask_delete_cards(p, list(p.deck), 3, "精英化")
                for card in to_remove:
                    if card in p.deck:
                        p.deck.remove(card)
                        self._log(f"{p.name} 的「精英化」移除了 {card_label(card)}")
                for _ in range(3):
                    self._gain_enchanted_ace(p, "精英化")
            else:
                self._log(f"{p.name} 的「精英化」因牌库不足 12 张未触发")
        elif bid == "R71":
            suit = self._ensure_suit(p, "R71")
            card = self._pick_card_effective(
                p.deck, lambda c: c.suit != suit and c.enchant != "colorful"
            )
            if card is not None:
                card.suit = suit
                self._log(f"{p.name} 的「变形」把 {card_label(card)} 改为 {SUIT_NAMES[suit]}")
            self._change_limit(p, 1, permanent=True)
        elif bid == "R94":
            card = self._enchant_target(p.deck, "gold")
            if card is not None:
                self._log(f"{p.name} 的「永续支票」给 {card_label(card)} 附上黄金")

    def _shop_entry_triggers(self, p: Player) -> None:
        for bid in list(p.boons):
            if bid == "R31":
                self._change_limit(p, 2, permanent=True, reason="食腐者进店")
                self._add_card_ten_points(p, "食腐者")
            elif bid == "R51":
                card = self._pick_card_effective(p.deck, lambda c: c.rank != "7")
                if card is not None:
                    self._set_rank_seven(card)
                    self._log(f"{p.name} 的「7的执着」把 {card_label(card)} 改为 7 点")
            elif bid == "R53":
                self._adjust_sevens_deck(p)
            elif bid == "R71":
                suit = self._ensure_suit(p, "R71")
                card = self._pick_card_effective(
                    p.deck, lambda c: c.suit != suit and c.enchant != "colorful"
                )
                if card is not None:
                    card.suit = suit
                    self._log(f"{p.name} 的「变形」把 {card_label(card)} 改为 {SUIT_NAMES[suit]}")
                self._change_limit(p, 1, permanent=True, reason="变形")
            elif bid == "R81":
                card = self._enchant_target(p.deck, "colorful")
                if card is not None:
                    self._log(f"{p.name} 的「花车游行」给 {card_label(card)} 附上多彩")
            elif bid == "R94":
                card = self._enchant_target(p.deck, "gold")
                if card is not None:
                    self._log(f"{p.name} 的「永续支票」给 {card_label(card)} 附上黄金")

    def _round_start_triggers(self, p: Player) -> None:
        for bid in list(p.boons):
            if bid == "R33":
                added = self._add_gold(p, 9, reason="不义之财·轮开始")
                p.r33_credit += max(0, added)
            elif bid == "R34":
                numerics = [c for c in p.deck if is_numeric(c)]
                if numerics:
                    best_value = max(card_effective_value(c) for c in numerics)
                    best = [c for c in numerics if card_effective_value(c) == best_value]
                    chosen = self.rng.choice(best)
                    for q in self.players:
                        if q is not p and q.alive:
                            self._gain_card(q, chosen.copy(), trigger=True, copied=True, source="玫瑰回应")
                    self._log(f"{p.name} 的「玫瑰回应」复制 {card_label(chosen)} 给所有对手")
            elif bid == "R42":
                if p.deck and all(is_portrait(c) for c in p.deck):
                    p.extra_points += len(p.deck)
                    self._log(f"{p.name} 的「授勋」让本轮额外点数 +{len(p.deck)}")
            elif bid == "R65":
                groups = len(p.deck) // 5
                if groups:
                    self._change_limit(p, groups * 2, reason="兵源完备")
            elif bid == "R75":
                if p.deck and self._all_same_suit(p.deck):
                    p.extra_points += 8
                    self._log(f"{p.name} 的「同化」让本轮额外点数 +8")
            elif bid == "R76":
                suit = p.suit_choices.get("R76")
                if suit:
                    cnt = sum(1 for c in p.deck if card_has_suit(c, suit))
                    groups = cnt // 2
                    if groups:
                        self._change_limit(p, groups, reason="分支")
                        p.extra_points += groups
                        self._log(f"{p.name} 的「分支」让本轮额外点数 +{groups}")

    def _settlement_triggers(self, p: Player) -> None:
        # 同一结算时点的祝福条件都按进入结算前的手牌/牌堆/点数判定；
        # 祝福效果仍按获得顺序依次写入当前状态。
        hand0 = list(p.hand)
        hand_len0 = len(hand0)
        portrait0 = sum(1 for c in hand0 if is_portrait(c))
        sevens0 = [c for c in hand0 if is_seven(c)]
        ranks0 = sorted(c.rank for c in hand0)
        total0 = p.total_points()
        draw_len0 = len(p.draw_pile)
        same_suit0 = bool(hand0) and self._all_same_suit(hand0)
        distinct0 = self._max_distinct_suits(hand0)
        heart0 = sum(1 for c in hand0 if card_has_suit(c, "heart"))
        spade0 = sum(1 for c in hand0 if card_has_suit(c, "spade"))
        diamond0 = sum(1 for c in hand0 if card_has_suit(c, "diamond"))
        club0 = sum(1 for c in hand0 if card_has_suit(c, "club"))
        unenchanted_uids0 = {c.uid for c in hand0 if c.enchant is None}

        for bid in list(p.boons):
            if bid == "R21":
                if hand_len0 >= 4:
                    for card in p.hand:
                        if card.uid in unenchanted_uids0:
                            card.enchant = self.rng.choice(ENCHANTS)
                            self._log(f"{p.name} 的「众魂」让 {card_label(card)} 获得附术")
            elif bid == "R23":
                groups = hand_len0 // 5
                if groups:
                    p.extra_points += groups * 2
                    self._add_gold(p, groups * 2, reason="簇拥·结算")
            elif bid == "R26":
                if hand_len0 >= 15:
                    p.extra_points += 10
                    self._log(f"{p.name} 的「末位之金」让本轮额外点数 +10")
            elif bid == "R41":
                if portrait0 >= 2:
                    p.extra_points += 3
                    self._add_gold(p, 3, reason="联姻")
                    self._log(f"{p.name} 的「联姻」成功，本轮额外点数 +3")
                else:
                    card = self._pick_card(p.draw_pile, prefer=lambda c: not is_portrait(c))
                    if card is not None:
                        card.rank = self.rng.choice(PORTRAIT_RANKS)
                        card.value_mod = 0
                        self._log(f"{p.name} 的「联姻」把 {card_label(card)} 改为肖像牌")
            elif bid == "R43":
                if portrait0:
                    self._add_gold(p, portrait0 * 2, reason="众王之礼")
            elif bid == "R46":
                if len(hand0) == 3 and ranks0 == ["J", "K", "Q"]:
                    self._set_total(p, 66)
                    self._heal_carrot(p, 2)
                    self._log(f"{p.name} 的「三位魔王」把当前点数改为 66，恢复 2 萝卜点")
            elif bid == "R51":
                if sevens0:
                    card = self._enchant_target(p.draw_pile, "recall")
                    if card is not None:
                        card.enchant = "recall"
                        self._log(f"{p.name} 的「7的执着」给 {card_label(card)} 附上回溯")
            elif bid == "R52":
                if sevens0:
                    self._add_gold(p, 2, reason="7的赠物")
                if len(sevens0) >= 2:
                    for card in sevens0:
                        card.enchant = "gold"
                    self._log(f"{p.name} 的「7的赠物」让手中的 7 都附上黄金")
            elif bid == "R54":
                if total0 == 21:
                    self._set_total(p, 42)
                    self._add_gold(p, 3, reason="7的解放")
                    self._log(f"{p.name} 的「7的解放」把点数变为 42")
            elif bid == "R56":
                if hand0 and all(is_seven(c) for c in hand0):
                    for _ in range(2):
                        self._gain_card(
                            p,
                            Card("7", self.rng.choice(SUITS), self.rng.choice(ENCHANTS)),
                            trigger=True, source="7的膨胀",
                        )
                else:
                    for card in list(hand0):
                        if not is_seven(card):
                            self._delete_hand_card(p, card)
            elif bid == "R66":
                groups = draw_len0 // 3
                if groups:
                    p.extra_points += groups
                    self._log(f"{p.name} 的「消耗战」让本轮额外点数 +{groups}")
            elif bid == "R73":
                if same_suit0:
                    p.extra_points += 6
                    self._add_gold(p, 4, reason="集群")
            elif bid == "R81":
                if distinct0:
                    p.extra_points += distinct0
                    self._log(f"{p.name} 的「花车游行」让本轮额外点数 +{distinct0}")
            elif bid == "R84":
                if heart0 >= 3:
                    card = self._enchant_target(p.draw_pile, "colorful")
                    if card is not None:
                        self._log(f"{p.name} 的「昭示赤诚」给 {card_label(card)} 附上多彩")
            elif bid == "R85":
                if spade0 >= 3:
                    numerics = [c for c in p.draw_pile if is_numeric(c)]
                    for card in self.rng.sample(numerics, min(2, len(numerics))):
                        self._shift_card_face(card, -1)
                        self._log(f"{p.name} 的「昭示哀悼」让 {card_label(card)} 点数 -1")
            elif bid == "R86":
                if diamond0 >= 3:
                    self._change_limit(p, 1, permanent=True, reason="昭示规则")
            elif bid == "R87":
                if club0 >= 3:
                    self._gain_card(p, Card("A", self.rng.choice(SUITS), "colorful"), trigger=True, source="昭示奔放")
            elif bid == "R93":
                self._add_gold(p, 3, reason="金块增殖")

    def _adjust_sevens_deck(self, p: Player) -> None:
        changed = 0
        for card in p.deck:
            if not is_numeric(card):
                continue
            val = int(card.rank)
            if val < 7:
                if self._shift_card_face(card, 1):
                    changed += 1
            elif val > 7:
                if self._shift_card_face(card, -1):
                    changed += 1
        if changed:
            self._log(f"{p.name} 的 7 系列祝福调整了 {changed} 张数字牌的点数")

    @staticmethod
    def _card_sort_value(card: Card) -> int:
        if card.rank == "A":
            return 1
        if card.rank in NUMERIC_RANKS:
            return card_effective_value(card)
        return 10

    @staticmethod
    def _all_same_suit(cards: list[Card]) -> bool:
        if not cards:
            return False
        non_wild = {c.suit for c in cards if c.enchant != "colorful"}
        wild = sum(1 for c in cards if c.enchant == "colorful")
        if not non_wild:
            return wild > 0
        return len(non_wild) == 1

    @staticmethod
    def _max_distinct_suits(cards: list[Card]) -> int:
        non_wild = {c.suit for c in cards if c.enchant != "colorful"}
        wild = sum(1 for c in cards if c.enchant == "colorful")
        return min(4, len(non_wild) + wild)

    # ------------------------------------------------------------------
    # 商店生成和购买
    # ------------------------------------------------------------------
    def _count_base(self, p: Player) -> int:
        return p.base_count()

    def _count_extra(self, p: Player) -> int:
        return p.extra_count()

    def offer_price(self, p: Player, offer: ShopOffer) -> int:
        if offer.kind == "boon":
            return boon_price_info(offer.key, p.discount_available, p.extra_count())[0]
        if offer.kind == "add_pack":
            return 1
        return 2

    def offer_title(self, offer: ShopOffer) -> str:
        if offer.kind == "boon":
            return BOON_NAMES[offer.key]
        if offer.kind == "add_pack":
            return ADD_PACK_NAMES[offer.key]
        return OP_PACK_NAMES[offer.key]

    def offer_detail(self, offer: ShopOffer) -> str:
        if offer.kind == "boon":
            return BOON_EFFECTS[offer.key]
        if offer.kind == "add_pack":
            return "1金：展示3张，选1张加入牌库（可放弃）"
        return "2金：从你的全部牌中随机查看7张互不重复的牌，选牌与操作（可放弃）"

    def _reserve_offer(self, offer: ShopOffer) -> None:
        if offer.kind == "boon" and offer.key in BASE_BOONS:
            self.stock[offer.key] -= 1

    def _release_offer(self, offer: ShopOffer) -> None:
        if offer.kind == "boon" and offer.key in BASE_BOONS:
            self.stock[offer.key] += 1

    def _eligible_boons(self, p: Player, *, extra: bool, excluded: set[str]) -> list[str]:
        if extra:
            pool = [b for b in EXTRA_BOONS if b not in p.boons and b not in excluded]
            if p.base_count() < 4 or p.extra_count() >= 2:
                return []
            return pool
        pool = [b for b in BASE_BOONS if b not in p.boons and b not in excluded and self.stock.get(b, 0) > 0]
        return pool

    def _make_fresh_boon_offer(self, p: Player, bid: str) -> ShopOffer | None:
        if bid in EXTRA_BOONS:
            if p.base_count() < 4 or p.extra_count() >= 2 or bid in p.boons:
                return None
        else:
            if p.base_count() >= 4 or bid in p.boons or self.stock.get(bid, 0) <= 0:
                return None
        offer = ShopOffer("boon", bid)
        self._reserve_offer(offer)
        return offer

    def _make_fresh_pack(self, category: str) -> ShopOffer:
        if category == "add":
            return ShopOffer("add_pack", weighted_choice(self.rng, ADD_PACK_WEIGHTS))
        return ShopOffer("op_pack", weighted_choice(self.rng, OP_PACK_WEIGHTS))

    def _generate_offers(self, p: Player) -> None:
        """按当前锁定保留并重新生成一名玩家的商店。"""
        old_slots = list(p.shop_slots) if p.shop_slots else []
        # 返回所有未锁定商品的库存（旧锁定商品保留）。
        for i, offer in enumerate(old_slots):
            if offer is not None and not offer.locked:
                self._release_offer(offer)
                old_slots[i] = None
        prev_locked = {i: o for i, o in enumerate(old_slots) if o is not None and o.locked}
        # 清掉旧的非锁定槽，但保留锁定的槽。
        p.shop_slots = [None] * max(len(old_slots), 1)

        slot_count = 3 if self.round_no == 2 else 5
        locked = {i: o for i, o in enumerate(old_slots) if i < slot_count and o is not None and o.locked}

        base_count = p.base_count()
        extra_count = p.extra_count()
        locked_extra = any(o.kind == "boon" and o.key in EXTRA_BOONS for o in locked.values())
        if self.round_no == 2:
            target = ["base", "base", "base"]
        elif base_count < 4:
            target = ["base", "base", "base", "add", "op"]
        elif extra_count < 2:
            if locked_extra:
                target = ["add", "add", "add", "op", "extra"]
            elif self.rng.random() < 2 / 3:
                target = ["add", "add", "add", "op", "op"]
            else:
                target = ["add", "add", "add", "op", "extra"]
        else:
            target = ["add", "add", "add", "op", "op"]

        target_counts = Counter(target)
        locked_cats = Counter()
        excluded_boons: set[str] = set()
        for offer in locked.values():
            if offer.kind == "boon":
                locked_cats["extra" if offer.key in EXTRA_BOONS else "base"] += 1
                excluded_boons.add(offer.key)
            elif offer.kind == "add_pack":
                locked_cats["add"] += 1
            else:
                locked_cats["op"] += 1

        # 需要新生成的分类（锁定商品计入布局）。
        needs: list[str] = []
        for cat, count in target_counts.items():
            need = max(0, count - locked_cats.get(cat, 0))
            needs.extend([cat] * need)

        slot_count = len(target)
        free_indices = [i for i in range(slot_count) if i not in locked]
        # 如果锁定数超过目标导致需要数量少于空位，用卡包补齐；超出则丢弃额外需求。
        if len(needs) < len(free_indices):
            for i in range(len(needs), len(free_indices)):
                needs.append("add" if self.rng.random() < 0.5 else "op")
        needs = needs[:len(free_indices)]

        slots: list[ShopOffer | None] = [None] * slot_count
        for i, offer in locked.items():
            slots[i] = offer

        cursor = 0
        for cat in needs:
            new_offer: ShopOffer | None = None
            if cat == "base":
                pool = self._eligible_boons(p, extra=False, excluded=excluded_boons)
                if pool:
                    weights = boon_offer_weights(p.boons, pool)
                    new_offer = self._make_fresh_boon_offer(
                        p, weighted_choice(self.rng, weights)
                    )
                    if new_offer is not None:
                        excluded_boons.add(new_offer.key)
                if new_offer is None:
                    new_offer = self._make_fresh_pack("add")
            elif cat == "extra":
                pool = self._eligible_boons(p, extra=True, excluded=excluded_boons)
                if pool:
                    new_offer = self._make_fresh_boon_offer(p, self.rng.choice(pool))
                    if new_offer is not None:
                        excluded_boons.add(new_offer.key)
                if new_offer is None:
                    new_offer = self._make_fresh_pack("add")
            elif cat == "add":
                new_offer = self._make_fresh_pack("add")
            else:
                new_offer = self._make_fresh_pack("op")
            if cursor < len(free_indices):
                slots[free_indices[cursor]] = new_offer
                cursor += 1
        p.shop_slots = slots

    def _open_shops(self) -> None:
        for p in self._ordered():
            p.shop_active = True
            p.shop_done = False
            p.refresh_count = 0
            p.purchase_count = 0
            p.discount_available = True
        for p in self._ordered():
            if not p.alive:
                continue
            self._generate_offers(p)
        # 进店类祝福（在商品生成之后触发，库存和祝福池不受影响）。
        for p in self._ordered():
            if p.alive:
                self._shop_entry_triggers(p)

    def refresh_cost(self, p: Player) -> int:
        return min(p.refresh_count, 3) if p.refresh_count > 0 else 0

    def _validate_purchase(self, p: Player, offer: ShopOffer, price: int) -> bool:
        if p.purchase_count >= 15:
            return False
        if p.gold < price:
            return False
        if offer.kind == "boon":
            if offer.key in p.boons:
                return False
            if offer.key in EXTRA_BOONS:
                if p.base_count() < 4 or p.extra_count() >= 2:
                    return False
            elif p.base_count() >= 4:
                return False
        return True

    def _trigger_consumerism(self, p: Player) -> None:
        if self._has(p, "R98") and self.rng.random() < 0.5:
            self._grant_permanent_extra(p, 1, "消费主义")

    def buy_offer(self, pidx: int, slot_idx: int) -> bool:
        if self.phase != "shop":
            return False
        p = self.players[pidx]
        if not p.alive or p.shop_done or not p.shop_active:
            return False
        if slot_idx < 0 or slot_idx >= len(p.shop_slots):
            return False
        offer = p.shop_slots[slot_idx]
        if offer is None:
            return False
        price = self.offer_price(p, offer)
        if not self._validate_purchase(p, offer, price):
            self._log(f"{p.name} 无法购买 {self.offer_title(offer)}（金块不足或已达限制）")
            return False

        p.gold -= price
        p.purchase_count += 1
        p.shop_slots[slot_idx] = None
        self._log(f"{p.name} 花费 {price} 金购买 {self.offer_title(offer)}")

        had_consumerism = self._has(p, "R98")
        if had_consumerism:
            self._trigger_consumerism(p)
        pack_info = None
        if offer.kind == "boon":
            p.discount_available = False
            self._acquire_boon(p, offer.key)
        elif offer.kind == "add_pack":
            pack_info = self._buy_add_pack(p, offer.key)
        else:
            pack_info = self._buy_op_pack(p, offer.key)
        extra = {"pack": pack_info} if pack_info is not None else None
        self._replay_mark(
            "shop_buy",
            f"{p.name} 花费 {price} 金购买 {self.offer_title(offer)}",
            extra=extra,
        )
        return True

    def refresh_shop(self, pidx: int) -> bool:
        if self.phase != "shop":
            return False
        p = self.players[pidx]
        if not p.alive or p.shop_done or not p.shop_active:
            return False
        cost = self.refresh_cost(p)
        if p.gold < cost:
            self._log(f"{p.name} 金块不足，无法刷新商店（需要 {cost}）")
            return False
        p.gold -= cost
        p.refresh_count += 1
        # 返回所有未锁定商品库存，保留锁定商品后重新生成。
        for i, offer in enumerate(p.shop_slots):
            if offer is not None and not offer.locked:
                self._release_offer(offer)
                p.shop_slots[i] = None
        self._generate_offers(p)
        self._log(f"{p.name} 刷新商店（花费 {cost} 金）")
        self._replay_mark("shop_refresh", f"{p.name} 刷新商店（花费 {cost} 金）")
        return True

    def toggle_lock(self, pidx: int, slot_idx: int) -> bool:
        if self.phase != "shop":
            return False
        p = self.players[pidx]
        if not p.alive or not p.shop_active or slot_idx < 0 or slot_idx >= len(p.shop_slots):
            return False
        offer = p.shop_slots[slot_idx]
        if offer is None:
            return False
        offer.locked = not offer.locked
        self._log(f"{p.name} {'锁定' if offer.locked else '解锁'} {self.offer_title(offer)}")
        self._replay_mark(
            "shop_lock",
            f"{p.name} {'锁定' if offer.locked else '解锁'} {self.offer_title(offer)}",
        )
        return offer.locked

    def _close_shop(self, p: Player) -> None:
        for i, offer in enumerate(p.shop_slots):
            if offer is None:
                continue
            if offer.locked:
                continue
            self._release_offer(offer)
            p.shop_slots[i] = None
        p.shop_active = False
        p.shop_done = True

    def _clear_player_offers(self, p: Player) -> None:
        for i, offer in enumerate(p.shop_slots):
            if offer is not None:
                self._release_offer(offer)
                p.shop_slots[i] = None
        p.shop_active = False
        p.shop_done = True

    def _ai_play_shop(self, p: Player) -> None:
        self._ai_strategy(p).play_shop(self, p)

    def complete_shop_phase(self) -> None:
        if self.phase != "shop":
            return
        # 人类玩家的商店已经由界面操作；此时关闭它（保留锁定）。
        for p in self._ordered():
            if not p.alive:
                continue
            if p.is_human:
                self._close_shop(p)
                self._replay_mark("shop_close", f"{p.name} 结束商店")
            else:
                self._replay_mark("shop_start", f"{p.name} 开始商店")
                self._ai_play_shop(p)
                self._close_shop(p)
                self._replay_mark("shop_close", f"{p.name} 结束商店")
        for p in self._ordered():
            if p.alive:
                self._round_start_triggers(p)
        for p in self.alive_players():
            p.draw_pile = list(p.deck)
            self.rng.shuffle(p.draw_pile)
        self.phase = "duel"
        self.turn_no = 0
        self._replay_mark(
            "duel_start",
            f"第 {self.round_no} 轮 · 对决开始（起始标识：{self.players[self.marker].name}）",
        )
        self._auto_first_draw()

    # ------------------------------------------------------------------
    # 卡包/操作包
    # ------------------------------------------------------------------
    def _make_add_pack_cards(self, pack_type: str) -> list[Card]:
        # 加牌包不是从玩家牌库里抽，而是从标准 52 张牌池中生成 3 张
        # 符合条件的互不重复的牌。附术牌包另外给这 3 张牌各随机赋予附术。
        if pack_type == "small":
            ranks = ("2", "3", "4", "5", "6")
        elif pack_type == "big":
            ranks = ("7", "8", "9", "10")
        elif pack_type == "portrait":
            ranks = PORTRAIT_RANKS
        elif pack_type in SUITS:
            ranks = RANKS
        else:
            ranks = RANKS
        if pack_type in SUITS:
            pool = [Card(rank, pack_type) for rank in ranks]
        else:
            pool = [Card(rank, suit) for rank in ranks for suit in SUITS]
        cards = self.rng.sample(pool, 3)
        if pack_type == "enhanced":
            for card in cards:
                card.enchant = self.rng.choice(ENCHANTS)
        return cards

    def _buy_add_pack(self, p: Player, pack_type: str) -> dict:
        cards = self._make_add_pack_cards(pack_type)
        tracking = self.record_replay
        card_labels = [card_label(c) for c in cards]
        card_snapshots = [self._snapshot_card(c) for c in cards] if tracking else []
        if p.is_human and self.provider is not None:
            choice = self.provider.choose_add_pack_card(p, cards, self)
        else:
            choice = self._ai_choose_add_pack_card(p, cards)
        chosen_index = None
        chosen_snapshot = None
        chosen_label = None
        if choice is not None and 0 <= choice < len(cards):
            chosen_index = int(choice)
            chosen = cards[chosen_index]
            chosen_snapshot = self._snapshot_card(chosen) if tracking else None
            chosen_label = card_labels[chosen_index]
            self._log(f"{p.name} 从{ADD_PACK_NAMES[pack_type]}选择了 {chosen_label}")
            self._gain_card(p, chosen, trigger=True, source=ADD_PACK_NAMES[pack_type])
        else:
            self._log(f"{p.name} 放弃了{ADD_PACK_NAMES[pack_type]}的选牌")
        result_text = (
            f"选择第 {chosen_index + 1} 张：{chosen_label}"
            if chosen_label is not None else "放弃选牌"
        )
        return {
            "kind": "add_pack",
            "pack_key": pack_type,
            "pack_name": ADD_PACK_NAMES[pack_type],
            "player_index": p.index,
            "player_name": p.name,
            "cards": card_snapshots,
            "card_labels": card_labels,
            "card_options": [
                f"{i + 1}. {label}" for i, label in enumerate(card_labels)
            ],
            "operation_options": [],
            "selected_card_index": chosen_index,
            "selected_card": chosen_snapshot,
            "selected_card_label": chosen_label,
            "selected_operation": None,
            "selected_operation_label": None,
            "result_text": result_text,
        }

    def _sample_operation_cards(self, p: Player) -> list[Card]:
        if len(p.deck) < 7:
            return list(p.deck)
        return self.rng.sample(p.deck, 7)

    def _operation_options(self, pack_type: str) -> list[str]:
        if pack_type == "change":
            return list(SUIT_OPS)
        if pack_type == "enchant":
            return list(ENCHANT_OPS)
        return self.rng.sample(OPERATIONS, 4)

    def _apply_operation(self, p: Player, card: Card, op: str) -> None:
        if op == "delete":
            if card in p.deck:
                p.deck.remove(card)
                self._log(f"{p.name} 删除了 {card_label(card)}")
            return
        if op == "to_A":
            card.rank = "A"
            card.value_mod = 0
        elif op == "to_7":
            self._set_rank_seven(card)
        elif op.startswith("to_"):
            suit = op[3:]
            if suit in SUITS:
                card.suit = suit
        elif op.startswith("enchant_"):
            enchant = op.split("_", 1)[1]
            if enchant in ENCHANTS:
                card.enchant = enchant
        self._log(f"{p.name} 对 {card_label(card)} 使用了 {OPERATION_NAMES.get(op, op)}")

    def _buy_op_pack(self, p: Player, pack_type: str) -> dict:
        cards = self._sample_operation_cards(p)
        options = self._operation_options(pack_type)
        tracking = self.record_replay
        card_labels = [card_label(c) for c in cards]
        card_snapshots = [self._snapshot_card(c) for c in cards] if tracking else []
        operation_options = [OPERATION_NAMES.get(op, op) for op in options]
        if p.is_human and self.provider is not None:
            choice = self.provider.choose_operation(p, cards, options, self)
        else:
            choice = self._ai_choose_operation(p, cards, options)
        selected_index = None
        selected_snapshot = None
        selected_label = None
        selected_operation = None
        selected_operation_label = None
        result_text = f"放弃{OP_PACK_NAMES[pack_type]}"
        if not cards or choice == (None, None):
            self._log(f"{p.name} 放弃了{OP_PACK_NAMES[pack_type]}")
        else:
            card_idx, op = choice
            if (
                card_idx is None
                or op is None
                or card_idx < 0
                or card_idx >= len(cards)
                or op not in options
            ):
                self._log(f"{p.name} 的{OP_PACK_NAMES[pack_type]}选择无效，已放弃")
            else:
                selected_index = int(card_idx)
                selected_operation = op
                selected_operation_label = OPERATION_NAMES.get(op, op)
                selected_label = card_labels[selected_index]
                selected_snapshot = (
                    self._snapshot_card(cards[selected_index]) if tracking else None
                )
                self._apply_operation(p, cards[selected_index], op)
                result_text = (
                    f"选择第 {selected_index + 1} 张 {selected_label}，"
                    f"操作：{selected_operation_label}"
                )
        return {
            "kind": "op_pack",
            "pack_key": pack_type,
            "pack_name": OP_PACK_NAMES[pack_type],
            "player_index": p.index,
            "player_name": p.name,
            "cards": card_snapshots,
            "card_labels": card_labels,
            "card_options": [
                f"{i + 1}. {label}" for i, label in enumerate(card_labels)
            ],
            "operation_options": operation_options,
            "selected_card_index": selected_index,
            "selected_card": selected_snapshot,
            "selected_card_label": selected_label,
            "selected_operation": selected_operation,
            "selected_operation_label": selected_operation_label,
            "result_text": result_text,
        }

    # ------------------------------------------------------------------
    # 人类/AI 选择辅助
    # ------------------------------------------------------------------
    def _ai_choose_suit(self, p: Player, bid: str) -> str:
        return self._ai_strategy(p).choose_suit(self, p, bid)

    def _ask_recall(self, p: Player, card: Card) -> bool:
        if p.is_human and self.provider is not None:
            return bool(self.provider.choose_recall(p, card, self))
        return self._ai_choose_recall(p, card)

    def _ask_view_card(self, p: Player, cards: list[Card]) -> int:
        if p.is_human and self.provider is not None:
            idx = self.provider.choose_view_card(p, cards, self)
            return idx if isinstance(idx, int) and 0 <= idx < len(cards) else 0
        return self._ai_choose_view_card(p, cards)

    def _ai_choose_recall(self, p: Player, card: Card) -> bool:
        return self._ai_strategy(p).choose_recall(self, p, card)

    def _ai_choose_view_card(self, p: Player, cards: list[Card]) -> int:
        return self._ai_strategy(p).choose_view_card(self, p, cards)

    def _ai_choose_add_pack_card(self, p: Player, cards: list[Card]) -> int | None:
        return self._ai_strategy(p).choose_add_pack_card(self, p, cards)

    def _ai_choose_operation(self, p: Player, cards: list[Card], options: list[str]) -> tuple[int | None, str | None]:
        return self._ai_strategy(p).choose_operation(self, p, cards, options)

    def _ask_delete_cards(self, p: Player, cards: list[Card], count: int, reason: str) -> list[Card]:
        cards = list(cards)
        count = min(count, len(cards))
        if count <= 0 or not cards:
            return []
        result = None
        if p.is_human and self.provider is not None:
            fn = getattr(self.provider, "choose_delete_cards", None)
            if fn is not None:
                result = fn(p, cards, count, reason, self)
        else:
            strategy = self._ai_strategy(p)
            fn = getattr(strategy, "choose_delete_cards", None)
            if fn is not None:
                result = fn(self, p, cards, count, reason)
        valid: list[int] = []
        if isinstance(result, (list, tuple)):
            for idx in result:
                if isinstance(idx, int) and 0 <= idx < len(cards) and idx not in valid:
                    valid.append(idx)
                    if len(valid) >= count:
                        break
        if len(valid) < count:
            for idx in range(len(cards)):
                if idx not in valid:
                    valid.append(idx)
                    if len(valid) >= count:
                        break
        return [cards[i] for i in valid[:count]]

    # ------------------------------------------------------------------
    # 回合/抽牌
    # ------------------------------------------------------------------
    def start_game(self) -> None:
        if self.phase != "setup":
            return
        self.round_no = 1
        self.marker = self.rng.choice([p.index for p in self.alive_players()])
        self.log.append(f"=== 第 1 轮开始，起始标识：{self.players[self.marker].name} ===")
        self._replay_mark("setup", f"对局初始化：发牌完成，起始标识：{self.players[self.marker].name}")
        self._start_round()

    def _reset_round_state(self, p: Player) -> None:
        p.draw_pile = []
        p.hand = []
        p.points_base = 0
        p.ace_values = {}
        p.extra_points = self._static_extra(p)
        p.r33_credit = 0
        p.round_limit_mod = 0
        p.stood = False
        p.busted = False
        p.used_bust = set()
        p.round_group_count = 0
        p.r47_count = 0
        p.last_draw_suit = None
        p.last_draw_suits = None
        p.last_draw_portrait = False

    def _start_round(self) -> None:
        for p in self.alive_players():
            self._reset_round_state(p)
        self.turn_no = 0
        if self.round_no >= 2:
            self._open_shops()
            self.phase = "shop"
        else:
            for p in self.alive_players():
                p.draw_pile = list(p.deck)
                self.rng.shuffle(p.draw_pile)
            self.phase = "duel"
        if self.phase == "shop":
            self._replay_mark(
                "shop_open",
                f"第 {self.round_no} 轮 · 商店开启（起始标识：{self.players[self.marker].name}）",
            )
        else:
            self._replay_mark(
                "duel_start",
                f"第 {self.round_no} 轮 · 对决开始（起始标识：{self.players[self.marker].name}）",
            )
            self._auto_first_draw()

    def advance_round(self) -> None:
        if self.phase != "round_over":
            return
        self.round_no += 1
        self.marker = self._next_alive_after(self.marker)
        self.log.append(f"=== 第 {self.round_no} 轮，起始标识：{self.players[self.marker].name} ===")
        self._start_round()

    def _draw_one(self, p: Player) -> Card | None:
        if not p.draw_pile:
            return None
        if self._has(p, "R63") and len(p.draw_pile) >= 12:
            # 入伍检查：固定查看当前牌堆最上一张，再随机看另外两张；
            # 三选一必须选一张，未选中的两张随机插回剩余牌堆。
            top = p.draw_pile[0]
            rest = p.draw_pile[1:]
            picks = self.rng.sample(range(len(rest)), 2)
            looked = [top, rest[picks[0]], rest[picks[1]]]
            looked_uids = {c.uid for c in looked}
            p.draw_pile = [c for c in p.draw_pile if c.uid not in looked_uids]
            choice = self._ask_view_card(p, looked)
            if not isinstance(choice, int) or not (0 <= choice < len(looked)):
                choice = 0
            chosen = looked[choice]
            for i, card in enumerate(looked):
                if i == choice:
                    continue
                p.draw_pile.insert(self.rng.randrange(len(p.draw_pile) + 1), card)
            self._log(f"{p.name} 的「入伍检查」指定了 {card_label(chosen)}")
            return chosen
        return p.draw_pile.pop(0)

    def _auto_first_draw(self) -> None:
        """每轮对决阶段的系统第 0 回合：所有存活玩家强制自动抽 1 张。"""
        if self.phase != "duel":
            return
        self._log(f"=== 第 {self.round_no} 轮 · 第 0 回合：全体自动抽牌 ===")
        for p in self._ordered():
            if not p.alive:
                continue
            log_before = len(self.log)
            self._resolve_draw(p)
            new_logs = self.log[log_before:]
            draw_line = next((line for line in new_logs if "抽到" in line), None)
            label = draw_line or f"{p.name} 第 0 回合自动抽牌"
            self._replay_mark("duel_draw", label, extra={"auto": True})
        if not any((not p.stood and not p.busted) for p in self.alive_players()):
            self._settle_round()

    def _resolve_draw(self, p: Player) -> None:
        card = self._draw_one(p)
        if card is None:
            p.stood = True
            self._log(f"{p.name} 牌库已空，强制停牌")
            return

        # 抽牌时所有祝福的判定都使用“抽到这张牌时”的快照；
        # 后一个祝福的效果不会立刻影响前一个祝福的判定。
        existing_faces = {c.rank for c in p.hand}
        initial_rank = card.rank
        initial_is_numeric = initial_rank in NUMERIC_RANKS
        initial_is_portrait = initial_rank in PORTRAIT_RANKS
        initial_value = int(initial_rank) if initial_is_numeric else (10 if initial_is_portrait else None)
        initial_enchant = card.enchant
        initial_suits = card_suits(card)
        prev_suits = p.last_draw_suits
        prev_portrait = p.last_draw_portrait

        p.hand.append(card)
        self._log(f"{p.name} 抽到 {card_label(card)}")

        for bid in list(p.boons):
            if bid not in DRAW_TRIGGER_BOONS:
                continue
            if bid == "R22":
                for q in self.alive_players():
                    self._change_limit(q, 2, reason="")
                self._log(f"{p.name} 的「忌惮」让全体本轮上限 +2")
            elif bid == "R24":
                temp = Card("3", self.rng.choice(SUITS), self.rng.choice(ENCHANTS), temporary=True)
                self._gain_card(p, temp, source="一即为三", to_draw_pile=True)
            elif bid == "R25":
                if initial_rank in existing_faces:
                    p.extra_points += 1
                    self._log(f"{p.name} 的「双生子」撞点，额外点数 +1")
                else:
                    self._change_limit(p, 1, reason="")
                    self._log(f"{p.name} 的「双生子」新牌面，本轮上限 +1")
            elif bid == "R27":
                if initial_is_numeric:
                    if initial_value < 5:
                        self._add_gold(p, 1, reason="换血")
                    else:
                        self._shift_card_face(card, -1)
                        self._log(f"{p.name} 的「换血」让新牌牌面变为 {card.rank}")
            elif bid == "R33":
                # 只能扣「不义之财」本轮开始时发的 9 金奖励，不动玩家原有金块。
                if p.r33_credit > 0:
                    loss = min(2, p.r33_credit)
                    p.r33_credit -= loss
                    p.gold = max(0, p.gold - loss)
                    self._log(f"{p.name} 的「不义之财」失去 {loss} 金块（只扣本轮 9 金奖励）")
                else:
                    self._log(f"{p.name} 的「不义之财」本轮奖励已扣完，无金块可失")
            elif bid == "R36":
                if initial_is_numeric and initial_value >= 8:
                    self._change_limit(p, 4, reason="")
                    self._log(f"{p.name} 的「夺城」让本轮上限 +4")
            elif bid == "R45":
                if prev_portrait and initial_is_portrait:
                    p.extra_points += 3
                    if initial_enchant is None:
                        card.enchant = "gold"
                        self._log(f"{p.name} 的「传承」让新牌附上黄金")
                    self._log(f"{p.name} 的「传承」触发，额外点数 +3")
            elif bid == "R47":
                if p.r47_count < 3 and p.hand and all(is_portrait(c) for c in p.hand):
                    p.r47_count += 1
                    self._change_limit(p, 3, reason="")
                    self._add_gold(p, 1, reason="列王")
                    self._log(f"{p.name} 的「列王」触发（本轮第 {p.r47_count} 次）")
            elif bid == "R74":
                suit = p.suit_choices.get("R74")
                if suit and suit in initial_suits:
                    self._change_limit(p, 1, reason="")
                    self._add_gold(p, 1, reason="壮大")
                    self._log(f"{p.name} 的「壮大」触发")
            elif bid == "R77":
                if prev_suits and (prev_suits & initial_suits):
                    p.extra_points += 1
                    self._add_gold(p, 1, reason="积累")
                    self._log(f"{p.name} 的「积累」触发，额外点数 +1")
            elif bid == "R82":
                for suit in ("heart", "diamond"):
                    if suit in initial_suits:
                        self._change_limit(p, 1, reason="")
                self._log(f"{p.name} 的「绯色之形」触发")
            elif bid == "R83":
                for suit in ("spade", "club"):
                    if suit in initial_suits:
                        self._change_limit(p, 1, reason="")
                self._log(f"{p.name} 的「黑色幽默」触发")
            elif bid in ("R84", "R85", "R86", "R87"):
                suit = {"R84": "heart", "R85": "spade", "R86": "diamond", "R87": "club"}[bid]
                if suit in initial_suits:
                    p.extra_points += 1
                    self._log(f"{p.name} 的「{BOON_NAMES[bid]}」抽牌触发，额外点数 +1")

        p.last_draw_portrait = initial_is_portrait
        p.last_draw_suits = initial_suits
        p.last_draw_suit = card.suit

        # 裁军：抽牌时祝福都按丢弃前手牌判定完毕后，再丢弃最旧的一张。
        if self._has(p, "R95") and len(p.hand) > 3:
            self._discard_oldest(p)

        # 附术按“抽到时的附术快照”处理；抽牌时临时附上的黄金不会立刻再触发。
        if initial_enchant == "recall":
            if self._ask_recall(p, card):
                if card in p.hand:
                    p.hand.remove(card)
                self._log(f"{p.name} 用回溯弃掉 {card_label(card)}")
                return
        elif initial_enchant == "gold":
            self._add_gold(p, 5, reason="黄金")
            card.enchant = None
        elif initial_enchant == "kingdom":
            self._change_limit(p, 3, reason="王国")
            card.enchant = None

        # 加牌面点数并调整 A（此时牌面可能已被换血等祝福改过）。
        if card.rank == "A":
            p.ace_values[card.uid] = 1
        else:
            p.points_base += card_effective_value(card)
        self._optimize_aces(p)

        # 剩余回合类祝福（加面值/A 之后、爆牌之前）
        for bid in list(p.boons):
            if bid == "R32" and is_numeric(card):
                p.points_base += 10
                self._log(f"{p.name} 的「歌利亚」当前点数 +10")
            elif bid == "R35":
                self._change_limit(p, -5, reason="虚张声势")
                self._log(f"{p.name} 的「虚张声势」本轮上限 -5")

        # 爆牌判定
        initial_total = p.total_points()
        initial_limit = p.limit()
        if initial_total > initial_limit:
            pending: list[str] = []
            for bid in BUST_BOONS_ORDER:
                if not self._has(p, bid) or bid in p.used_bust:
                    continue
                if bid == "R37":
                    pending.append(bid)
                elif bid == "R96":
                    pending.append(bid)
                elif bid == "R55" and initial_total <= 24:
                    pending.append(bid)
                elif bid == "R44" and initial_total - initial_limit >= 9:
                    pending.append(bid)
            for bid in pending:
                p.used_bust.add(bid)
                if bid == "R96":
                    overage = initial_total - initial_limit
                    self._set_total(p, overage)
                    self._log(f"{p.name} 的「命结」取消爆牌，点数按超出差值计为 {overage}")
                elif bid == "R55":
                    self._set_total(p, 21)
                    card2 = self._pick_card_effective(p.draw_pile, lambda c: c.rank != "7")
                    if card2 is not None:
                        self._set_rank_seven(card2)
                    self._log(f"{p.name} 的「7的挽歌」取消爆牌，点数变为 21")
                elif bid == "R37":
                    self._heal_carrot(p, 1)
                    self._change_limit(p, 2, permanent=True, reason="复生")
                    self._add_gold(p, 3, reason="复生")
                    self._log(f"{p.name} 的「复生」触发")
                elif bid == "R44":
                    self._change_limit(p, 10, reason="暴君")
                    self._log(f"{p.name} 的「暴君」触发，本轮上限 +10")
            if p.total_points() > p.limit():
                p.busted = True
                self._log(f"{p.name} 爆牌，本轮锁定")
            else:
                self._log(f"{p.name} 被爆牌类祝福救回")
        # 手牌上限 15（裁军时上限为 3，不触发此条）
        if not p.busted and self._has(p, "R95") is False and len(p.hand) >= 15:
            p.stood = True
            self._log(f"{p.name} 手牌达到 15 张，停牌")

    def human_can_act(self) -> bool:
        if self.human_index is None or self.phase != "duel":
            return False
        p = self.players[self.human_index]
        return p.alive and not p.stood and not p.busted

    def _ai_choose_action(self, p: Player) -> str:
        return self._ai_strategy(p).choose_action(self, p)

    def resolve_cycle(self, human_action: str | None = None) -> str:
        """进行一次同时选择/依次结算的回合，返回当前阶段。"""
        if self.phase != "duel":
            return self.phase
        active = [p for p in self.alive_players() if not p.stood and not p.busted]
        if not active:
            self._settle_round()
            return self.phase

        actions: dict[int, str] = {}
        for p in active:
            if p.is_human:
                if p.index == self.human_index and human_action in ("draw", "stand"):
                    actions[p.index] = human_action
                else:
                    actions[p.index] = self._ai_choose_action(p)
            else:
                actions[p.index] = self._ai_choose_action(p)

        self.turn_no += 1
        for p in self._ordered(active):
            action = actions.get(p.index, "stand")
            log_before = len(self.log)
            if action == "draw":
                if not p.draw_pile:
                    p.stood = True
                    self._log(f"{p.name} 牌库为空，自动停牌")
                else:
                    self._resolve_draw(p)
            else:
                p.stood = True
                self._log(f"{p.name} 选择停牌")
            new_logs = self.log[log_before:]
            if action == "draw":
                draw_line = next((line for line in new_logs if "抽到" in line), None)
                if draw_line is not None:
                    kind, label = "duel_draw", draw_line
                else:
                    kind = "duel_stand"
                    label = next(
                        (line for line in new_logs if "牌库为空" in line),
                        f"{p.name} 牌库为空，自动停牌",
                    )
            else:
                kind, label = "duel_stand", f"{p.name} 停牌"
            self._replay_mark(kind, label)

        still_active = any((not p.stood and not p.busted) for p in self.alive_players())
        if self.turn_no >= 30:
            self._log("达到 30 回合上限，本轮结束")
            self._settle_round()
        elif not still_active:
            self._settle_round()
        return self.phase

    # ------------------------------------------------------------------
    # 结算
    # ------------------------------------------------------------------
    def _gold_for(self, round_no: int, rank: int | str) -> int:
        if rank == "bust":
            if round_no <= 5:
                return 3
            if round_no == 6:
                return 5
            if round_no == 7:
                return 6
            return 7
        if round_no <= 5:
            return {1: 6, 2: 5, 3: 4, 4: 4}[rank]
        if round_no == 6:
            return {1: 8, 2: 7, 3: 6, 4: 6}[rank]
        if round_no == 7:
            return {1: 9, 2: 8, 3: 7, 4: 7}[rank]
        return {1: 10, 2: 9, 3: 8, 4: 8}[rank]

    @staticmethod
    def _loss_for(round_no: int) -> int:
        return 1 if round_no == 1 else (2 if round_no <= 3 else 3)

    def _settle_round(self) -> None:
        alive = self.alive_players()
        order = self._ordered(alive)
        for p in order:
            self._settlement_triggers(p)

        non_bust = [p for p in alive if not p.busted]
        busted = [p for p in alive if p.busted]
        non_bust.sort(key=lambda p: (-p.final_score(), p.index))
        ranks: dict[int, int | str] = {}
        prev_score = None
        prev_rank = 0
        for pos, p in enumerate(non_bust, start=1):
            score = p.final_score()
            if prev_score is not None and score == prev_score:
                rank = prev_rank
            else:
                rank = pos
            ranks[p.index] = rank
            prev_score = score
            prev_rank = rank
        for p in busted:
            ranks[p.index] = "bust"

        round_gold = {p.index: self._gold_for(self.round_no, ranks.get(p.index, "bust")) for p in alive}
        carrot_before = {p.index: p.carrots for p in alive}
        losses: dict[int, int] = {}
        for p in alive:
            if ranks[p.index] != "bust" and ranks[p.index] == 1:
                loss = 0
            else:
                loss = self._loss_for(self.round_no)
            losses[p.index] = loss
            p.carrots = max(0, p.carrots - loss)

        eliminated_now = [p for p in alive if p.carrots <= 0]
        for p in alive:
            if p.carrots > 0:
                self._add_gold(p, round_gold[p.index], reason=f"第 {self.round_no} 轮排名")

        # 淘汰处理。
        survivors = [p for p in alive if p.carrots > 0]
        for p in eliminated_now:
            self._eliminate(p)

        self.round_summary = {
            "round": self.round_no,
            "ranks": dict(ranks),
            "scores": {p.index: p.final_score() for p in alive},
            "gold": {p.index: round_gold[p.index] for p in alive},
            "carrot_before": carrot_before,
            "carrot_loss": losses,
            "carrot_after": {p.index: p.carrots for p in alive},
            "eliminated": [p.index for p in eliminated_now],
            "survivors": [p.index for p in survivors],
        }

        if len(survivors) == 1:
            self.winners = [survivors[0].index]
            self._finish_game()
        elif len(survivors) == 0:
            self.winners = [p.index for p in eliminated_now]
            self._finish_game()
        else:
            self.phase = "round_over"
            self._log(f"第 {self.round_no} 轮结算完成，进入下一轮")
            self._replay_mark("settle", f"第 {self.round_no} 轮结算")

    def _eliminate(self, p: Player) -> None:
        p.alive = False
        p.elimination_round = self.round_no
        p.elimination_seq = self.elimination_counter
        self.elimination_counter += 1
        for bid in p.boons:
            if bid in BASE_BOONS:
                self.stock[bid] = self.stock.get(bid, 0) + 1
        self._clear_player_offers(p)
        self._log(f"{p.name} 萝卜点归零，淘汰")

    def _finish_game(self) -> None:
        self.game_over = True
        self.phase = "game_over"
        winners = set(self.winners)
        # 已淘汰玩家的名次按淘汰轮次计算；冠军并列第一。
        for p in self.players:
            if p.index in winners:
                self.final_ranks[p.index] = 1
            else:
                effective = p.elimination_round if p.elimination_round is not None else float("inf")
                greater = 0
                for q in self.players:
                    if q is p:
                        continue
                    q_eff = float("inf") if q.index in winners else (q.elimination_round if q.elimination_round is not None else float("inf"))
                    if q_eff > effective:
                        greater += 1
                self.final_ranks[p.index] = 1 + greater
        names = "、".join(self.players[i].name for i in self.winners)
        self._log(f"=== 对局结束：{names} 获得第一 ===")
        self._replay_mark("game_over", f"对局结束：{names} 获得第一")

    def force_finish_for_debug(self) -> None:  # pragma: no cover - 调试辅助
        """调试用：当界面需要强制结束一局时使用。"""
        if self.phase != "game_over":
            self.winners = [p.index for p in self.alive_players()] or [0]
            self._finish_game()
