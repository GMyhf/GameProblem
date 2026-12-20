"""Run matched games for multiple GPT settings against the same three opponents."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from arena import play


def run(job):
    seed, settings, opponents = job
    rows=[]
    for cfg in settings:
        entry = play((seed, [cfg, *opponents], False, True))
        hero = entry["players"][0]
        fourth = next(q for q in entry["history"][3] if q[0]==hero["seat"])
        rows.append([hero["share"],hero["rank"],hero["first"],hero["bust"],hero["rounds"],
                     int("R37" in fourth[8]),int("R31" in fourth[8]),len(fourth[8]),fourth[5]])
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--games", type=int, required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--opps", nargs=3, default=["ds"]*3)
    parser.add_argument("--configs", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args=parser.parse_args()
    configs=json.loads(args.configs)
    labels=[json.dumps(c,separators=(",",":")) if isinstance(c,dict) else c for c in configs]
    jobs=[(seed,labels,args.opps) for seed in range(args.start,args.start+args.games)]
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(run,jobs,chunksize=3):
            rows.append(row)
            if len(rows)%400==0 or len(rows)==args.games:
                print(len(rows),[round(sum(r[i][0] for r in rows)/len(rows),4) for i in range(len(labels))],flush=True)
    print("win, rank, round wins, busts, rounds, R37, R31, boons4, hp4")
    for group in zip(*rows):
        print([round(sum(x)/len(rows),4) for x in zip(*group)])
    args.out.write_text(json.dumps(dict(start=args.start,configs=configs,opps=args.opps,rows=rows),
                                  separators=(",",":")),encoding="utf8")


if __name__=="__main__":
    main()
