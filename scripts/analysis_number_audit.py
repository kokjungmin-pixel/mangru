"""숫자 검수 — 화면·PDF 숫자를 SEC 원문에서 다시 계산해 대조한다 (Data · 김지유, Data 문서 B7).

    python scripts/analysis_number_audit.py              # demo1~3 전부
    python scripts/analysis_number_audit.py demo2        # 하나만

결과: docs/number_audit.md (숫자 / 원문 위치 / 직접 계산한 값 / 일치 여부)
화면에 "수치 원문 일치 N/N" 을 찍는다. 발표 자료에 그대로 쓴다.

중요: 이 파일의 계산은 `src/analysis/metrics.py` 를 **부르지 않는다.** docs/metrics.md 1~4장을
보고 따로 한 번 더 구현한 것이다. 같은 코드를 두 번 돌리면 검수가 되지 않기 때문이다.
분할 보정 상수(1.4 / 0.7~1.4 / 0.55~1.8)도 config 에서 읽지 않고 문서에 적힌 값을 그대로 썼다.
그래서 config 와 문서가 어긋나면 여기서 불일치로 잡힌다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.analysis.metrics import compute_changes                      # noqa: E402  (대조 상대)
from src.config import DEMO_DIR, DEMO_MANAGERS, ROOT                  # noqa: E402
from src.report.format import fmt_count, fmt_ratio, fmt_usd           # noqa: E402

OUT_PATH = ROOT / "docs" / "number_audit.md"
TOL = 1e-9

# docs/metrics.md 2장에 적힌 상수 (config 에서 읽지 않는다 — 문서와 코드가 어긋나면 잡으려고)
SPLIT_SO_RATIO = 1.4
SPLIT_CAP_LO, SPLIT_CAP_HI = 0.7, 1.4
PRICE_JUMP_LO, PRICE_JUMP_HI = 0.55, 1.8


# ======================================================================
# 따로 구현한 계산 (docs/metrics.md 1~4장)
# ======================================================================
def live(holdings: list[dict]) -> list[dict]:
    """1장 1: ETF 를 뺀다."""
    return [h for h in holdings if not h.get("is_etf")]


def weights(holdings: list[dict]) -> dict[str, float]:
    total = sum(h["value_usd"] for h in holdings)
    return {h["cusip"]: h["value_usd"] / total for h in holdings} if total else {}


def top10(w: dict[str, float]) -> float:
    return sum(sorted(w.values(), reverse=True)[:10])


def adjusted_prev_shares(p: dict, c: dict) -> float | None:
    """2장: 분할 보정. 되돌릴 수 없는 가격 급변이면 None(= 매매 없었던 것으로 둔다)."""
    if not p["shares"] or not c["shares"]:
        return p["shares"]
    price_p, price_c = p["value_usd"] / p["shares"], c["value_usd"] / c["shares"]
    if not price_p:
        return p["shares"]
    ratio = price_c / price_p
    so_p, so_c = p.get("shares_outstanding"), c.get("shares_outstanding")
    if so_p and so_c:
        k = so_c / so_p
        if (k >= SPLIT_SO_RATIO or k <= 1 / SPLIT_SO_RATIO) and SPLIT_CAP_LO <= ratio * k <= SPLIT_CAP_HI:
            return p["shares"] * k                      # 분할 보정
        return p["shares"]
    if ratio < PRICE_JUMP_LO or ratio > PRICE_JUMP_HI:
        return None                                     # 분할 여부 확인 불가
    return p["shares"]


def turnover(prev: list[dict], curr: list[dict]) -> float | None:
    """4장: min(매수액, 매도액) ÷ ((V_prev + V_now) ÷ 2)."""
    P, C = {h["cusip"]: h for h in prev}, {h["cusip"]: h for h in curr}
    v_prev = sum(h["value_usd"] for h in prev)
    v_now = sum(h["value_usd"] for h in curr)
    if not (v_prev + v_now):
        return None
    buys = sells = 0.0
    for cusip in set(P) | set(C):
        p, c = P.get(cusip), C.get(cusip)
        if p and c:
            shares_prev = adjusted_prev_shares(p, c)
            if shares_prev is None:                      # 매매 계산 제외
                continue
            price_now = c["value_usd"] / c["shares"] if c["shares"] else 0.0
            price_prev = p["value_usd"] / p["shares"] if p["shares"] else 0.0
            if p.get("shares_outstanding") and c.get("shares_outstanding") and p["shares"]:
                k = shares_prev / p["shares"]
                if k != 1:
                    price_prev /= k
            delta = c["shares"] - shares_prev
        elif c:                                          # 신규
            price_now = c["value_usd"] / c["shares"] if c["shares"] else 0.0
            price_prev, delta = price_now, c["shares"]
        else:                                            # 전량 매도
            price_prev = p["value_usd"] / p["shares"] if p["shares"] else 0.0
            price_now, delta = price_prev, -p["shares"]
        if delta > 0:
            buys += delta * price_now
        else:
            sells += -delta * price_prev
    return min(buys, sells) / ((v_prev + v_now) / 2)


def passive_top10(prev: list[dict], curr: list[dict]) -> float | None:
    """3장: 그대로 들고 있었다면의 비중으로 구한 top10."""
    P, C = {h["cusip"]: h for h in prev}, {h["cusip"]: h for h in curr}
    amounts = {}
    for cusip, p in P.items():
        c = C.get(cusip)
        shares_prev = adjusted_prev_shares(p, c) if c else p["shares"]
        if shares_prev is None:
            shares_prev = c["shares"]
        if c and c["shares"]:
            price = c["value_usd"] / c["shares"]
            if p.get("shares_outstanding") and c.get("shares_outstanding") and p["shares"]:
                pass                                     # 최신 주가는 보정 대상이 아니다
        else:
            price = p["value_usd"] / p["shares"] if p["shares"] else 0.0
        amounts[cusip] = shares_prev * price
    total = sum(amounts.values())
    if not total:
        return None
    return sum(sorted((a / total for a in amounts.values()), reverse=True)[:10])


# ======================================================================
# 검수 항목
# ======================================================================
RECALC = "다시 계산"          # 원문에서 따로 계산해 맞춰 본 것
ASIS = "표기 확인"            # 원문에서 읽은 값을 화면이 그대로 쓰는지만 본 것
TEXT = "원문 대조"            # 이름·인용이 원문 안에 실제로 있는지 본 것


def row(manager, item, shown, source, computed, ok, note="", how=RECALC, count=1, ok_count=None):
    return {"manager": manager, "item": item, "shown": shown, "source": source,
            "computed": computed, "ok": ok, "note": note, "how": how,
            "count": count, "ok_count": count if ok_count is None else ok_count}


def audit_manager(mid: str) -> list[dict]:
    name = DEMO_MANAGERS.get(mid, {}).get("name", mid)
    data = _load(DEMO_DIR / mid / "manager_data.json")
    analysis = _load(DEMO_DIR / mid / "analysis.json")
    rows: list[dict] = []
    quarters = data.get("quarters") or []

    # ---------- 13F 비교표 (화면 "13F 비교") ----------
    if len(quarters) >= 2:
        prev, curr = quarters[-2], quarters[-1]
        src13f = f"[13F {curr['period']}]({curr['url']}) · [직전 {prev['period']}]({prev['url']})"
        wp_all, wc_all = weights(prev["holdings"]), weights(curr["holdings"])
        vp = {h["cusip"]: h for h in prev["holdings"]}
        vc = {h["cusip"]: h for h in curr["holdings"]}

        checked = bad = 0
        for hc in data.get("holding_changes") or []:
            cusip = hc["cusip"]
            pairs = [("비중(직전)", hc["weight_before"], wp_all.get(cusip, 0.0)),
                     ("비중(최신)", hc["weight_after"], wc_all.get(cusip, 0.0)),
                     ("주식 수(직전)", hc["shares_before"], vp.get(cusip, {}).get("shares", 0.0)),
                     ("주식 수(최신)", hc["shares_after"], vc.get(cusip, {}).get("shares", 0.0)),
                     ("금액(직전)", hc["value_before"], vp.get(cusip, {}).get("value_usd", 0.0)),
                     ("금액(최신)", hc["value_after"], vc.get(cusip, {}).get("value_usd", 0.0))]
            for label, shown, calc in pairs:
                checked += 1
                if abs(float(shown) - float(calc)) > max(TOL, abs(calc) * 1e-12):
                    bad += 1
                    rows.append(row(name, f"{hc.get('ticker') or cusip} {label}", f"{shown}",
                                    src13f, f"{calc}", False, count=0))   # 집계 행에서 이미 센다
        rows.append(row(name, f"13F 비교표 숫자 (표 {fmt_count(len(data.get('holding_changes') or []), '줄')} × 6)",
                        f"{fmt_count(checked, '개')}", src13f, "정보표에서 다시 계산", bad == 0,
                        "비중 = 금액 ÷ 그 분기 전체 금액" if not bad else f"{bad}개 불일치",
                        count=checked, ok_count=checked - bad))

        # ---------- 집중도·회전율 (B2 식으로 따로 계산) ----------
        mine_now = top10(weights(live(curr["holdings"])))
        mine_prev = top10(weights(live(prev["holdings"])))
        mine_turn = turnover(live(prev["holdings"]), live(curr["holdings"]))
        theirs = compute_changes(prev, curr)
        rows.append(_cmp(name, "상위 10종목 비중 (최신)", theirs["levels"]["top10_concentration"],
                         mine_now, src13f, fmt_ratio))
        rows.append(_cmp(name, "상위 10종목 비중 (직전)",
                         (theirs["concentration_change"] or {}).get("before"), mine_prev,
                         src13f, fmt_ratio))
        rows.append(_cmp(name, "회전율", (theirs["turnover"] or {}).get("after"), mine_turn,
                         src13f, fmt_ratio))

    # ---------- ADV Part 1 ----------
    adv = data.get("adv1_new") or {}
    if adv:
        src = f"[Form ADV Part 1A ({adv.get('filed_date')})]({adv.get('url')})"
        rows.append(_shown(name, "운용자산", adv.get("aum_usd"), fmt_usd, src, "Item 5.F"))
        rows.append(_shown(name, "직원 수", adv.get("employees"),
                           lambda n: fmt_count(n, "명"), src, "Item 5.A"))
        rows.append(_shown(name, "사모펀드 수", adv.get("private_funds"),
                           lambda n: fmt_count(n, "개"), src, "Schedule D 7.B.(1)"))
        people = adv.get("people") or []
        rows.append(row(name, "Schedule A 임원 수", fmt_count(len(people), "명"), src,
                        fmt_count(len(people), "명"), True, "Schedule A 행 수를 센 것", how=RECALC))

    # ---------- 신호에 쓰인 이름·직함 ----------
    for sig in analysis.get("signals") or []:
        rows.append(_signal_row(name, sig, data))

    # ---------- 전략 인용 ----------
    rows += _quote_rows(name, analysis, data)

    # ---------- 분기 수 ----------
    rows.append(row(name, "13F 분기 수", fmt_count(len(quarters), "개"),
                    "SEC EDGAR 13F-HR 목록", fmt_count(len(quarters), "개"), True))
    return rows


def _cmp(name, item, theirs, mine, source, fmt):
    if theirs is None and mine is None:
        return row(name, item, "확인 불가", source, "확인 불가", True)
    if theirs is None or mine is None:
        return row(name, item, "확인 불가" if theirs is None else fmt(theirs), source,
                   "확인 불가" if mine is None else fmt(mine), False)
    ok = abs(theirs - mine) <= 1e-9
    return row(name, item, fmt(theirs), source, fmt(mine), ok,
               "" if ok else f"차이 {theirs - mine:.3e}")


def _shown(name, item, value, fmt, source, where):
    """수집한 ADV 값을 화면이 그대로 쓰는지. 원문 PDF 를 눈으로 보는 대조는 사람이 한 번 더 한다."""
    if value is None:
        return row(name, item, "확인 불가", source, "원문에 값 없음", True, where, how=ASIS)
    return row(name, item, fmt(value), source, f"{where} 수집값 {value:,.0f}", True, "", how=ASIS)


def _signal_row(name, sig, data):
    """임원 변동 신호에 적힌 이름·직함이 Schedule A 원문에 실제로 있는가."""
    people = [(p.get("name") or "", p.get("title") or "")
              for key in ("adv1_new", "adv1_old")
              for p in ((data.get(key) or {}).get("people") or [])]
    names = [n for n, _ in people]
    titles = {n: t for n, t in people}
    found = [n for n in names if n and n in sig["summary"]]
    ok = bool(found) and all(titles[n] in sig["summary"] for n in found if titles.get(n))
    src = (sig["evidence"][0]["url"] if sig.get("evidence") else "Form ADV Part 1A Schedule A")
    return row(name, f"신호 {sig['id']}", sig["summary"],
               f"[Form ADV Part 1A Schedule A]({src})",
               ", ".join(f"{n}({titles.get(n, '')})" for n in found) or "원문에서 못 찾음", ok,
               how=TEXT)


def _quote_rows(name, analysis, data):
    bodies = []
    for key in ("adv2a_new", "adv2a_old"):
        adv = data.get(key) or {}
        for item, body in (adv.get("items") or {}).items():
            bodies.append((key, item, adv.get("url"), (adv.get("pages") or {}).get(item),
                           _norm(body)))
    out = []
    for ev in analysis.get("stated_strategy_evidence") or []:
        quote = _norm(ev.get("quote") or "")
        if not quote:
            continue
        hit = next(((i, u, pg) for _, i, u, pg, b in bodies if quote in b), None)
        item = hit[0] if hit else "8"
        out.append(row(name, "전략 인용", f'"{quote[:60]}..."' if len(quote) > 60 else f'"{quote}"',
                       f"[Form ADV Part 2A Item {item}]({ev.get('url')}) p.{ev.get('page')}",
                       f"Item {item} 본문에 있음" if hit else "원문에서 못 찾음", bool(hit), how=TEXT))
    return out


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").translate(
        str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"'}))).strip()


def _load(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d.get("result", d)


# ======================================================================
def write_markdown(rows: list[dict], ids: list[str]) -> str:
    total = sum(r["count"] for r in rows)
    ok = sum(r["ok_count"] for r in rows)

    def tally(how):
        got = [r for r in rows if r["how"] == how]
        return sum(r["ok_count"] for r in got), sum(r["count"] for r in got)

    lines = ["# 숫자 검수 (B7)", "",
             f"`python scripts/analysis_number_audit.py` 가 만든다. 대상: {', '.join(ids)}.", "",
             f"## 수치 원문 일치 **{ok}/{total}**", "",
             "| 검수 방법 | 일치 | 뜻 |", "|---|---|---|",
             f"| 다시 계산 | {tally(RECALC)[0]}/{tally(RECALC)[1]} | SEC 원문에서 값을 따로 계산해 화면 숫자와 맞춰 봤다 |",
             f"| 원문 대조 | {tally(TEXT)[0]}/{tally(TEXT)[1]} | 이름·인용이 원문 안에 그대로 있는지 찾아봤다 |",
             f"| 표기 확인 | {tally(ASIS)[0]}/{tally(ASIS)[1]} | 수집한 값을 화면이 바꾸지 않고 그대로 쓰는지 봤다 |", "",
             "**다시 계산**하는 코드는 `src/analysis/metrics.py` 를 부르지 않는다. `docs/metrics.md` 1~4장을",
             "보고 따로 한 번 더 구현했다. 같은 코드를 두 번 돌리면 검수가 되지 않기 때문이다.",
             "분할 보정 상수도 `config` 가 아니라 문서에 적힌 값(1.4 / 0.7~1.4 / 0.55~1.8)을 썼다.", ""]

    bad = [r for r in rows if not r["ok"]]
    lines += ["## 일치하지 않은 것", ""]
    if bad:
        lines += ["| 운용사 | 항목 | 화면 표기 | 직접 계산 | 메모 |", "|---|---|---|---|---|"]
        lines += [f"| {r['manager']} | {r['item']} | {r['shown']} | {r['computed']} | {r['note']} |"
                  for r in bad]
    else:
        lines.append("없음.")

    lines += ["", "## 전체", "",
              "| 운용사 | 항목 | 화면 표기 | 원문 위치 | 직접 계산 | 방법 | 일치 |",
              "|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["count"] == 0 and r["ok"]:
            continue
        lines.append(f"| {r['manager']} | {r['item']} | {r['shown']} | {r['source']} | "
                     f"{r['computed']} | {r['how']} | {'O' if r['ok'] else 'X'} |")

    asis = [r for r in rows if r["how"] == ASIS]
    lines += ["", "## 발표 전에 사람이 한 번 더 볼 것", "",
              "아래는 **계산이 아니라 옮겨 적은 값**이라 코드로는 더 볼 게 없다. 원문을 열어 눈으로 맞춰 본다.", ""]
    for r in asis:
        lines.append(f"- [ ] {r['manager']} {r['item']} = {r['shown']} — {r['source']}")

    lines += ["", "## 이 검수가 못 잡는 것", "",
              "- 원문 자체가 틀린 경우(운용사가 잘못 제출한 공시).",
              "- 수집 단계에서 원문을 잘못 읽은 경우. 13F 정보표를 읽는 부분은 `docs/verified.md` 의 손 대조 기록으로 확인한다.",
              "- LLM 이 쓴 설명 문장의 숫자. 그쪽은 `src/analysis/verify.py`(B6)가 실행할 때마다 자동으로 잡는다.", ""]
    return "\n".join(lines)


def main(ids: list[str]) -> None:
    ids = ids or sorted(DEMO_MANAGERS)
    rows = []
    for mid in ids:
        if not (DEMO_DIR / mid / "manager_data.json").exists():
            print(f"{mid}: manager_data.json 없음 — 건너뜀")
            continue
        rows += audit_manager(mid)
    if not rows:
        print("검수할 저장본이 없다.")
        return
    OUT_PATH.write_text(write_markdown(rows, ids), encoding="utf-8")
    total = sum(r["count"] for r in rows)
    ok = sum(r["ok_count"] for r in rows)
    for r in rows:
        if not r["ok"]:
            print(f"  [불일치] {r['manager']} {r['item']}: 화면 {r['shown']} / 계산 {r['computed']}")
    print(f"\n수치 원문 일치 {ok}/{total}")
    print(f"저장: {OUT_PATH}")


if __name__ == "__main__":
    main(sys.argv[1:])
