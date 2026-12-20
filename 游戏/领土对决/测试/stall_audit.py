"""从开局重算混合版本长循环，检查循环期间新版究竟领先还是落后。"""
from concurrent.futures import ProcessPoolExecutor
import csv
from pathlib import Path
import random
from collections import Counter
from stall_lab import TerritoryGame, DIRECTIONS, astra_v6


def audit(r):
    seats=[dict(kind="ai",ai_mode=m) for m in r["roster"].split("/")]
    g=TerritoryGame(int(r["size"]),int(r["limit"]),seats,random.Random(int(r["seed"])))
    v=r["version"]
    me=v.index("7")
    gaps=[]
    first=int(r["first"])
    while g.round_no<first+int(r["period"]):
        if g.round_no>=first:
            gaps.append(g.land_count(me)-g.land_count(1-me))
        g.begin_round()
        actions={i:g.choose_ai_action(i) if i==me else astra_v6.choose_astra_action(g,i,DIRECTIONS)
                 for i in g.alive_indices()}
        g.resolve_round(actions)
    return (*r.values(),min(gaps),max(gaps))


if __name__=="__main__":
    folder=Path(__file__).resolve().parent/"_lab7"
    with (folder/"holdnew.csv").open(encoding="utf-8-sig") as f:
        data=csv.DictReader(f)
        jobs=[r for r in data if int(r["span"])>=30]
        names=[*data.fieldnames,"low","high"]
    with ProcessPoolExecutor(5) as pool:
        rows=list(pool.map(audit,jobs,chunksize=2))
    with (folder/"audit.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(names)
        writer.writerows(rows)
    print(len(rows),Counter("ahead" if row[-2]>0 else "behind" if row[-1]<0 else "other" for row in rows))
    print("smallest margin",min((r[-2] for r in rows),default=None))
