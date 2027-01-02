# -*- coding: utf-8 -*-
"""
有価証券報告書の「主要な顧客ごとの情報」と「主な相手先別の販売実績」（売上の1割以上を占める得意先の名前と金額の表）を集める。

使い方（キーは環境変数 EDINET_API_KEY）:
  python customers.py --probe S100XXXX,…   … 指定した有報の、この表に当たる欄の要素名と文字を印字する（何も保存しない）
  python customers.py --fetch <組の番号> <組の数>   … data/edinet/asr_*.csv.gz と data/owners/nocode_list.csv.gz にある有報を全部開き、
      data/customers/customers_<組>.csv.gz に残す（続きから取れる）

残すのは得意先の表の部分だけ（1か所につき LONG 文字まで）。有報の本文は残さない。
出典: 金融庁 EDINET の有価証券報告書をもとに作成
"""
import re
import sys
import time
import unicodedata
from pathlib import Path

import pandas as pd

import edinet_fin as E
import owners as O

OUT = Path("data/customers")
WAIT, LIMIT, LONG = 0.4, 335 * 60, 900
NOTE = re.compile(r"(MainCustomer|MajorCustomer)\w*TextBlock$")      # 「主要な顧客ごとの情報」だけの欄
WORD = re.compile(r"主要な顧客(?:ごとの|に関する|についての)?情報|(?:販売|得意|納入|相手|取引|売上)先(?:別|名|ごと|の名称)|相手先\s*(?:前|当|第\d+期|販売高|金額)")
COLS = ["docID", "kind", "element", "context", "text"]


def squeeze(t):
    """全角の数字・記号を半角にし、続いた空白を1つにする"""
    return re.sub(r"[ \t\r\n\u3000]+", " ", unicodedata.normalize("NFKC", t)).strip()


def cut(t):
    """長い欄の中の、得意先の表が始まる所から LONG 文字ずつ（重なる所はまとめる）"""
    out, end = [], -1
    for m in WORD.finditer(t):
        if m.start() < end:
            continue
        end = m.start() + LONG
        out.append(t[m.start():end])
    return out


def pick(rows):
    """有報1通の CSV の行 → [(種類, 要素名, 文脈, 文字)]"""
    head = [k for k in rows[0] if k != "_file"] if rows else []
    ce, cc, cv = E._col(head, "要素ID"), E._col(head, "コンテキストID"), E._col(head, "値")
    out, seen = [], set()
    for r in rows:
        e, c, v = (r.get(ce) or "").split(":")[-1], r.get(cc) or "", r.get(cv) or ""
        if not e.endswith("TextBlock") or not v.strip():
            continue
        t = squeeze(v)
        x = [("注記", e, c, t[:3 * LONG])] if NOTE.search(e) else [("本文", e, c, s) for s in cut(t)]
        for a in x:
            if a[3] not in seen:
                seen.add(a[3])
                out.append(a)
    return [a for a in out if not (a[1].startswith("Notes") and any(b[0] == "注記" for b in out) and a[0] == "本文")]      # 「主要な顧客ごとの情報」だけの欄があれば、注記全体の側は残さない


def probe(ids, log=print):
    for d in ids:
        try:
            rows = E.parse_csv_zip(E.fetch_csv_zip(d))
        except Exception as ex:
            log("{} 開けない ({})".format(d, E._mask(ex)))
            continue
        log("==== {} 欄 {}".format(d, len(rows)))
        for a in pick(rows):
            log("  " + " | ".join(a))
        time.sleep(WAIT)


def targets():
    L = pd.read_csv("data/owners/nocode_list.csv.gz", usecols=["docID", "submit"], dtype=str)
    return sorted({*O.targets(), *L["docID"]})


def fetch(k, ids, log=print):
    t0, fp = time.time(), OUT / "customers_{}.csv.gz".format(k)
    OUT.mkdir(parents=True, exist_ok=True)
    old = pd.read_csv(fp, dtype=str, keep_default_na=False) if fp.exists() else pd.DataFrame(columns=COLS)
    done, new, bad = set(old["docID"]), [], []
    todo = [d for d in ids if d not in done]
    log("組 {} 残り {}通（済み {}）".format(k, len(todo), len(done)))

    def save():
        pd.concat([old, pd.DataFrame(new, columns=COLS)], ignore_index=True).to_csv(fp, index=False, compression="gzip")

    run = 0
    for rnd in (1, 2):
        ds, bad = (todo if rnd == 1 else bad), []
        for i, d in enumerate(ds):
            if time.time() - t0 > LIMIT or run >= 20:
                bad += ds[i:]
                break
            try:
                rows = E.parse_csv_zip(E.fetch_csv_zip(d))
                if not rows:
                    raise ValueError("CSV が空")
                new += [(d, *a) for a in pick(rows)] or [(d, "なし", "", "", "")]
                run = 0
            except Exception as ex:
                bad.append(d)
                run += 1
                if rnd == 2 or run >= 20:
                    log("{} 開けない ({})".format(d, E._mask(ex)[:160]))
                time.sleep(2)
            if (i + 1) % 1000 == 0:
                save()
                log("{} / {}".format(i + 1, len(ds)))
            time.sleep(WAIT)
        if run >= 20:
            log("続けて20通開けないので止める")
            break
    save()
    log("終わり: 新しく {}通・残り {}通".format(len({a[0] for a in new}), len(set(bad))))
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--probe"]:
        probe([x for x in a[1].split(",") if re.fullmatch(r"S[0-9A-Z]{7}", x)])
    elif a[:1] == ["--fetch"]:
        sys.exit(fetch(a[1], targets()[int(a[1])::int(a[2])]))
    else:
        raise SystemExit(__doc__)
