# -*- coding: utf-8 -*-
"""
大量保有報告書（変更報告書・訂正報告書は除く）の「保有割合」「保有目的」「重要提案行為等」を集める。

使い方（キーは環境変数 EDINET_API_KEY）:
  python holdings.py --shape 2026-11-10 12   … その日の一覧の様式ごとの件数と、大量保有報告書 12通の要素名・値を印字する（何も保存しない）
  python holdings.py --list 2022-01-01 2026-11-30   … 一覧を data/holdings/list.csv.gz に残す（続きから取れる）
  python holdings.py --fetch <組の番号> <組の数>   … 一覧の報告書を全部開き、data/holdings/holdings_<組>.csv.gz に残す（続きから取れる）

提出者の氏名・住所・書類の全文は残さない（EDINET コードと、上の3つの欄の短い抜き書きだけ）。
出典: 金融庁 EDINET の大量保有報告書をもとに作成
"""
import re
import sys
import time
from collections import Counter
from pathlib import Path

import pandas as pd

import edinet_fin as E

OUT = Path("data/holdings")
WAIT, LIMIT = 0.4, 335 * 60
LIST_COLS = ["docID", "edinetCode", "issuerEdinetCode", "submit", "ordinance", "form", "type", "desc", "csv"]
COLS = ["docID", "kind", "element", "context", "value"]
RATIO = re.compile(r"HoldingRatioOfShareCertificatesEtc$")
CODE = re.compile(r"SecurityCodeOfIssuer$")
PURPOSE = re.compile(r"PurposeOfHolding$")
PROPOSAL = re.compile(r"ImportantProposal", re.I)
SHOW = re.compile(r"Purpose|Proposal|HoldingRatio|SecurityCode|FilingRequirement", re.I)


def is_new(x):
    """一覧の1行 → 大量保有報告書（最初の報告）か。変更報告書・訂正報告書・取り下げは除く"""
    d = str(x.get("docDescription") or "")
    return (str(x.get("ordinanceCode")) == "060" and str(x.get("docTypeCode")) == "350" and d.startswith("大量保有報告書")
            and str(x.get("withdrawalStatus") or "0") == "0")


def row(x):
    return [str(x.get(k) or "") for k in ("docID", "edinetCode", "issuerEdinetCode", "submitDateTime", "ordinanceCode", "formCode", "docTypeCode", "docDescription", "csvFlag")]


def cut(e, v):
    """欄の値 → 残す形。目的の欄は「提案」「助言」のある文を丸ごと（途中で切ると、文の終わりの打ち消しが消える）と、最初の文の先頭60字。文の区切りは「｜」"""
    v = str(v).replace("｜", "|")
    ss = [re.sub(r"\s+", " ", x).strip() for x in re.split(r"(?<=。)|[\r\n]+", v)]
    ss = [x for x in ss if x]
    if PURPOSE.search(e):
        keep = [x for x in ss if re.search("提案|助言", x)]
        ss = ([] if not ss or ss[0] in keep else [ss[0][:60]]) + keep
    out = "｜".join(ss)
    return out if len(out) <= 3000 else out[:3000] + "【ここで切った】"


def pick(rows):
    """報告書1通の CSV の行 → [(種類, 要素名, 文脈, 値)]"""
    head = [k for k in rows[0] if k != "_file"] if rows else []
    ce, cc, cv = E._col(head, "要素ID"), E._col(head, "コンテキストID"), E._col(head, "値")
    out, seen = [], set()
    for r in rows:
        e, c, v = (r.get(ce) or "").split(":")[-1], r.get(cc) or "", r.get(cv) or ""
        kind = next((k for k, p in (("提案", PROPOSAL), ("割合", RATIO), ("コード", CODE), ("目的", PURPOSE)) if p.search(e)), None)
        a = (kind, e, c, cut(e, v))
        if kind and a not in seen:
            seen.add(a)
            out.append(a)
    return out


def shape(day, n, log=print):
    res = E.list_docs(day)[1]
    big = [x for x in res if str(x.get("ordinanceCode")) == "060"]
    for k, v in Counter((x.get("docTypeCode"), x.get("formCode"), x.get("docDescription"), x.get("csvFlag"), x.get("xbrlFlag")) for x in big).most_common():
        log("{} | {}件".format(" | ".join(map(str, k)), v))
    for x in [x for x in big if is_new(x)][:n]:
        try:
            rows = E.parse_csv_zip(E.fetch_csv_zip(x["docID"]))
        except Exception as ex:
            log("{} 開けない ({})".format(x["docID"], E._mask(ex)[:160]))
            continue
        head = [k for k in rows[0] if k != "_file"] if rows else []
        ce, cc, cv = E._col(head, "要素ID"), E._col(head, "コンテキストID"), E._col(head, "値")
        log("==== {} 様式{} 発行者{} 行{}".format(x["docID"], x.get("formCode"), x.get("issuerEdinetCode"), len(rows)))
        for r in rows:
            if SHOW.search(r.get(ce) or ""):
                log("  {} | {} | {}".format(r.get(ce), r.get(cc), cut((r.get(ce) or "").split(":")[-1], r.get(cv) or "")))
        time.sleep(WAIT)


def lists(a, b, log=print):
    fp, dp = OUT / "list.csv.gz", OUT / "list_days.txt"
    OUT.mkdir(parents=True, exist_ok=True)
    rows = pd.read_csv(fp, dtype=str, keep_default_na=False).values.tolist() if fp.exists() else []
    seen, bad = set(dp.read_text().split()) if dp.exists() else set(), []
    for d in pd.bdate_range(a, b).strftime("%Y-%m-%d"):
        if d in seen:
            continue
        for wait in (2, 10, None):
            try:
                rows += [row(x) for x in E.list_docs(d)[1] if is_new(x)]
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
    log("一覧: {}日・大量保有報告書 {}通・取れない日 {}".format(len(seen), len(L), len(bad)))
    return 1 if bad else 0


def fetch(k, n, log=print):
    t0, fp = time.time(), OUT / "holdings_{}.csv.gz".format(k)
    ids = sorted(pd.read_csv(OUT / "list.csv.gz", dtype=str, keep_default_na=False)["docID"])[int(k)::int(n)]
    old = pd.read_csv(fp, dtype=str, keep_default_na=False) if fp.exists() else pd.DataFrame(columns=COLS)
    done, new, bad, run = set(old["docID"]), [], [], 0
    todo = [d for d in ids if d not in done]
    log("組 {} 残り {}通（済み {}）".format(k, len(todo), len(done)))

    def save():
        pd.concat([old, pd.DataFrame(new, columns=COLS)], ignore_index=True).to_csv(fp, index=False, compression="gzip")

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
    day = re.compile(r"\d{4}-\d\d-\d\d").fullmatch
    if a[:1] == ["--shape"] and len(a) == 3 and day(a[1]) and a[2].isdigit():
        shape(a[1], int(a[2]))
    elif a[:1] == ["--list"] and len(a) == 3 and day(a[1]) and day(a[2]):
        sys.exit(lists(a[1], a[2]))
    elif a[:1] == ["--fetch"] and len(a) == 3 and a[1].isdigit() and a[2].isdigit():
        sys.exit(fetch(a[1], a[2]))
    else:
        raise SystemExit(__doc__)
