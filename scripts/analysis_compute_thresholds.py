"""기준값 보정 (Data · 김지유, Data 문서 B5) → data_cache/thresholds.json

전체 13F 운용사의 분기 변화폭 분포를 만들어 "상위 5%·10%" 판정에 쓴다.
배포 서버는 결과 파일만 읽는다. 이 스크립트는 로컬에서 한 번 돌린다(13F 데이터셋이 있어야 함).

실행:  python scripts/analysis_compute_thresholds.py                 # 집중도·회전율 분포 + 보정 확인
       python scripts/analysis_compute_thresholds.py --dry-run       # thresholds.json 을 쓰지 않고 숫자만 본다
       python scripts/analysis_compute_thresholds.py --sector-size --estimate   # 업종·규모: 예상 시간만
       python scripts/analysis_compute_thresholds.py --sector-size   # 업종·규모 분포를 thresholds.json 에 추가

지금 하는 것 (B5 계산 1~4)
1. 이웃한 두 분기씩 운용사(CIK)마다 concentration_change, turnover 를 계산한다. 계산식은 docs/metrics.md 와 같고,
   이 규모에서는 발행주식 수가 없어 분할 보정은 2번 규칙(가격 급변 → 매매 없음)만 쓴다. ETF 여부도 몰라 빼지 않는다.
2. 두 분기 중 하나라도 보유 종목이 MIN_POSITIONS 미만이거나 INDEX_LIKE_MIN_POSITIONS 이상인 운용사는 뺀다.
3. 모든 (운용사, 분기 쌍) 관측값으로 0~100 백분위 101개(quantiles)를 만든다.
4. 수준 분포 levels.top10_concentration: 가장 최근 분기.

--sector-size (B5 계산 5): 가장 최근 두 분기만, 분포에 들어가는 운용사 중 무작위 1,000곳(seed 42),
그 운용사들의 CUSIP 을 금액 큰 순으로 전체 금액의 95%까지 enrich_cusips 에 넣고, compute_changes 로
sector_shift·size_shift 변화폭과 small_cap_weight 수준을 구한다. 결과는 이미 있는 thresholds.json 에 더한다.

보정 확인: 가장 최근 분기 쌍에서 13F 신호(집중도·회전율)만으로 debate_required 가 되는 운용사 비율.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402

_load = None


def _loader():
    """scripts/analysis_load_13f.py 의 load_quarter 를 가져온다."""
    global _load
    if _load is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "analysis_load_13f", Path(__file__).resolve().parent / "analysis_load_13f.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _load = mod
    return _load


TOP_N = 10
OBS_PATH = config.RAW_DIR / "13f" / "threshold_observations.csv"


# ======================================================================
# 두 분기 → 운용사별 지표 (벡터 계산, docs/metrics.md 와 같은 식)
# ======================================================================
def _clean(q: pd.DataFrame) -> pd.DataFrame:
    q = q[(q["VALUE_USD"] > 0) & (q["SSHPRNAMT"] > 0)][["CIK", "CUSIP", "VALUE_USD", "SSHPRNAMT"]]
    return q.groupby(["CIK", "CUSIP"], as_index=False).sum()


def pair_metrics(prev: pd.DataFrame, curr: pd.DataFrame) -> pd.DataFrame:
    """load_quarter 결과 두 개 → 운용사별 한 줄
    (CIK, n_prev, n_now, top10_prev, top10_now, concentration_change, turnover)."""
    p, c = _clean(prev), _clean(curr)
    t = p.merge(c, on=["CIK", "CUSIP"], how="outer", suffixes=("_p", "_c"))
    t = t[t["CIK"].isin(set(p["CIK"]) & set(c["CIK"]))]          # 두 분기 모두 낸 운용사만
    for col in ("VALUE_USD_p", "SSHPRNAMT_p", "VALUE_USD_c", "SSHPRNAMT_c"):
        t[col] = t[col].fillna(0.0)
    in_p, in_c = t["SSHPRNAMT_p"] > 0, t["SSHPRNAMT_c"] > 0
    price_p = np.where(in_p, t["VALUE_USD_p"] / t["SSHPRNAMT_p"].where(in_p, 1), np.nan)
    price_c = np.where(in_c, t["VALUE_USD_c"] / t["SSHPRNAMT_c"].where(in_c, 1), np.nan)

    # 분할 보정 2번 규칙: 두 분기 모두 있는데 주가가 0.55배 미만·1.8배 초과로 변하면 매매가 없었던 것으로
    ratio = np.where(in_p & in_c, price_c / price_p, 1.0)
    jump = in_p & in_c & ((ratio < config.PRICE_JUMP_BAND[0]) | (ratio > config.PRICE_JUMP_BAND[1]))
    shares_p = np.where(jump, t["SSHPRNAMT_c"], t["SSHPRNAMT_p"])

    passive = np.where(in_p & in_c, shares_p * price_c, np.where(in_p, t["VALUE_USD_p"], 0.0))
    delta = t["SSHPRNAMT_c"].to_numpy() - shares_p
    buys = np.where(delta > 0, delta * np.nan_to_num(price_c), 0.0)
    sells = np.where(delta < 0, -delta * np.nan_to_num(price_p), 0.0)
    t = t.assign(passive=passive, buys=buys, sells=sells, in_p=in_p, in_c=in_c)

    g = t.groupby("CIK")
    out = pd.DataFrame({
        "n_prev": g["in_p"].sum(), "n_now": g["in_c"].sum(),
        "V_prev": g["VALUE_USD_p"].sum(), "V_now": g["VALUE_USD_c"].sum(),
        "P_sum": g["passive"].sum(), "buys": g["buys"].sum(), "sells": g["sells"].sum(),
    })
    out["top10_prev"] = _top_share(t, "VALUE_USD_p", out["V_prev"])
    out["top10_now"] = _top_share(t, "VALUE_USD_c", out["V_now"])
    out["top10_passive"] = _top_share(t, "passive", out["P_sum"])
    out["concentration_change"] = (out["top10_now"] - out["top10_passive"]).abs()
    avg_v = (out["V_prev"] + out["V_now"]) / 2
    out["turnover"] = np.minimum(out["buys"], out["sells"]) / avg_v.where(avg_v > 0)
    return out.reset_index()[["CIK", "n_prev", "n_now", "top10_prev", "top10_now",
                              "concentration_change", "turnover"]]


def _top_share(t: pd.DataFrame, col: str, total: pd.Series) -> pd.Series:
    top = (t[t[col] > 0].sort_values(col, ascending=False).groupby("CIK")[col]
           .apply(lambda s: s.head(TOP_N).sum()))
    return (top / total.where(total > 0)).reindex(total.index).fillna(0.0)


def keep_for_distribution(df: pd.DataFrame) -> pd.Series:
    lo, hi = config.MIN_POSITIONS, config.INDEX_LIKE_MIN_POSITIONS
    return (df["n_prev"] >= lo) & (df["n_now"] >= lo) & (df["n_prev"] < hi) & (df["n_now"] < hi)


def quantiles(values) -> list[float]:
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    return [float(x) for x in np.percentile(v, range(101))]


# ======================================================================
# 보정 확인: 가장 최근 쌍에서 13F 신호만으로 토론 대상이 되는 비율
# ======================================================================
def debate_rate(obs: pd.DataFrame, qs: dict[str, list[float]]) -> dict:
    from src.analysis.signals import percentile_of
    periods = sorted(obs["period"].unique())
    latest = periods[-1]
    hist = obs[obs["period"] < latest].sort_values("period")
    now = obs[obs["period"] == latest].set_index("CIK")

    alerts = watches = debate = 0
    for cik, row in now.iterrows():
        h = hist[hist["CIK"] == cik].tail(12) if cik in set(hist["CIK"]) else hist.iloc[0:0]
        n_alert = n_watch = 0
        for m in ("concentration_change", "turnover"):
            pct = percentile_of(row[m], qs[m])
            if pct >= config.ALERT_PERCENTILE:
                n_alert += 1
            elif pct >= config.WATCH_PERCENTILE:
                past = h[m].dropna()
                if len(past) >= config.MIN_HISTORY_CHANGES and row[m] > past.max():
                    n_watch += 1
        alerts += n_alert > 0
        watches += n_watch > 0
        debate += (n_alert >= 1) or (n_watch >= 2)
    n = len(now)
    return {"period": latest, "n": n, "with_alert": alerts, "with_watch": watches, "debate": debate,
            "debate_rate": debate / n if n else None}


# ======================================================================
def main(dry_run: bool) -> None:
    L = _loader()
    periods = _available_periods(L)
    if len(periods) < 2:
        print("13F 분기가 2개 미만. 먼저 python scripts/analysis_load_13f.py download")
        return
    print(f"분기 {len(periods)}개: {periods[0]} ~ {periods[-1]} (변화 {len(periods) - 1}개)")

    rows, prev = [], None
    for per in periods:
        print(f"  {per} 읽는 중...", end="", flush=True)
        cur = L.load_quarter(per)
        print(f" {len(cur):,}줄")
        if prev is not None:
            m = pair_metrics(prev, cur)
            m.insert(1, "period", per)
            rows.append(m)
        prev = cur
    obs = pd.concat(rows, ignore_index=True)
    OBS_PATH.parent.mkdir(parents=True, exist_ok=True)
    obs.to_csv(OBS_PATH, index=False)

    kept = obs[keep_for_distribution(obs)]
    print(f"\n관측 {len(obs):,}개 중 분포에 쓰는 것 {len(kept):,}개 "
          f"(보유 {config.MIN_POSITIONS}종목 미만·{config.INDEX_LIKE_MIN_POSITIONS}종목 이상 제외)")
    qs = {m: quantiles(kept[m]) for m in ("concentration_change", "turnover")}
    latest = kept[kept["period"] == periods[-1]]
    level_q = quantiles(latest["top10_now"])
    for m, q in qs.items():
        print(f"  {m:22} p50={q[50]:.4f}  p90={q[90]:.4f}  p95={q[95]:.4f}  p99={q[99]:.4f}")
    print(f"  top10_concentration 수준({periods[-1]}) p05={level_q[5]:.3f} p50={level_q[50]:.3f} p95={level_q[95]:.3f}")

    rate = debate_rate(kept, qs)
    print(f"\n보정 확인 ({rate['period']}, 운용사 {rate['n']:,}곳, 13F 집중도·회전율만):")
    print(f"  경보 있는 곳 {rate['with_alert']:,} / 관찰 있는 곳 {rate['with_watch']:,} / "
          f"토론 대상 {rate['debate']:,} → {rate['debate_rate']:.1%}")

    window = f"{periods[0]}~{periods[-1]} 보고 분기 ({len(periods) - 1}개 변화)"
    th = {
        "computed_at": date.today().isoformat(), "window": window,
        "note": "집중도·회전율은 전체 13F 분포(B5). 업종·규모는 종목 식별 전이라 아직 없음.",
        "metrics": {m: {"mode": "distribution", "p90": q[90], "p95": q[95], "quantiles": q, "n": int(len(kept))}
                    for m, q in qs.items()},
        "levels": {"top10_concentration": {"mode": "distribution", "p05": level_q[5], "p50": level_q[50],
                                           "p95": level_q[95], "quantiles": level_q, "n": int(len(latest))}},
        "calibration": rate,
    }
    if dry_run:
        print("\n--dry-run: thresholds.json 은 그대로 둠")
        return
    config.THRESHOLDS_PATH.write_text(json.dumps(th, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장: {config.THRESHOLDS_PATH}")


# ======================================================================
# 업종·규모 (B5 계산 5)
# ======================================================================
SAMPLE_N = 1000
SAMPLE_SEED = 42
VALUE_COVER = 0.98                  # 운용사마다 금액의 98%를 덮는 종목까지 식별 (12/4 변경, 아래 설명)
SEC_PER_SEC = 5                     # SEC 요청 초당 5회 (Data 문서)


def sample_managers(prev: pd.DataFrame, curr: pd.DataFrame, n: int = SAMPLE_N, seed: int = SAMPLE_SEED) -> list[str]:
    import random
    m = pair_metrics(prev, curr)
    pool = sorted(m.loc[keep_for_distribution(m), "CIK"].astype(str))
    random.seed(seed)
    return sorted(random.sample(pool, min(n, len(pool))))


def cusips_to_enrich(prev: pd.DataFrame, curr: pd.DataFrame, ciks: list[str], cover: float = VALUE_COVER) -> list[str]:
    """운용사마다(두 분기 각각) 금액 큰 순으로 cover 까지의 종목을 모은 합집합.
    처음(12/4)에는 표본 전체 금액의 95%를 덮는 방식이었는데, 그러면 작은 종목이 많은 운용사가
    매핑률 95%를 못 넘어 1,000곳 중 업종 154곳·규모 79곳만 계산됐다. 그래서 운용사 단위로 바꿨다."""
    out: set[str] = set()
    for q in (_clean(prev), _clean(curr)):
        q = q[q["CIK"].astype(str).isin(set(ciks))].sort_values(["CIK", "VALUE_USD"], ascending=[True, False])
        total = q.groupby("CIK")["VALUE_USD"].transform("sum")
        before = q.groupby("CIK")["VALUE_USD"].cumsum() - q["VALUE_USD"]      # 이 종목 앞까지의 누적
        out |= set(q.loc[before / total < cover, "CUSIP"])
    return sorted(out)


def to_quarter(df: pd.DataFrame, period: str, info: dict) -> dict:
    """한 운용사의 load_quarter 행 → compute_changes 가 받는 QuarterHoldings 모양."""
    holdings = []
    for r in df.itertuples():
        i = info.get(r.CUSIP) or {}
        holdings.append({"cusip": r.CUSIP, "issuer": r.CUSIP, "value_usd": float(r.VALUE_USD),
                         "shares": float(r.SSHPRNAMT), "ticker": i.get("ticker"),
                         "issuer_cik": i.get("issuer_cik"), "sic": i.get("sic"),
                         "shares_outstanding": i.get("shares_outstanding"),
                         "shares_outstanding_partial": bool(i.get("shares_outstanding_partial")),
                         "is_etf": bool(i.get("is_etf"))})
    return {"period": period, "holdings": holdings}


def sector_size_rows(prev, curr, p_per, c_per, ciks, info_prev, info_curr) -> pd.DataFrame:
    from src.analysis.metrics import compute_changes
    prev, curr = _clean(prev), _clean(curr)
    gp, gc = dict(tuple(prev.groupby("CIK"))), dict(tuple(curr.groupby("CIK")))
    rows = []
    for cik in ciks:
        if cik not in gp or cik not in gc:
            continue
        r = compute_changes(to_quarter(gp[cik], p_per, info_prev), to_quarter(gc[cik], c_per, info_curr))
        rows.append({"CIK": cik,
                     "sector_shift": (r["sector_shift"] or {}).get("magnitude"),
                     "size_shift": (r["size_shift"] or {}).get("magnitude"),
                     "concentration_change": (r.get("concentration_change") or {}).get("magnitude"),
                     "turnover": (r.get("turnover") or {}).get("magnitude"),
                     "small_cap_weight": r["levels"]["small_cap_weight"],
                     "mapping_rate": r["coverage"]["mapping_rate_now"],
                     "size_coverage": r["coverage"]["size_coverage_now"]})
    return pd.DataFrame(rows)


def main_sector_size(estimate_only: bool) -> None:
    L = _loader()
    periods = _available_periods(L)
    p_per, c_per = periods[-2], periods[-1]
    prev, curr = L.load_quarter(p_per), L.load_quarter(c_per)
    ciks = sample_managers(prev, curr)
    cusips = cusips_to_enrich(prev, curr, ciks)
    est_min = len(cusips) * 2 / SEC_PER_SEC / 60
    print(f"{p_per} → {c_per}: 표본 운용사 {len(ciks):,}곳, 운용사마다 금액 {VALUE_COVER:.0%}를 덮는 고유 CUSIP {len(cusips):,}개")
    print(f"예상 시간: CUSIP {len(cusips):,} × 발행사당 SEC 요청 2번 ÷ 초당 {SEC_PER_SEC}회 ≈ {est_min:.0f}분 (이미 받은 것은 건너뜀)")
    if estimate_only:
        print("--estimate: 여기서 멈춤. 위 숫자를 PM에게 알려 decisions.md 에 적는다.")
        return

    from src.analysis.securities import enrich_cusips
    as_prev, as_curr = str(L.period_end(p_per).date()), str(L.period_end(c_per).date())
    print(f"\n종목 식별 {as_prev} ...", flush=True)
    info_prev = enrich_cusips(cusips, as_prev)
    print(f"종목 식별 {as_curr} ...", flush=True)
    info_curr = enrich_cusips(cusips, as_curr)

    df = sector_size_rows(prev, curr, p_per, c_per, ciks, info_prev, info_curr)
    df.to_csv(config.RAW_DIR / "13f" / "threshold_sector_size.csv", index=False)
    th = json.loads(config.THRESHOLDS_PATH.read_text(encoding="utf-8"))
    window = f"{p_per}→{c_per} 한 분기 쌍, 무작위 {len(ciks):,}곳(seed {SAMPLE_SEED}), 운용사마다 금액 {VALUE_COVER:.0%} 종목만 식별"
    print(f"\n표본 {len(df):,}곳 중 매핑률 {config.MIN_MAPPING_RATE:.0%} 이상 {int((df['mapping_rate'] >= config.MIN_MAPPING_RATE).sum()):,}곳"
          f" (중앙값 {df['mapping_rate'].median():.1%}), 시가총액 확인 {config.MIN_SIZE_COVERAGE:.0%} 이상"
          f" {int((df['size_coverage'] >= config.MIN_SIZE_COVERAGE).sum()):,}곳 (중앙값 {df['size_coverage'].median():.1%})")
    for m in ("sector_shift", "size_shift"):
        v = df[m].dropna()
        if len(v) < 100:
            print(f"  {m}: 계산된 운용사 {len(v)}곳뿐이라 기준값을 만들지 않음 (매핑률·시가총액 확인 비율 미달)")
            continue
        q = quantiles(v)
        th["metrics"][m] = {"mode": "distribution", "p90": q[90], "p95": q[95], "quantiles": q, "n": int(len(v)),
                            "window": window}
        print(f"  {m:12} n={len(v):,}  p50={q[50]:.4f} p90={q[90]:.4f} p95={q[95]:.4f}")
    v = df["small_cap_weight"].dropna()
    if len(v) >= 100:
        q = quantiles(v)
        th["levels"]["small_cap_weight"] = {"mode": "distribution", "p05": q[5], "p50": q[50], "p95": q[95],
                                            "quantiles": q, "n": int(len(v)), "window": window}
        print(f"  small_cap_weight 수준 n={len(v):,}  p05={q[5]:.3f} p50={q[50]:.3f} p95={q[95]:.3f}")
    def _alert(metrics) -> pd.Series:
        """같은 표본에서 그 지표들 중 하나라도 p95 이상이면 True."""
        flag = pd.Series(False, index=df.index)
        for m in metrics:
            t = th["metrics"].get(m)
            if t and t.get("mode") == "distribution":
                flag |= df[m] >= t["p95"]
        return flag

    old_alert = _alert(("concentration_change", "turnover"))
    new_alert = _alert(("sector_shift", "size_shift"))
    both = old_alert | new_alert
    base = th.get("calibration", {}).get("debate_rate")
    print(f"\n표본 {len(df):,}곳을 실제 지표 계산 경로(compute_changes)로 다시 센 것 — 경보만:")
    print(f"  집중도·회전율만      {int(old_alert.sum()):,}곳 = {old_alert.mean():.1%}", end="")
    print(f"   (간이 계산 전체 분포에서는 {base:.1%})" if base is not None else "")
    print(f"  업종·규모만          {int(new_alert.sum()):,}곳 = {new_alert.mean():.1%}")
    print(f"  네 지표 합쳐서       {int(both.sum()):,}곳 = {both.mean():.1%}  ← 분기당 토론 대상(경보 기준)")

    # 경보 기준선을 올리면 비율이 어떻게 되는가 (config.ALERT_PERCENTILE 조정 근거)
    sweep = {}
    for p in (95, 96, 97, 98, 99):
        flag = pd.Series(False, index=df.index)
        for m in ("concentration_change", "turnover", "sector_shift", "size_shift"):
            t = th["metrics"].get(m)
            if t and t.get("quantiles"):
                flag |= df[m] >= t["quantiles"][p]
        sweep[p] = float(flag.mean())
    print("  경보 기준선을 올리면: " + " · ".join(f"p{p} {r:.1%}" for p, r in sweep.items()))

    th["calibration_sector_size"] = {"n": int(len(df)), "alert_rate": float(new_alert.mean()) if len(df) else None,
                                     "alert_rate_old": float(old_alert.mean()) if len(df) else None,
                                     "alert_rate_all": float(both.mean()) if len(df) else None,
                                     "alert_rate_by_percentile": sweep,
                                     "mapping_ok": int((df["mapping_rate"] >= config.MIN_MAPPING_RATE).sum()),
                                     "size_ok": int((df["size_coverage"] >= config.MIN_SIZE_COVERAGE).sum())}
    th["note"] = "집중도·회전율: 전체 13F 분포(B5). 업종·규모·소형주 수준: 최근 분기 쌍 표본(window 참고)."
    config.THRESHOLDS_PATH.write_text(json.dumps(th, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {config.THRESHOLDS_PATH}")


def _available_periods(L) -> list[str]:
    """받은 압축 파일로 덮이는 보고 분기 목록(2023Q2 부터, 마지막 파일 기준으로 제출이 끝난 분기까지)."""
    zips = L.local_zips()
    if not zips:
        return []
    last = L._sort_key(zips[-1].name)            # (연, 월)
    out, y, qn = [], 2023, 2
    while True:
        end_month = qn * 3
        # 분기 말 + 45일(제출 마감)이 마지막 파일 기간 안에 들어와야 그 분기가 다 들어 있다
        due_y, due_m = (y, end_month + 2) if end_month + 2 <= 12 else (y + 1, end_month + 2 - 12)
        if (due_y, due_m) > (last[0], last[1] + 2):
            break
        out.append(f"{y}Q{qn}")
        y, qn = (y, qn + 1) if qn < 4 else (y + 1, 1)
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--sector-size" in args:
        main_sector_size(estimate_only="--estimate" in args)
    else:
        main(dry_run="--dry-run" in args)
