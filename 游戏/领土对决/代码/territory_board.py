"""圈地的四邻接泛洪。引擎结算和策略评估共用同一套棋盘几何。"""

from functools import lru_cache


@lru_cache(maxsize=21)
def geometry(b):
    """每行多留一位，左右平移不会串行。缓存只包含棋盘几何信息。"""
    bits = {(x, y): 1 << ((y-1)*(b+1)+x-1)
            for y in range(1, b+1) for x in range(1, b+1)}
    return bits, sum(bits.values()), sum(v for (x, y), v in bits.items()
                                          if x in (1, b) or y in (1, b))


def filled(walls, board, border, stride):
    """从四边并行扩散，返回墙和被包围区域的并集。"""
    free = board ^ walls
    seen = free & border
    while True:
        more = seen | (free & ((seen >> 1) | (seen << 1) | (seen << stride) | (seen >> stride)))
        if more == seen:
            return board ^ seen
        seen = more
