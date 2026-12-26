# -*- coding: utf-8 -*-
"""
有価証券報告書の「発行済株式総数、資本金等の推移」から、公募（一般募集）の記載がある欄だけを印字する（何も保存しない）。

1通に過去5事業年度分が載るので、会社ごとに最新の1通と、その5年前までさかのぼれる1通を選んで開く。
使い方: python offer_list.py <組の番号> <組の数>（キーは環境変数 EDINET_API_KEY）
"""
import glob
import json
import re
import sys
import time
from collections import Counter

import pandas as pd

import edinet_fin as E
from offer_probe import SHARES, block

START, ALIVE = pd.Timestamp("2016-04-01"), "2025-07-01"   # ここまで覆う・この日以降に有報を出した会社だけ
WAIT = 0.4


def targets():
    use = ["docID", "code4", "submit", "fy_end", "periodEnd"]
    F = pd.concat([pd.read_csv(f, usecols=use, dtype=str) for f in sorted(glob.glob("data/edinet/asr_*.csv.gz"))], ignore_index=True)
    F = F.dropna(subset=["docID", "code4", "submit"]).drop_duplicates("docID")
    F["e"] = pd.to_datetime(F["fy_end"].fillna(F["periodEnd"]), errors="coerce")
    F = F.dropna(subset=["e"]).sort_values(["code4", "e", "submit"])
    out = []
    for c, g in F.groupby("code4"):
        x = g.iloc[-1]
        if x["submit"] < ALIVE:
            continue
        while True:
            out.append((x["docID"], c, str(x["e"].date())))
            st = x["e"] - pd.DateOffset(years=5)
            h = g[(g["e"] >= st) & (g["e"] < x["e"])]
            if st <= START or h.empty:
                break
            x = h.iloc[0]
    return out


def main(k, n, log=print):
    T = targets()[k::n]
    c, bad = Counter(), []
    log("組 {}/{} 書類 {}".format(k, n, len(T)))
    for rnd in (1, 2):
        todo, bad = (T if rnd == 1 else bad), []
        for doc, code, e in todo:
            try:
                t = block(doc, SHARES)
            except Exception as ex:
                bad.append((doc, code, e))
                if rnd == 2:
                    log("BAD " + json.dumps([doc, code, e, E._mask(ex)[:120]], ensure_ascii=False))
                time.sleep(2)
                continue
            c["開いた"] += 1
            c["欄なし"] += not t
            if re.search("一般募集|公募|海外募集", t):
                c["公募の記載あり"] += 1
                log("HIT " + json.dumps([doc, code, e, t], ensure_ascii=False))
            time.sleep(WAIT)
    log("END " + json.dumps(dict(c, 開けない=len(bad)), ensure_ascii=False))


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))
