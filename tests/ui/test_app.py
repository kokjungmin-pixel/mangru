"""화면 테스트 (Frontend B5·B7). Streamlit AppTest 로 실제 src/app.py 를 돌린다. 데모 저장본(data_cache/demo/<id>/)을 쓴다."""
import copy
import io

import pdfplumber
import pytest
from streamlit.testing.v1 import AppTest

import src.graph as G
from src.config import DEMO_MANAGERS, ROOT
from src.mock_data import sample
from src.ui.result import pdf_file, progress_line, verdict

APP = str(ROOT / "src" / "app.py")
NAMES = {mid: m["name"] for mid, m in DEMO_MANAGERS.items()}


def _run(name):
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.selectbox[0].select(name).run()
    at.button[0].click().run()
    return at


def _pdf_text(pdf: bytes) -> str:
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return "\n".join(p.extract_text() or "" for p in doc.pages)


def _own_analysis(data):
    """샘플 분석을 그 운용사 것으로 바꾼다: 운용사 번호와 모든 근거 주소를 수집한 실제 공시(ADV Part 1)로."""
    a = copy.deepcopy(sample("analysis"))
    a["manager_id"] = data["manager_id"]
    for e in [e for sig in a["signals"] for e in sig["evidence"]] + a["stated_strategy_evidence"]:
        e["url"] = data["adv1_new"]["url"]
    return a


def _own_results(monkeypatch):
    """분석·토론이 고른 운용사 것인 경우를 흉내 낸다(다른 파트 실제 함수가 나오기 전 다운로드 경로 확인용)."""
    monkeypatch.setattr(G, "analyze", lambda data, plan: _own_analysis(data))
    monkeypatch.setattr(G, "run_debate", lambda a, data, demo: {**sample("debate"), "manager_id": data["manager_id"]})


def _sample_results(monkeypatch):
    """분석·토론을 계약 샘플(demo1, 가짜 출처)로 고정한다. 다른 파트 실제 함수가 합쳐져도 가짜 출처 경우를 계속 시험한다
    (#25 로 Data analyze 가 실제 값을 내면서 Akre 저장본은 더는 샘플이 아니다)."""
    monkeypatch.setattr(G, "analyze", lambda data, plan: sample("analysis"))
    monkeypatch.setattr(G, "run_debate", lambda a, data, demo: sample("debate"))


@pytest.mark.parametrize("mid,why", [("demo1", "출처"), ("demo2", "다른 운용사")])
def test_sample_results_are_not_verified_and_cannot_be_downloaded(monkeypatch, mid, why):
    # Codex 재검수: Akre 는 가짜 샘플인데 '검증 통과'·다운로드, Brown 은 진행 줄에 '검증 통과'가 남았다
    if mid == "demo1":   # 가짜 출처: 샘플 분석을 직접 넣는다. demo2 는 저장본 그대로(토론이 아직 demo1 샘플)
        _sample_results(monkeypatch)
    at = _run(NAMES[mid])
    assert not at.exception
    res = at.session_state["result"]
    assert res["state"]["plan"]["manager_id"] == mid and res["state"]["data"]["manager_id"] == mid
    assert at.subheader[0].value == f"결과: {NAMES[mid]}"
    assert not any("검증 통과" in line for line in res["lines"]) and not at.success
    assert any(why in w.value for w in at.warning)
    assert res["pdf"] is None and len(at.get("download_button")) == 0
    at.run()                                                         # 버튼 없이 다시 그려도 결과가 남는다
    assert at.subheader[0].value == f"결과: {NAMES[mid]}" and len(at.get("download_button")) == 0


def test_akre_real_analysis_is_verified_and_downloads():
    # #25 이후 Akre(demo1) 실제 경로: 신호 0건 → 토론 없음 → 유지 → 검증 통과 → PDF
    at = _run(NAMES["demo1"])
    assert not at.exception
    res = at.session_state["result"]
    s = res["state"]
    assert s["analysis"]["manager_id"] == "demo1" and s["analysis"]["signals"] == []
    assert s["analysis"]["debate_required"] is False
    assert s["debate"]["manager_id"] == "demo1" and s["debate"]["held"] is False
    assert s["debate"]["recommendation"] == "maintain"
    assert any("검증 통과" in x.value for x in at.success) and "검증 통과" in res["lines"] and not at.warning
    assert len(at.get("download_button")) == 1 and res["pdf_name"] == f"mangru_demo1_{s['draft']['as_of']}.pdf"
    assert NAMES["demo1"] in _pdf_text(res["pdf"]).splitlines()[0]   # PDF 제목 = 고른 운용사
    at.run()                                                         # 버튼 없이 다시 그려도 다운로드가 남는다
    assert len(at.get("download_button")) == 1


def test_own_results_download_and_pdf_names_the_same_manager(monkeypatch):
    _own_results(monkeypatch)
    at = _run(NAMES["demo2"])
    res = at.session_state["result"]
    assert any("검증 통과" in x.value for x in at.success) and "검증 통과" in res["lines"]
    assert len(at.get("download_button")) == 1 and res["pdf_name"] == f"mangru_demo2_{res['state']['draft']['as_of']}.pdf"
    assert NAMES["demo2"] in _pdf_text(res["pdf"]).splitlines()[0]   # PDF 제목 = 고른 운용사
    at.run()
    assert len(at.get("download_button")) == 1


def test_warburg_early_exit_shows_info_and_no_pdf():
    at = _run(NAMES["demo3"])
    s = at.session_state["result"]["state"]
    assert s["status"] == "early_exit" and s["data"]["manager_id"] == "demo3" and s["data"]["quarters"] == []
    assert any("새 공시" in i.value for i in at.info)
    assert len(at.get("download_button")) == 0
    at.run()
    assert any("새 공시" in i.value for i in at.info)


def test_verify_failure_blocks_download(monkeypatch):
    # 검증 실패 PDF 는 하단에 지운 수치가 다시 실린다(PM pdf.py, xfail) → 화면에서 내려받지 못하게
    _own_results(monkeypatch)
    monkeypatch.setattr(G, "verify_report", lambda *a: sample("verify"))   # 검증 실패(숫자 '9점' 불일치)
    at = _run(NAMES["demo2"])
    res = at.session_state["result"]
    assert res["state"]["removed_sentences"] and any("검증 실패" in w.value for w in at.warning)
    assert not any("검증 통과" in line for line in res["lines"])
    assert res["pdf"] is None and len(at.get("download_button")) == 0


def test_failed_run_shows_error_and_no_pdf(monkeypatch):
    def boom(*a):
        raise RuntimeError("분석 서버 오류")
    monkeypatch.setattr(G, "analyze", boom)
    at = _run(NAMES["demo2"])
    assert any("분석 서버 오류" in e.value for e in at.error) and len(at.get("download_button")) == 0


# ---------- 화면 값 만들기 (Streamlit 없이) ----------
def _state(**kw):
    s = {"status": "done", "notices": [], "removed_sentences": [], "verify": {"passed": True},
         "plan": {"manager_id": "demo2", "manager_name": "Brown", "has_13f": True}, "draft": None}
    return {**s, **kw}


def test_verdict_and_pdf_file_for_each_status():
    assert verdict(_state(status="failed", notices=["collect 단계 오류: X"]))[0] == "error"
    assert verdict(_state(status="early_exit"))[0] == "info"
    assert verdict(_state(verify={"passed": False}, removed_sentences=["a"]))[0] == "warning"
    pdf, name, why = pdf_file(_state(status="early_exit"))
    assert pdf is None and why and name.startswith("mangru_demo2_")
    assert verdict(_state(verify=None))[0] == "warning" and "검증 결과" in verdict(_state(verify=None))[1]


def test_progress_lines():
    s = _state(plan={"manager_id": "demo3", "manager_name": "Warburg", "has_13f": False})
    assert progress_line("plan", s) == "계획: Warburg, 13F 제외(ADV만)"
    assert progress_line("collect", {**s, "status": "early_exit"}) == "새 공시 없음 → 종료"
    assert progress_line("analyze", {**s, "status": "failed", "notices": ["analyze 단계 오류: boom"]}).startswith("중단")


def test_mismatch_is_detected_from_state():
    s = _state(analysis={"manager_id": "demo1"}, debate={"manager_id": "demo2"}, draft={"manager_id": "demo1", "as_of": "2026-11-23"})
    kind, message = verdict(s)
    assert kind == "warning" and "분석" in message and "리포트" in message and "토론" not in message


# ---------- Codex 3차 검수 (2026-11-25): 샘플을 조금만 바꿔도 '검증 통과' PDF 가 나왔다 ----------
def _demo_state(mid="demo1"):
    return list(G.stream_run(f"{NAMES[mid]} 반기 점검 준비해줘", True))[-1]["state"]


def test_altered_sample_with_fake_sources_is_not_verified(monkeypatch):
    # 분석·토론 샘플에 한 줄씩 덧붙여도(지금 Backend 데모 모드가 실제로 그렇다) 출처가 가짜면 통과 아님
    monkeypatch.setattr(G, "analyze", lambda d, p: {**sample("analysis"), "data_checks": ["추가 1줄"]})
    monkeypatch.setattr(G, "run_debate", lambda a, d, m: {**sample("debate"), "warnings": ["토론 불충분"]})
    s = _demo_state()
    kind, message = verdict(s)
    assert kind == "warning" and "출처" in message and "000000" in message
    assert pdf_file(s)[0] is None


def test_missing_verify_or_unsourced_fact_is_not_verified(monkeypatch):
    _own_results(monkeypatch)
    s = _demo_state("demo2")
    assert verdict(s)[0] == "success"                                  # 기준을 모두 채운 상태
    assert verdict({**s, "verify": None})[0] == "warning" and pdf_file({**s, "verify": None})[0] is None
    bare = copy.deepcopy(s)
    bare["draft"]["sentences"].append({"section": "changes", "text": "운용자산 급감", "kind": "fact",
                                       "signal_ids": [], "evidence": []})
    assert verdict(bare)[0] == "warning" and "근거" in verdict(bare)[1]


def test_own_sources_are_recognized():
    from src.ui.result import foreign_sources
    data = {"cik": "0000885062", "crd": "105633", "quarters": [{"url": "https://www.sec.gov/Archives/edgar/data/885062/1/"}],
            "adv1_new": {"url": "https://reports.adviserinfo.sec.gov/x.zip#FilingID=9"}, "adv1_old": None,
            "adv2a_new": {"url": "https://files.adviserinfo.sec.gov/b?BRCHR_VRSN_ID=1"}, "adv2a_old": None}
    ok = ["https://www.sec.gov/Archives/edgar/data/885062/1/", "https://www.sec.gov/Archives/edgar/data/885062/2/x.xml",
          "https://reports.adviserinfo.sec.gov/x.zip#FilingID=9", "https://files.adviserinfo.sec.gov/b?BRCHR_VRSN_ID=1",
          "https://adviserinfo.sec.gov/firm/summary/105633"]
    bad = ["https://adviserinfo.sec.gov/firm/summary/000000", "https://www.sec.gov/Archives/edgar/data/8850620/1/",
           "https://files.adviserinfo.sec.gov/b?BRCHR_VRSN_ID=12", "https://www.sec.gov/foia-services/x"]
    assert foreign_sources(ok + bad, data) == bad
