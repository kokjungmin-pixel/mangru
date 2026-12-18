"""검증 에이전트 verify_report (Data 문서 B6)."""
import json

import pytest

from src.analysis import verify as V
from src.analysis.verify import verify_report
from src.config import ROOT

FIXTURES = ROOT / "tests" / "fixtures"


def sig(sid, level="alert", unit="ratio", before=0.12, after=0.27, change=0.15,
        active_change=0.15, percentile=0.97, peer_median=None, summary="집중도 12% → 27% (+15%p)"):
    return {"id": sid, "manager_id": "demo1", "kind": "strategy_drift", "level": level,
            "source_form": "13F", "metric": "top10_concentration", "unit": unit,
            "before": before, "after": after, "change": change, "active_change": active_change,
            "percentile": percentile, "exceeds_own_3y_max": True, "peer_median": peer_median,
            "summary": summary, "explanation": summary, "evidence": []}


def sentence(text, section="changes", kind="fact", signal_ids=("demo1-strategy_drift-1",),
             evidence=None):
    return {"section": section, "text": text, "kind": kind, "signal_ids": list(signal_ids),
            "evidence": list(evidence if evidence is not None else [{"source": "Form 13F 2026Q2",
                                                                     "url": "https://sec.gov/x",
                                                                     "as_of": "2026-06-30",
                                                                     "page": None, "quote": None}])}


def draft_of(*sentences):
    return {"manager_id": "demo1", "period": "2026H2", "as_of": "2026-11-20",
            "sentences": list(sentences), "sources": []}


def debate_of(keep=(1, 2, 1, 1), terminate=(2, 3, 2, 1), status="unexplained",
              signal_id="demo1-strategy_drift-1", unexplained=1):
    parts = ("numbers", "grounds", "rebuttal", "limits")
    return {"manager_id": "demo1", "held": True, "rounds": 2, "keep_args": [], "terminate_args": [],
            "rebuttals": [], "unexplained_count": unexplained,
            "verdicts": [{"signal_id": signal_id, "keep": dict(zip(parts, keep)),
                          "terminate": dict(zip(parts, terminate)), "status": status,
                          "reason": "근거 부족"}],
            "recommendation": "conditional", "options": [], "questions": [], "warnings": [],
            "models": {}}


DATA = {"manager_id": "demo1", "manager_name": "Demo", "adv2a_new": {
    "filed_date": "2026-03-30", "url": "https://sec.gov/adv", "pages": {"8": 8},
    "items": {"8": "BCM\u2019s approach is primarily\n one  of fundamental analysis in evaluating securities."}},
    "adv2a_old": None}


@pytest.fixture(autouse=True)
def no_drift(monkeypatch):
    """6번(저장본 대조)은 기본으로 '같다'로 둔다. 어긋남은 각 테스트에서 따로 만든다."""
    monkeypatch.setattr(V, "detect_signals", lambda data: list(_CURRENT))


_CURRENT: list = []


def run(draft, signals, debate=None, data=None):
    global _CURRENT
    _CURRENT = signals
    analysis = {"manager_id": "demo1", "signals": signals, "debate_required": True,
                "stated_strategy": None, "stated_strategy_evidence": [], "data_checks": [],
                "unavailable": []}
    return verify_report(draft, analysis, debate or debate_of(), data or DATA)


# ---------- 통과 ----------
def test_clean_report_passes():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(sentence("집중도 12% → 27% (+15%p)")), [s])
    assert r == {"passed": True, "failed_step": None, "mismatches": [], "unsupported_idx": [],
                 "uncited_signals": []}


# ---------- 1. 근거 없는 사실 문장 ----------
def test_fact_without_evidence_is_listed_but_still_passes():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(sentence("집중도 12% → 27% (+15%p)", evidence=[])), [s])
    assert r["unsupported_idx"] == [0]
    assert r["passed"] is True and r["mismatches"] == []


def test_opinion_without_evidence_is_fine():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(sentence("비중이 크게 늘었다", kind="opinion", evidence=[])), [s])
    assert r["unsupported_idx"] == [] and r["passed"] is True


# ---------- 2. 숫자 ----------
def test_number_not_in_signals_is_mismatch():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(sentence("집중도 12% → 31% (+15%p)")), [s])
    assert [m["token"] for m in r["mismatches"]] == ["31%"]
    assert r["mismatches"][0]["reason"] == "신호에 없는 숫자"
    assert r["passed"] is False


def test_changes_section_number_does_not_rerun_anything():
    """changes 문장의 숫자는 리포트 조립 코드 문제라 다시 돌려도 안 고쳐진다 → failed_step None."""
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(sentence("집중도 12% → 31%", section="changes")), [s])
    assert r["failed_step"] is None and r["passed"] is False


def test_debate_section_number_reruns_debate():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(sentence("해지 측은 비중 44% 를 들었다", section="debate", kind="opinion",
                              evidence=[])), [s])
    assert r["failed_step"] == "debate"


# ---------- 3. 개수와 점수 ----------
def test_count_token_must_match_report_counts():
    s = sig("demo1-strategy_drift-1")
    ok = run(draft_of(sentence("변화 1건 중 미설명 1건", section="recommendation",
                               kind="opinion", evidence=[])), [s])
    assert ok["mismatches"] == []
    bad = run(draft_of(sentence("변화 4건", section="recommendation", kind="opinion",
                                evidence=[])), [s])
    assert [(m["token"], m["reason"]) for m in bad["mismatches"]] == [("4건", "개수에 없는 숫자")]


def test_score_token_uses_that_sentences_signals():
    s = sig("demo1-strategy_drift-1")
    text = "심판: 유지 측 5점, 해지 측 8점 → 미설명"       # 1+2+1+1 = 5, 2+3+2+1 = 8
    ok = run(draft_of(sentence(text, section="debate", kind="opinion", evidence=[])), [s])
    assert ok["mismatches"] == []
    bad = run(draft_of(sentence("심판: 유지 측 9점", section="debate", kind="opinion",
                                evidence=[])), [s])
    assert [(m["token"], m["reason"]) for m in bad["mismatches"]] == [("9점", "심판 점수에 없는 숫자")]
    assert bad["failed_step"] == "debate"


def test_item_scores_are_allowed_too():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(sentence("근거 3점", section="debate", kind="opinion", evidence=[])), [s])
    assert r["mismatches"] == []


def test_score_of_another_signal_is_not_allowed():
    s = sig("demo1-strategy_drift-1")
    d = debate_of(signal_id="demo1-key_person-9")           # 이 문장의 신호가 아님
    r = run(draft_of(sentence("유지 측 5점", section="debate", kind="opinion", evidence=[])),
            [s], debate=d)
    assert [m["reason"] for m in r["mismatches"]] == ["심판 점수에 없는 숫자"]


# ---------- 4. 인용 ----------
def quote_sentence(quote):
    return sentence("밝힌 전략은 기본적 분석이다", kind="fact", evidence=[
        {"source": "Form ADV Part 2A Item 8", "url": "https://sec.gov/adv", "as_of": "2026-03-30",
         "page": 8, "quote": quote}])


def test_quote_must_exist_in_adv_text():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(quote_sentence("one of fundamental analysis")), [s])
    assert r["mismatches"] == [] and r["passed"] is True


def test_quote_matches_despite_curly_quotes_and_line_breaks():
    """저장된 인용은 공백·둥근따옴표를 정리한 문자열이다. 원문도 같은 규칙으로 비교한다."""
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(quote_sentence("BCM's approach is primarily one of fundamental analysis")), [s])
    assert r["mismatches"] == []


def test_quote_not_in_adv_text_is_mismatch():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(quote_sentence("we invest only in cryptocurrency")), [s])
    assert [m["reason"] for m in r["mismatches"]] == ["원문에 없는 인용"]
    assert r["failed_step"] is None                          # changes 문장이라 재실행 대상 아님


def test_evidence_without_quote_is_skipped():
    s = sig("demo1-strategy_drift-1")
    r = run(draft_of(quote_sentence(None)), [s])
    assert r["mismatches"] == []


# ---------- 5. 인용되지 않은 신호 ----------
def test_signal_never_cited_fails():
    a, b = sig("demo1-strategy_drift-1"), sig("demo1-key_person-1", level="watch")
    r = run(draft_of(sentence("집중도 12% → 27% (+15%p)")), [a, b])
    assert r["uncited_signals"] == ["demo1-key_person-1"]
    assert r["passed"] is False and r["failed_step"] is None   # 조립 코드 문제


# ---------- 6. 저장본 어긋남 ----------
def test_drift_sends_back_to_analysis(monkeypatch):
    s = sig("demo1-strategy_drift-1")
    moved = dict(s, after=0.41)
    monkeypatch.setattr(V, "detect_signals", lambda data: [moved])
    analysis = {"manager_id": "demo1", "signals": [s], "debate_required": True,
                "stated_strategy": None, "stated_strategy_evidence": [], "data_checks": [],
                "unavailable": []}
    r = verify_report(draft_of(sentence("집중도 12% → 27% (+15%p)")), analysis, debate_of(), DATA)
    assert r["failed_step"] == "analysis" and r["passed"] is False
    assert r["mismatches"][-1]["reason"] == "신호 값이 원본과 다름"
    assert r["mismatches"][-1]["sentence_idx"] == 0            # 그 신호를 인용한 문장


def test_missing_signal_on_recompute_is_drift(monkeypatch):
    s = sig("demo1-strategy_drift-1")
    monkeypatch.setattr(V, "detect_signals", lambda data: [])
    analysis = {"manager_id": "demo1", "signals": [s], "debate_required": True,
                "stated_strategy": None, "stated_strategy_evidence": [], "data_checks": [],
                "unavailable": []}
    r = verify_report(draft_of(sentence("집중도 12% → 27% (+15%p)")), analysis, debate_of(), DATA)
    assert r["failed_step"] == "analysis"


def test_tiny_float_difference_is_not_drift(monkeypatch):
    s = sig("demo1-strategy_drift-1")
    monkeypatch.setattr(V, "detect_signals", lambda data: [dict(s, after=0.27 + 1e-12)])
    analysis = {"manager_id": "demo1", "signals": [s], "debate_required": True,
                "stated_strategy": None, "stated_strategy_evidence": [], "data_checks": [],
                "unavailable": []}
    r = verify_report(draft_of(sentence("집중도 12% → 27% (+15%p)")), analysis, debate_of(), DATA)
    assert r["passed"] is True


def test_recompute_failure_does_not_crash(monkeypatch):
    def boom(data):
        raise RuntimeError("13F 없음")
    s = sig("demo1-strategy_drift-1")
    monkeypatch.setattr(V, "detect_signals", boom)
    analysis = {"manager_id": "demo1", "signals": [s], "debate_required": True,
                "stated_strategy": None, "stated_strategy_evidence": [], "data_checks": [],
                "unavailable": []}
    r = verify_report(draft_of(sentence("집중도 12% → 27% (+15%p)")), analysis, debate_of(), DATA)
    assert r["passed"] is True and r["failed_step"] is None


# ---------- 우선순위 ----------
def test_analysis_wins_over_debate(monkeypatch):
    s = sig("demo1-strategy_drift-1")
    monkeypatch.setattr(V, "detect_signals", lambda data: [dict(s, after=0.41)])
    analysis = {"manager_id": "demo1", "signals": [s], "debate_required": True,
                "stated_strategy": None, "stated_strategy_evidence": [], "data_checks": [],
                "unavailable": []}
    d = draft_of(sentence("유지 측 9점", section="debate", kind="opinion", evidence=[]))
    assert verify_report(d, analysis, debate_of(), DATA)["failed_step"] == "analysis"


# ---------- 빈 입력 ----------
def test_empty_draft_and_no_signals():
    r = run(draft_of(), [])
    assert r == {"passed": True, "failed_step": None, "mismatches": [], "unsupported_idx": [],
                 "uncited_signals": []}


# ---------- PM 샘플과 모양이 같은가 ----------
def test_result_shape_matches_pm_sample():
    sample = json.loads((FIXTURES / "verify.sample.json").read_text(encoding="utf-8"))
    r = run(draft_of(sentence("유지 측 9점", section="debate", kind="opinion", evidence=[])),
            [sig("demo1-strategy_drift-1")])
    assert set(r) == set(sample)
    assert r["failed_step"] == sample["failed_step"]
    assert r["mismatches"][0]["token"] == sample["mismatches"][0]["token"]
    assert r["mismatches"][0]["reason"] == sample["mismatches"][0]["reason"]
