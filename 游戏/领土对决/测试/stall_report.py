"""核对配对样本并按参赛座位统计。用新版 7 所在位置确定两批的被测座位。"""
import csv
from collections import Counter,defaultdict
from pathlib import Path
import argparse
from stall_lab import AI_MODE_NAMES


def load(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def paired(before,after):
    result=defaultdict(Counter)
    if not before or len(before)!=len(after):
        raise ValueError("新旧样本数量不符或为空")
    for old,new in zip(before,after):
        if any(old[k]!=new[k] for k in ("seed","caps","roster","size","limit")):
            raise ValueError("配对样本的地图或阵容不一致")
        if new["version"].count("7")!=1 or "7" in old["version"]:
            raise ValueError("应为全旧版对照单个新版座位")
        seat=new["version"].index("7")
        name=new["roster"].split("/")[seat]
        for key in (name,"all"):
            line=result[key]
            line["n"]+=1
            for tag,row in (("old",old),("new",new)):
                winner=int(row["result"])
                line[tag+"win"]+=winner==seat+1
                line[tag+"tie"]+=winner==0
                line[tag+"loss"]+=winner not in (0,seat+1)
                line[tag+"repeat"]+=int(row["span"])>=30
            line["improved"]+=int(old["result"])!=seat+1==int(new["result"])
            line["regressed"]+=int(new["result"])!=seat+1==int(old["result"])
    return result


def main(directory):
    data=paired(load(directory/"holdold.csv"),load(directory/"holdnew.csv"))
    with (directory/"分类型对照.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow("类型 场次 旧胜 旧平 旧负 新胜 新平 新负 新增胜局 丢失胜局".split())
        for m in (*AI_MODE_NAMES,"all"):
            c=data[m]
            name=AI_MODE_NAMES.get(m,"合计")
            row=[name]+[c[k] for k in "n oldwin oldtie oldloss newwin newtie newloss improved regressed".split()]
            print(*row)
            writer.writerow(row)
    for file in ("before","after"):
        rows=load(directory/(file+".csv"))
        print(file,len(rows),sum(int(r["span"])>=30 for r in rows),
              max(int(r["span"]) for r in rows),max(int(r["frozen"]) for r in rows))
    rows=load(directory/"position.csv")
    print("position",len(rows),Counter(r["result"] for r in rows),
          max(int(r["changed"]) for r in rows),max(int(r["span"]) for r in rows))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path,nargs="?",default=Path(__file__).resolve().parent/"_lab7")
    main(parser.parse_args().directory)
