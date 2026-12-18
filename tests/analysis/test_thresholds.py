"""기준값 계산 테스트 (Data 문서 B5). 대량 계산용 벡터 식이 metrics.compute_changes 와 같은 값을 내는지 확인."""
import importlib.util
import random
from pathlib import Path

import pandas as pd
import pytest

from src.analysis import metrics as m

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("analysis_compute_thresholds",
                                               ROOT / "scripts" / "analysis_compute_thresholds.py")
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)


def frame(cik, rows):
    return pd.DataFrame([{"CIK": cik, "PERIODOFREPORT": "x", "CUSIP": c, "VALUE_USD": s * p, "SSHPRNAMT": s}
                         for c, s, p in rows])


def quarter(rows):
    return {"period": "x", "holdings": [
        {"cusip": c, "value_usd": s * p, "shares": s, "issuer": c, "ticker": c, "issuer_cik": "1", "sic": "7372",
         "shares_outstanding": None, "shares_outstanding_partial": False, "is_etf": False} for c, s, p in rows]}


def test_hand_example_matches_docs():
    prev = frame("1", [("A", 100, 10), ("B", 50, 20)])
    curr = frame("1", [("A", 100, 12), ("B", 25, 20), ("C", 10, 40)])
    r = T.pair_metrics(prev, curr).iloc[0]
    assert r.turnover == pytest.approx(0.1951220, abs=1e-6)
    assert r.concentration_change == pytest.approx(0.0, abs=1e-9)
    assert r.n_prev == 2 and r.n_now == 3


@pytest.mark.parametrize("seed", range(20))
def test_vector_matches_compute_changes(seed):
    rnd = random.Random(seed)
    names = [f"S{i}" for i in range(rnd.randint(3, 25))]
    prev_rows, curr_rows = [], []
    for nm in names:
        p = rnd.uniform(5, 200)
        if rnd.random() < 0.85:
            prev_rows.append((nm, rnd.randint(1, 1000), p))
        if rnd.random() < 0.85:
            jump = rnd.choice([1, 1, 1, rnd.uniform(0.3, 3.0)])           # 가끔 주가 급변
            curr_rows.append((nm, rnd.randint(1, 1000), p * jump * rnd.uniform(0.8, 1.2)))
    if not prev_rows or not curr_rows:
        pytest.skip("빈 분기")
    vec = T.pair_metrics(frame("9", prev_rows), frame("9", curr_rows)).iloc[0]
    ref = m.compute_changes(quarter(prev_rows), quarter(curr_rows))
    assert vec.turnover == pytest.approx(ref["turnover"]["after"], abs=1e-9)
    assert vec.concentration_change == pytest.approx(ref["concentration_change"]["magnitude"], abs=1e-9)
    assert vec.top10_now == pytest.approx(ref["concentration_change"]["after"], abs=1e-9)


def test_managers_only_in_one_quarter_are_dropped():
    prev = pd.concat([frame("1", [("A", 1, 1)]), frame("2", [("A", 1, 1)])])
    curr = frame("1", [("A", 1, 1)])
    assert list(T.pair_metrics(prev, curr)["CIK"]) == ["1"]


def test_position_filter():
    df = pd.DataFrame({"n_prev": [9, 10, 10, 1500], "n_now": [10, 10, 1499, 20]})
    assert list(T.keep_for_distribution(df)) == [False, True, True, False]


def test_quantiles_shape():
    q = T.quantiles(list(range(1000)) + [float("nan")])
    assert len(q) == 101 and q[0] == 0 and q[-1] == 999


def test_debate_rate_counts_alerts_and_history():
    qs = {k: [i / 100 for i in range(101)] for k in ("concentration_change", "turnover")}
    hist = [{"CIK": c, "period": f"P{i}", "concentration_change": 0.1, "turnover": 0.1}
            for c in ("a", "b", "c") for i in range(5)]
    now = [{"CIK": "a", "period": "P9", "concentration_change": 0.96, "turnover": 0.1},   # 경보 → 토론
           {"CIK": "b", "period": "P9", "concentration_change": 0.92, "turnover": 0.93},  # 관찰 2개 → 토론
           {"CIK": "c", "period": "P9", "concentration_change": 0.92, "turnover": 0.1}]   # 관찰 1개
    r = T.debate_rate(pd.DataFrame(hist + now), qs)
    assert (r["n"], r["with_alert"], r["with_watch"], r["debate"]) == (3, 1, 2, 2)


# ---------- 업종·규모 (B5 계산 5) ----------
def test_sample_is_reproducible_and_filtered():
    rows = []
    for c in range(30):
        n = 5 if c < 5 else 12                                        # 앞 5곳은 10종목 미만 → 제외
        rows += [(str(c), f"S{i}", 10, 10) for i in range(n)]
    df = pd.DataFrame(rows, columns=["CIK", "CUSIP", "SSHPRNAMT", "VALUE_USD"])
    a = T.sample_managers(df, df, n=10)
    assert a == T.sample_managers(df, df, n=10) and len(a) == 10
    assert not set(a) & {"0", "1", "2", "3", "4"}


def test_cusips_cover_each_manager():
    df = pd.DataFrame({"CIK": ["1"] * 4 + ["2"] * 2, "CUSIP": ["A", "B", "C", "D", "E", "F"],
                       "VALUE_USD": [60, 30, 6, 4, 1000, 1], "SSHPRNAMT": [1] * 6})
    # 운용사 1: 60+30+6 = 96% < 98% 라 D 까지, 운용사 2: E 만으로 99.9%
    assert T.cusips_to_enrich(df, df, ["1", "2"], cover=0.98) == ["A", "B", "C", "D", "E"]
    assert T.cusips_to_enrich(df, df, ["1", "2"], cover=0.95) == ["A", "B", "C", "E"]


def test_sector_size_rows_use_compute_changes():
    prev = frame("1", [("A", 100, 10), ("B", 50, 20)] + [(f"X{i}", 1, 1) for i in range(10)])
    curr = frame("1", [("A", 100, 12), ("B", 25, 20), ("C", 10, 40)] + [(f"X{i}", 1, 1) for i in range(10)])
    big = {"issuer_cik": "1", "sic": "7372", "shares_outstanding": 1e12}
    info = {c: big for c in ["A", "B"] + [f"X{i}" for i in range(10)]}
    info["C"] = {"issuer_cik": "2", "sic": "3674", "shares_outstanding": 1e6}
    df = T.sector_size_rows(prev, curr, "P", "C", ["1"], info, info)
    r = df.iloc[0]
    assert r.size_shift > 0 and r.sector_shift > 0 and r.small_cap_weight > 0
    assert r.mapping_rate == pytest.approx(1.0)
    # 토론 대상 비율을 같은 표본에서 견주려면 집중도·회전율도 같이 있어야 한다
    assert r.concentration_change >= 0 and r.turnover >= 0
