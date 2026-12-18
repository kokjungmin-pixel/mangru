"""숫자 검수 스크립트의 '따로 구현한 계산' (Data 문서 B7).

이 계산은 metrics.py 를 부르지 않고 docs/metrics.md 를 보고 다시 쓴 것이라,
같은 손 계산 예시(5장)로 따로 시험한다.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

from src.config import ROOT

_spec = importlib.util.spec_from_file_location(
    "analysis_number_audit", ROOT / "scripts" / "analysis_number_audit.py")
A = importlib.util.module_from_spec(_spec)
sys.modules["analysis_number_audit"] = A
_spec.loader.exec_module(A)


def h(cusip, shares, price, so=None, partial=False, etf=False):
    return {"cusip": cusip, "issuer": cusip, "shares": float(shares),
            "value_usd": float(shares) * float(price), "shares_outstanding": so,
            "shares_outstanding_partial": partial, "is_etf": etf}


# docs/metrics.md 5장 손 계산 예시
PREV = [h("A", 100, 10), h("B", 50, 20)]
CURR = [h("A", 100, 12), h("B", 25, 20), h("C", 10, 40)]


def test_turnover_matches_hand_example():
    assert A.turnover(PREV, CURR) == pytest.approx(400 / 2050, abs=1e-6)   # 19.5%


def test_weights_match_hand_example():
    w = A.weights(CURR)
    assert w["A"] == pytest.approx(1200 / 2100, abs=1e-9)
    assert w["B"] == pytest.approx(500 / 2100, abs=1e-9)
    assert w["C"] == pytest.approx(400 / 2100, abs=1e-9)


def test_passive_top10_matches_hand_example():
    # passive 금액 A 1,200 · B 1,000 → 합 2,200. 종목이 10개 미만이라 전부 더한다
    assert A.passive_top10(PREV, CURR) == pytest.approx(1.0, abs=1e-9)


def test_price_only_move_is_no_turnover():
    prev, curr = [h("A", 100, 10)], [h("A", 100, 12)]
    assert A.turnover(prev, curr) == pytest.approx(0.0, abs=1e-12)


def test_two_for_one_split_is_not_a_trade():
    """2대1 분할(k=2, 주가 10 → 5.5)은 매매로 잡히지 않는다."""
    prev = [h("A", 100, 10, so=1_000_000)]
    curr = [h("A", 200, 5.5, so=2_000_000)]
    assert A.adjusted_prev_shares(prev[0], curr[0]) == pytest.approx(200.0)
    assert A.turnover(prev, curr) == pytest.approx(0.0, abs=1e-12)


def test_price_jump_without_shares_outstanding_is_excluded():
    """발행주식 수가 없고 주가가 10 → 4면 그 종목은 매매 계산에서 빠진다."""
    prev, curr = [h("A", 100, 10)], [h("A", 100, 4)]
    assert A.adjusted_prev_shares(prev[0], curr[0]) is None
    assert A.turnover(prev, curr) == pytest.approx(0.0, abs=1e-12)


def test_etf_is_removed():
    rows = [h("A", 1, 1), h("E", 1, 1, etf=True)]
    assert [x["cusip"] for x in A.live(rows)] == ["A"]


def test_top10_takes_ten_biggest():
    w = {str(i): float(i) for i in range(1, 13)}            # 1..12
    assert A.top10(w) == pytest.approx(sum(range(3, 13)))   # 큰 쪽 10개 = 3..12


# ---------- 집계 ----------
def test_markdown_counts_every_number_not_every_row():
    rows = [A.row("M", "표", "348개", "src", "다시 계산", True, count=348),
            A.row("M", "운용자산", "$1B", "src", "수집값", True, how=A.ASIS)]
    md = A.write_markdown(rows, ["demo1"])
    assert "수치 원문 일치 **349/349**" in md
    assert "| 다시 계산 | 348/348 |" in md


def test_markdown_lists_mismatches():
    rows = [A.row("M", "회전율", "8.8%", "src", "9.1%", False, "차이 3e-2")]
    md = A.write_markdown(rows, ["demo1"])
    assert "## 일치하지 않은 것" in md and "9.1%" in md and "없음." not in md
