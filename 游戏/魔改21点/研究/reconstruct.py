"""Reconstruct the first GPT evaluation using the archived policy and game seeds."""
from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
from arena import Match, strategy
from witch_gpt_v1 import GPTStrategy, _score

class TrackV1(GPTStrategy):
    def choose_action(self, game, p):
        act = super().choose_action(game, p)
        foes = [(q.index, _score(q)[0], q.stood, q.carrots, q.limit()) for q in game.players
                if q is not p and q.alive and not q.busted]
        game.turns.append([game.round_no,game.turn_no,act,p.total_points(),_score(p)[0],p.limit(),
                           p.carrots, len(p.draw_pile), foes, p.gold, list(p.used_bust)])
        return act

class TraceGame(Match):
    def _generate_offers(self, p):
        super()._generate_offers(p)
        if p.index == self.hero:
            self.shops.append([self.round_no, p.refresh_count, p.gold, p.carrots, list(p.boons),
                               [o.key if o else None for o in p.shop_slots]])
    def buy_offer(self, pidx, slot_idx):
        if pidx == self.hero:
            p = self.players[pidx]
            self.bought.append([self.round_no,p.refresh_count,p.gold,p.shop_slots[slot_idx].key])
        return super().buy_offer(pidx,slot_idx)

def reconstruct(seed):
    hero = seed % 4
    labels = ["ds"]*4
    labels[hero] = "v1"
    game = TraceGame(["gpt" if x=="v1" else "deepseek" for x in labels],seed=seed)
    game.hero = hero
    game.turns, game.shops, game.bought = [],[],[]
    game.policies = [TrackV1() if x=="v1" else strategy(x,False) for x in labels]
    p = game.players[hero]
    start = [c.rank for c in p.deck]
    game.start_game()
    history = []
    while not game.game_over:
        if game.phase == "duel":
            game.resolve_cycle()
        elif game.phase == "shop":
            game.complete_shop_phase()
        elif game.phase == "round_over":
            game.advance_round()
        else:
            raise RuntimeError(game.phase)
        if game.phase in ("round_over","game_over"):
            history.append([[q.index,q.total_points(),q.limit(),q.extra_points,q.busted,q.carrots,
                             q.gold,len(q.deck),list(q.boons)] for q in game.players
                            if q.index in game.round_summary["ranks"]])
    return dict(seed=seed,rank=game.final_ranks[hero],start=start,turns=game.turns,
                shops=game.shops,bought=game.bought,history=history)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers",type=int,default=8)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--archive",type=Path,default=Path(__file__).resolve().parents[3]/"output"/"魔改21点GPT逐局记录.json.gz")
    a=ap.parse_args()
    with gzip.open(a.archive,"rt",encoding="utf8") as f:
        rows=json.load(f)["evaluation"]["results"]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        got=list(pool.map(reconstruct,[r["seed"] for r in rows],chunksize=6))
    for ref,actual in zip(rows,got):
        if ref["history"]!=actual["history"] or ref["players"][0]["rank"]!=actual["rank"]:
            raise RuntimeError(f"Mismatch at {ref['seed']}")
    print("Matched",len(got),"games,",sum(len(r["history"]) for r in got),"rounds,",
          sum(r["rank"]>1 for r in got),"losses.",flush=True)
    with gzip.open(a.out,"wt",encoding="utf8",compresslevel=4) as f:
        json.dump(got,f,separators=(",",":"))

if __name__=="__main__":
    main()
