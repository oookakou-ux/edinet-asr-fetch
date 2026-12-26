# -*- coding: utf-8 -*-
"""
有価証券届出書（公募・売出しなど）の一覧が EDINET API から何年前まで取れるかを数える診断。

数えて印字するだけで、何も保存しない。毎年11月の書類一覧を引き、種別ごとの件数・証券コードと CSV の有無と、
募集・売出しの種類を見分けられる欄があるかを見る。

使い方: python offer_probe.py 2016 2017 …（キーは環境変数 EDINET_API_KEY）
"""
import sys
import time
from collections import Counter
from datetime import date, timedelta

import edinet_fin as E

KINDS = {"030": "届出書", "040": "訂正届出書", "080": "発行登録", "100": "発行登録追補", "180": "臨時報告書"}
YEARS, MONTH = range(2016, 2027), 11     # 毎年11月だけを数える（全部は約2,400日あるので、まず1か月ずつ）
WORDS = ("一般募集", "売出し", "売出金額", "第三者割当", "その他の者に対する割当", "引受人の買取引受", "オーバーアロットメント", "ブックビルディング")


def weekdays(y, m):
    d = date(y, m, 1)
    while d.month == m:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def words_of(rows):
    """CSV の中で、募集・売出しの言葉がある欄（要素名と先頭の文字）"""
    out = []
    for r in rows:
        t = " ".join(str(v) for v in (r.values() if isinstance(r, dict) else r))
        hit = [w for w in WORDS if w in t]
        if hit:
            out.append((hit, t[:260].replace("\n", " ")))
    return out


def main(years=YEARS, log=print, sleep=0.4):
    picks = []
    for y in years:
        docs, days, bad = [], 0, 0
        for d in weekdays(y, MONTH):
            if d > date.today():
                break
            try:
                docs += [dict(x, _d=str(d)) for x in E.list_docs(d)[1]]
                days += 1
            except Exception as e:
                bad += 1
                log("  {} 取れない ({})".format(d, E._mask(e)))
            time.sleep(sleep)
        k = Counter(str(x.get("docTypeCode")) for x in docs)
        log("■ {}年{}月 {}日（失敗{}） 書類 {}件・種別なし {}件".format(y, MONTH, days, bad, len(docs), k.get("None", 0)))
        for c, n in KINDS.items():
            g = [x for x in docs if str(x.get("docTypeCode")) == c]
            s = [x for x in g if x.get("secCode")]
            log("   {} {}: {}件・証券コードあり {}件・CSVあり {}件・PDFあり {}件・閲覧 {}・様式 {}".format(
                c, n, len(g), len(s), sum(str(x.get("csvFlag")) == "1" for x in s), sum(str(x.get("pdfFlag")) == "1" for x in s),
                dict(Counter(str(x.get("legalStatus")) for x in s)), dict(Counter("{}-{}".format(x.get("ordinanceCode"), x.get("formCode")) for x in s))))
        s = [x for x in docs if str(x.get("docTypeCode")) in ("030", "100") and x.get("secCode")]
        for x in s[:12]:
            log("     {} {} {} {} | {} | {}".format(x["_d"], x.get("docTypeCode"), x.get("secCode"), x.get("filerName"), x.get("docDescription"), x.get("docID")))
        picks += [(y, x) for x in s if str(x.get("csvFlag")) == "1"][:4]
    log("\n■ 届出書の中身（CSV・年ごとに最大4通）")
    for y, x in picks:
        try:
            w = words_of(E.parse_csv_zip(E.fetch_csv_zip(x["docID"])))
        except Exception as e:
            log("  {} {} 取れない ({})".format(y, x.get("docID"), E._mask(e)))
            continue
        log("  {} {} {} {}: 言葉のある欄 {}".format(y, x.get("secCode"), x.get("filerName"), x.get("docID"), len(w)))
        for hit, t in w[:5]:
            log("      {} | {}".format("・".join(hit), t))
        time.sleep(sleep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main([int(y) for y in sys.argv[1:]] or YEARS))
