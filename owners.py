# -*- coding: utf-8 -*-
"""
有価証券報告書の「所有者別状況」（株主の種類ごとの、所有株式数の割合）を集める。

使い方（キーは環境変数 EDINET_API_KEY）:
  python owners.py --probe S100XXXX,…   … 指定した有報の、この表に当たる要素名・文脈・値を印字する（何も保存しない）
  python owners.py --fetch <組の番号> <組の数>   … data/edinet/asr_*.csv.gz にある有報を全部開き、data/owners/owners_<組>.csv.gz に1通1行以上で残す（続きから取れる）
  python owners.py --nocode 2017-01-01 2019-12-31   … 書類の一覧に証券コードが付いていない有報（後で上場廃止した会社の古い書類など）を、
      一覧（data/owners/nocode_list.csv.gz）と値（data/owners/owners_nocode.csv.gz）に残す（続きから取れる）

出典: 金融庁 EDINET の有価証券報告書をもとに作成
"""
import glob
import re
import sys
import time
from pathlib import Path

import pandas as pd

import edinet_fin as E

OUT = Path("data/owners")
WAIT, LIMIT = 0.4, 335 * 60
TAG = re.compile(r"PercentageOfShareholdings")          # 割合の数字の欄
BLOCK = re.compile(r"ShareholdingByShareholderCategory\w*TextBlock$")     # 表そのものの欄（数字の欄が無い年のため）
COLS = ["docID", "kind", "element", "context", "value"]
_Z = str.maketrans("０１２３４５６７８９．，％－−", "0123456789.,%--")


ROWS = (("割合", re.compile(r"所有株式数の割合\s*[(（]?\s*%?\s*[)）]?")), ("単元", re.compile(r"所有株式数\s*[(（]\s*単元\s*[)）]")))


def table_numbers(t):
    """文章の欄から「所有株式数（単元）」「所有株式数の割合（％）」の行の数字だけを、並んだまま取り出す（文章そのものは残さない）→ [(行の名前, 数字の並び)]"""
    t = re.sub(r"\s+", " ", t.translate(_Z))
    out = []
    for name, pat in ROWS:
        for m in pat.finditer(t):
            v = re.match(r"[\d.,%\s\-—―ー‐]+", t[m.end():m.end() + 200])
            if v and re.search(r"\d", v.group(0)):
                out.append((name, v.group(0).strip()))
    return out


def pick(rows):
    """有報1通の CSV の行 → [(種類, 要素名, 文脈, 値)]"""
    head = [k for k in rows[0] if k != "_file"] if rows else []
    ce, cc, cv = E._col(head, "要素ID"), E._col(head, "コンテキストID"), E._col(head, "値")
    out, seen = [], set()
    for r in rows:
        e, c, v = (r.get(ce) or "").split(":")[-1], r.get(cc) or "", (r.get(cv) or "").strip()
        if TAG.search(e):
            x = [("数字", e, c, v)]
        elif BLOCK.search(e):
            x = [(k, e, c, n) for k, n in table_numbers(v)]
        else:
            continue
        for a in x:
            if a not in seen:
                seen.add(a)
                out.append(a)
    return out


def probe(ids, log=print):
    for d in ids:
        try:
            rows = E.parse_csv_zip(E.fetch_csv_zip(d))
        except Exception as ex:
            log("{} 開けない ({})".format(d, E._mask(ex)))
            continue
        head = [k for k in rows[0] if k != "_file"] if rows else []
        ce, cv = E._col(head, "要素ID"), E._col(head, "値")
        log("==== {}".format(d))
        for a in pick(rows):
            log("  " + " | ".join(a))
        for r in rows:
            v = r.get(cv) or ""
            if "所有株式数の割合" in v.translate(_Z) and "所有者別" not in (r.get(ce) or ""):
                log("  [文章の欄] {} 長さ{} | {}".format(r.get(ce), len(v), re.sub(r"\s+", " ", v)[-420:]))
        time.sleep(WAIT)


def targets():
    F = pd.concat([pd.read_csv(f, usecols=["docID", "code4", "submit"], dtype=str) for f in sorted(glob.glob("data/edinet/asr_*.csv.gz"))], ignore_index=True)
    old = str((pd.Timestamp.now(tz="Asia/Tokyo") - pd.DateOffset(years=10)).date())      # EDINET に残るのは10年分（それより前は開けない）
    F = F.dropna()
    return sorted(F[F["submit"] > old + " 99"]["docID"].unique())


LIST_COLS = ["docID", "edinetCode", "filerName", "submit", "periodStart", "periodEnd"]


def no_code(res):
    """1日分の一覧 → 会社の有報（企業内容等の開示・様式 030000）のうち、証券コードの欄が空のもの"""
    return [(x.get("docID"), x.get("edinetCode") or "", x.get("filerName") or "", x.get("submitDateTime") or "", x.get("periodStart") or "", x.get("periodEnd") or "") for x in res
            if str(x.get("docTypeCode")) == E.ASR and str(x.get("ordinanceCode")) == "010" and str(x.get("formCode")) == "030000" and not x.get("secCode")
            and str(x.get("withdrawalStatus") or "0") == "0" and str(x.get("csvFlag")) == "1"]


def nocode(a, b, log=print):
    fp, dp = OUT / "nocode_list.csv.gz", OUT / "nocode_days.txt"
    OUT.mkdir(parents=True, exist_ok=True)
    rows = pd.read_csv(fp, dtype=str, keep_default_na=False).values.tolist() if fp.exists() else []
    seen, bad = set(dp.read_text().split()) if dp.exists() else set(), []
    for d in pd.bdate_range(a, b).strftime("%Y-%m-%d"):
        if d in seen:
            continue
        for wait in (2, 10, None):
            try:
                rows += no_code(E.list_docs(d)[1])
                seen.add(d)
                break
            except Exception as ex:
                if wait is None:
                    log("{} 一覧を取れない ({})".format(d, E._mask(ex)[:160]))
                    bad.append(d)
                else:
                    time.sleep(wait)
        if len(bad) >= 10:
            break
        time.sleep(WAIT)
    L = pd.DataFrame(rows, columns=LIST_COLS).drop_duplicates("docID").sort_values(["submit", "docID"])
    L.to_csv(fp, index=False, compression="gzip")
    dp.write_text("\n".join(sorted(seen)) + "\n")
    log("一覧: {}日・証券コードの無い有報 {}通・取れない日 {}".format(len(seen), len(L), len(bad)))
    return max(1 if bad else 0, fetch("nocode", L["docID"].tolist()))


def fetch(k, ids, log=print):
    t0, OUTF = time.time(), OUT / "owners_{}.csv.gz".format(k)
    OUT.mkdir(parents=True, exist_ok=True)
    old = pd.read_csv(OUTF, dtype=str, keep_default_na=False) if OUTF.exists() else pd.DataFrame(columns=COLS)
    done, new, bad = set(old["docID"]), [], []
    todo = [d for d in ids if d not in done]
    log("組 {} 残り {}通（済み {}）".format(k, len(todo), len(done)))

    def save():
        pd.concat([old, pd.DataFrame(new, columns=COLS)], ignore_index=True).to_csv(OUTF, index=False, compression="gzip")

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
    elif a[:1] == ["--nocode"] and all(re.fullmatch(r"\d{4}-\d\d-\d\d", x) for x in a[1:3]):
        sys.exit(nocode(a[1], a[2]))
    else:
        raise SystemExit(__doc__)
