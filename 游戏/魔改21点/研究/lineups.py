"""Compare the selected GPT seat with every three-opponent mix, balanced by seat."""
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations_with_replacement, permutations
from pathlib import Path
import argparse
import json
from arena import play, scattered_seeds

MIXES = list(combinations_with_replacement(("ds", "v1", "gpt"), 3))
ORDERS = [sorted(set(permutations(m))) for m in MIXES]


def sample(job):
    i, seed = job
    rows = []
    for orders in ORDERS:
        opp = orders[(i // 32) % len(orders)]
        r = play((seed, ["gpt", *opp], False, False))
        p = r["players"][0]
        rows.append([p["rank"], p["share"], [x["rank"] for x in r["players"]]])
    return [seed, rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--games", type=int, default=1152)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--scatter", type=int, default=5368913)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.games % 192:
        ap.error("Choose a multiple of 192 for balanced seat and opponent orders")
    seeds = scattered_seeds(args.games, args.scatter)
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(sample, enumerate(seeds), chunksize=2):
            rows.append(row)
            if len(rows) % 192 == 0:
                result = dict(mixes=MIXES, orders=ORDERS, scatter=args.scatter,
                              columns=["rank", "share", "all_ranks"], rows=rows)
                args.out.write_text(json.dumps(result, separators=(",", ":")), encoding="utf8")
                print(len(rows), "per lineup", flush=True)


if __name__ == "__main__":
    main()
