"""다른 파트에 넘기는 재현 테스트 (Frontend 조재연, 2026-11-22).
Frontend 는 자기 폴더만 고친다(CLAUDE.md 규칙 6). 아래는 지금 실패하는 동작을 xfail(strict)로 고정해 둔 것이다.
담당 파트가 고치면 XPASS 로 실패하므로, 그때 xfail 표시만 지우면 회귀 테스트가 된다. 데모 저장본(data_cache/demo/)을 쓴다."""
import copy
import io
import json

import pdfplumber
import pytest

import src.graph as G
from src.analysis import fingerprint
from src.analysis.verify import verify_report
from src.collect import load_demo
from src.config import DEMO_DIR, DEMO_MANAGERS
from src.mock_data import sample
from src.report.pdf import render_pdf


def _last(request, demo_mode=True):
    return list(G.stream_run(request, demo_mode))[-1]["state"]


def _pdf_text(state) -> str:
    with pdfplumber.open(io.BytesIO(render_pdf(state))) as doc:
        return "\n".join(p.extract_text() or "" for p in doc.pages)


@pytest.mark.xfail(strict=True, reason="Backend run_debate() 데모 모드가 저장본(debate.json, B6) 대신 demo1 계약 샘플을 "
                                       "돌려줌 (src/debate/__init__.py:70). Data analyze 는 #25 로 해결")
def test_every_step_uses_the_selected_manager():
    st = _last("Brown Capital 반기 점검 준비해줘")
    assert st["data"]["manager_id"] == "demo2"                      # 수집(Frontend)은 맞음
    assert st["analysis"]["manager_id"] == "demo2"
    assert st["debate"]["manager_id"] == "demo2"
    assert st["draft"]["manager_id"] == "demo2"
    brown = ("105633", "885062")
    assert all(any(k in e["url"] for k in brown) for e in st["draft"]["sources"])   # 출처도 Brown 공시
    assert "000000" not in _pdf_text(st)                              # 샘플의 가짜 CRD 주소가 PDF 에 없어야 함


def test_no_signals_means_no_debate_and_consistent_counts(monkeypatch):
    def calm(data, plan):
        return {**sample("analysis"), "manager_id": data["manager_id"], "signals": [], "debate_required": False}
    monkeypatch.setattr(G, "analyze", calm)
    st = _last("Akre 반기 점검 준비해줘")
    d = st["debate"]
    assert d["held"] is False and d["verdicts"] == [] and d["unexplained_count"] == 0
    assert not any("미설명 2건" in x["text"] for x in st["draft"]["sentences"])   # 지금은 '변화 0건 중 미설명 2건'


@pytest.mark.xfail(strict=True, reason="Data verify_report() 가 아직 항상 통과를 돌려줌 (src/analysis/verify.py)")
def test_unsourced_number_fails_verification():
    st = _last("Akre 반기 점검 준비해줘")
    draft = copy.deepcopy(st["draft"])
    draft["sentences"].append({"section": "changes", "text": "운용자산이 $999B 로 늘었다", "kind": "fact",
                               "signal_ids": [], "evidence": []})              # 출처 없는 가상 수치
    v = verify_report(draft, st["analysis"], st["debate"], st["data"])
    assert v["passed"] is False and len(draft["sentences"]) - 1 in v["unsupported_idx"]


@pytest.mark.xfail(strict=True, reason="PM render_pdf() 가 하단 '삭제된 문장'에 지운 문장 원문을 다시 적음 (src/report/pdf.py)")
def test_removed_number_does_not_come_back_in_pdf(monkeypatch):
    real_draft = G.draft_report

    def with_fake_number(s):
        d = real_draft(s)
        d["sentences"].append({"section": "changes", "text": "운용자산이 $999B 로 늘었다", "kind": "fact",
                               "signal_ids": [], "evidence": []})
        return d
    monkeypatch.setattr(G, "draft_report", with_fake_number)
    monkeypatch.setattr(G, "verify_report", lambda d, *a: {"passed": False, "failed_step": None, "mismatches": [],
                                                           "unsupported_idx": [len(d["sentences"]) - 1],
                                                           "uncited_signals": []})   # 검증 실패 주입
    st = _last("Akre 반기 점검 준비해줘")
    assert not any("$999B" in x["text"] for x in st["draft"]["sentences"])        # 본문에서는 지워짐 (지금도 통과)
    assert "$999B" not in _pdf_text(st)                                          # 하단 삭제 내역에 다시 나옴 (실패)


@pytest.mark.xfail(strict=True, reason="Data 데모 분석 저장본(data_cache/demo/*/analysis.json)의 fingerprint 가 #26 에서 다시 만든 "
                                       "manager_data.json 과 달라 쓰이지 않음 → LLM_MOCK=0 으로 scripts/analysis_build_demo.py 재실행")
def test_demo_analysis_cache_matches_manager_data():
    # 리뷰 11/30: 저장본이 안 맞으면 데모 모드가 mock 으로 다시 계산해 '운용사가 밝힌 전략'이 세 곳 모두 확인 불가가 된다
    stale = [mid for mid in DEMO_MANAGERS
             if json.loads((DEMO_DIR / mid / "analysis.json").read_text(encoding="utf-8"))["fingerprint"]
             != fingerprint(load_demo(mid))]
    assert stale == []


# ---------- Codex 검수 (2026-12-01): 화면(Frontend)은 막았고, 아래는 담당 파트가 고칠 것 ----------
def _brown_state():
    data = load_demo("demo2")
    plan = {"manager_id": "demo2", "manager_name": data["manager_name"], "has_13f": True, "checks": [], "period": "2026H2"}
    return {"plan": plan, "data": data, "analysis": G.analyze(data, plan), "unavailable": [], "notices": [],
            "removed_sentences": []}


@pytest.mark.xfail(strict=True, reason="PM draft_report() 가 토론 실패(debate_required 인데 held=False)도 "
                                       "'토론 개시 기준 미달'로 적음 (src/report/draft.py:57 _debate)")
def test_draft_says_debate_failed_not_below_threshold():
    import src.debate as D
    from src.report.draft import NO_DEBATE_TEXT, draft_report
    s = _brown_state()
    assert s["analysis"]["debate_required"] is True
    s["debate"] = D._failed(s["analysis"], "API 오류")
    assert not any(x["text"] == NO_DEBATE_TEXT for x in draft_report(s)["sentences"])


@pytest.mark.xfail(strict=True, reason="PM draft_report() 가 핵심 공시를 못 받은 경우도 '특이 변화 없음'으로 적음 "
                                       "(src/report/draft.py:46 _changes)")
def test_draft_does_not_say_no_change_when_filings_missing(monkeypatch):
    from src.report.draft import NO_CHANGE_TEXT
    real = G.collect

    def nothing_collected(plan, demo):
        d = copy.deepcopy(real(plan, demo))
        d.update(quarters=[], holding_changes=[], adv1_new=None, adv1_old=None, adv2a_new=None, adv2a_old=None,
                 person_changes=[], text_changes=[], item2_declares_no_change=None, has_new_filing=True,
                 unavailable=["13F 공시 목록: 확인 불가", "ADV Part 1 최신본: 확인 불가", "ADV 2A 최신본: 확인 불가"])
        return d
    monkeypatch.setattr(G, "collect", nothing_collected)
    st = _last("Brown Capital 반기 점검 준비해줘")
    assert not any(x["text"] == NO_CHANGE_TEXT for x in st["draft"]["sentences"])


@pytest.mark.xfail(strict=True, reason="PM draft_report() _debate 순서 목록이 분석에 없는 신호 id 를 겹쳐 넣어 "
                                       "같은 논거가 3번 나옴 (src/report/draft.py:65)")
def test_draft_debate_lines_are_not_repeated():
    from src.report.draft import draft_report
    s = _brown_state()
    s["debate"] = sample("debate")                                   # 분석(demo2)에 없는 신호 id(demo1) 의 토론
    texts = [x["text"] for x in draft_report(s)["sentences"] if x["section"] == "debate"]
    assert len(texts) == len(set(texts))


@pytest.mark.xfail(strict=True, reason="PM render_pdf() 줄이기 단계에 미팅 질문이 없어 긴 질문 3개면 2쪽 "
                                       "(src/report/pdf.py SHRINK_LEVELS, 1장 정책)")
def test_pdf_stays_one_page_with_long_questions():
    from src.report.draft import draft_report
    d = copy.deepcopy(sample("debate"))
    d["questions"] = ["[핵심 인력] " + "공동 CIO가 맡던 운용 자산과 의사결정 권한, 리서치 인력은 누가 넘겨받았으며 "
                      "그 과정은 어떻게 문서화되었습니까? " * 12] * 3
    s = {"plan": {"manager_id": "demo1", "manager_name": "Example", "has_13f": True, "period": "2026H2"},
         "analysis": sample("analysis"), "debate": d, "unavailable": [], "notices": [], "removed_sentences": [],
         "data": sample("manager_data")}
    s["draft"] = draft_report(s)
    with pdfplumber.open(io.BytesIO(render_pdf(s))) as doc:
        assert len(doc.pages) == 1


@pytest.mark.xfail(strict=True, reason="Data explain() 가 LLM 응답의 explanations 가 목록이 아니면(예: 7) 예외로 "
                                       "분석 전체가 멈춤 (src/analysis/explain.py:37)")
def test_explain_survives_bad_llm_shape(monkeypatch):
    import importlib
    from src.analysis.signals import detect
    E = importlib.import_module("src.analysis.explain")      # 패키지 __init__ 의 explain 함수가 모듈 이름을 가린다
    signals = detect(load_demo("demo2")).signals
    monkeypatch.setattr(E, "call_llm", lambda *a, **k: {"explanations": 7})
    out, checks = E.explain(signals, "Brown")
    assert [x["explanation"] for x in out] == [x["summary"] for x in out]    # 코드가 만든 사실 문장으로 대체
