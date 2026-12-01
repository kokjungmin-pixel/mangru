"""화면 테스트 (Frontend B5·B7). Streamlit AppTest 로 실제 src/app.py 를 돌린다. 데모 저장본(data_cache/demo/<id>/)을 쓴다."""
import copy
import io
import os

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


def _source_checked(monkeypatch):
    """원문 대조(Data verify_report)가 실제로 동작한다고 둔다 — '검증 통과'·최종 PDF 경로를 시험할 때만."""
    import src.ui.result as R
    monkeypatch.setattr(R, "SOURCE_CHECK_READY", True)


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


def test_akre_passes_screen_checks_but_pdf_waits_for_source_check():
    # 12/01 재검수: 화면 숫자 검사는 한글 금액·뒤바뀐 금액을 못 보는데 '검증 통과'였다 → 확인한 범위만 밝히고,
    # 원문 대조(Data)가 확인되기 전에는 '검증 통과'와 최종 PDF 를 보류한다
    at = _run(NAMES["demo1"])
    assert not at.exception
    res = at.session_state["result"]
    s = res["state"]
    assert s["analysis"]["manager_id"] == "demo1" and s["analysis"]["signals"] == []
    assert s["debate"]["manager_id"] == "demo1" and s["debate"]["held"] is False
    assert not at.success and not at.warning and any("원문 대조 전" in i.value for i in at.info)
    assert not any("검증 통과" in line for line in res["lines"])
    assert res["pdf"] is None and len(at.get("download_button")) == 0 and "원문 대조" in res["pdf_error"]
    assert "### 권고 (미검증): 유지" in [m.value for m in at.markdown]


def test_akre_downloads_once_source_check_is_confirmed(monkeypatch):
    # #25 이후 Akre(demo1) 실제 경로: 신호 0건 → 토론 없음 → 유지 → (원문 대조 확인 시) 검증 통과 → PDF
    _source_checked(monkeypatch)
    at = _run(NAMES["demo1"])
    res = at.session_state["result"]
    s = res["state"]
    assert any(x.value.startswith("검증 통과") for x in at.success) and not at.warning
    assert any(line.startswith("검증 통과") and "원문 대조" in line for line in res["lines"])   # 무엇을 확인했는지 밝힌다
    assert len(at.get("download_button")) == 1 and res["pdf_name"] == f"mangru_demo1_{s['draft']['as_of']}.pdf"
    assert NAMES["demo1"] in _pdf_text(res["pdf"]).splitlines()[0]   # PDF 제목 = 고른 운용사
    at.run()                                                         # 버튼 없이 다시 그려도 다운로드가 남는다
    assert len(at.get("download_button")) == 1


def test_own_results_download_and_pdf_names_the_same_manager(monkeypatch):
    _own_results(monkeypatch)
    _source_checked(monkeypatch)
    at = _run(NAMES["demo2"])
    res = at.session_state["result"]
    assert any(x.value.startswith("검증 통과") for x in at.success) and any(l.startswith("검증 통과") for l in res["lines"])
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


def test_warburg_early_exit_shows_checked_filings_with_sources():
    # 12/01 PM: Warburg 는 '새 공시 없음'으로 끝나 보여 줄 것이 없었다 → 무엇을 확인했고 왜 끝냈는지 근거(제출일·SEC 원문)를 보인다.
    # 저장본(06-30 기준)은 그대로 둔다: 조기 종료는 11/17 결정의 시나리오(아무 데나 경보를 울리지 않음)
    at = _run(NAMES["demo3"])
    assert not at.exception
    d = at.session_state["result"]["state"]["data"]
    assert any("2026-06-30" in i.value and "새 공시" in i.value for i in at.info)   # 직전 점검일을 밝힌다
    shown = [m.value for m in at.markdown]
    assert "#### 확인한 공시" in shown
    for key, form in (("adv1_new", "Form ADV Part 1A"), ("adv2a_new", "Form ADV Part 2A")):
        line = next(v for v in shown if v.startswith(form))
        assert d[key]["filed_date"] in line and f"]({d[key]['url']})" in line
    assert any(v.startswith("Form 13F") and "쓰지 않음" in v for v in shown)
    assert any("2026-06-30" in c.value and "분석·토론" in c.value for c in at.caption)
    assert len(at.get("download_button")) == 0 and any("새 공시가 없어" in c.value for c in at.caption)
    at.run()                                                         # 다시 그려도 근거가 남는다
    assert "#### 확인한 공시" in [m.value for m in at.markdown]


def test_baseline_changed_without_new_saved_file_stops_instead_of_early_exit(monkeypatch):
    # Codex 12/01: 설정만 2025-12-31 로 바꾸면 '2025-12-31 이후 새 공시 없음'과 2026-03-31 공시가 함께 나왔다
    from src.config import DEMO_MANAGERS
    monkeypatch.setitem(DEMO_MANAGERS["demo3"], "last_check_date", "2025-12-31")
    at = _run(NAMES["demo3"])
    s = at.session_state["result"]["state"]
    assert s["status"] == "failed" and not at.info and "#### 확인한 공시" not in [m.value for m in at.markdown]
    assert any("2026-06-30" in e.value and "2025-12-31" in e.value for e in at.error)
    assert len(at.get("download_button")) == 0


def test_early_exit_view_for_13f_manager_and_missing_filing():
    from src.ui.result import early_exit_view
    data = sample("manager_data")
    s = _state(status="early_exit", plan={"manager_id": "demo1", "manager_name": "Akre", "has_13f": True}, data=data)
    lines = early_exit_view(s)["lines"]
    q = data["quarters"][-1]
    assert lines[0].startswith("Form 13F") and q["period"] in lines[0] and q["filed_date"] in lines[0]
    assert f"]({q['url']})" in lines[0]
    gone = early_exit_view({**s, "data": {**data, "adv2a_new": None}})["lines"]
    assert any(x.startswith("Form ADV Part 2A") and "확인 불가" in x for x in gone)   # 없으면 지어내지 않는다
    assert early_exit_view(_state()) is None and early_exit_view(_state(status="early_exit")) is None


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
    assert pdf is None and "새 공시가 없어" in why and name.startswith("mangru_demo2_")
    assert "2026-06-30" in verdict(_state(status="early_exit"))[1]                  # 설정의 직전 점검일
    unknown = _state(status="early_exit", plan={"manager_id": "x", "manager_name": "X", "has_13f": True})
    assert verdict(unknown)[1].startswith("직전 점검 이후")                          # 모르면 날짜를 지어내지 않는다
    assert verdict(_state(verify=None))[0] == "warning" and "검증 결과" in verdict(_state(verify=None))[1]


def test_progress_lines():
    s = _state(plan={"manager_id": "demo3", "manager_name": "Warburg", "has_13f": False})
    assert progress_line("plan", s) == "계획: Warburg, 13F 제외(ADV만)"
    assert progress_line("collect", {**s, "status": "early_exit"}) == "새 공시 없음 → 종료"
    assert progress_line("analyze", {**s, "status": "failed", "notices": ["analyze 단계 오류: boom"]}).startswith("중단")
    sig = [{"level": "alert"}, {"level": "watch"}, {"level": "watch"}]
    # Codex 12/01: 토론이 필요했는데 실패해도 '토론 기준 미달'로 적었다
    failed = {"manager_id": "demo3", "held": False, "unexplained_count": 0, "warnings": ["토론 실패: API 오류"]}
    required = {"manager_id": "demo3", "debate_required": True}
    assert progress_line("debate", {**s, "analysis": required, "debate": failed}) == "토론 실패: API 오류 → 담당자 확인 필요"
    assert progress_line("debate", {**s, "analysis": {**required, "debate_required": False},
                                    "debate": {**failed, "warnings": []}}) == "토론 기준 미달 → 토론 없음"
    assert progress_line("analyze", {**s, "analysis": {"manager_id": "demo3", "signals": sig}}) == \
        "신호 3건 감지 (경보 1건, 관찰 2건)"
    # 다른 운용사 결과면 진행 줄도 확인 불가 (12/01 재검수)
    assert progress_line("analyze", {**s, "analysis": {"manager_id": "demo1", "signals": sig}}).startswith("분석 확인 불가")
    assert progress_line("debate", {**s, "analysis": required, "debate": {**failed, "manager_id": "demo1", "held": True}}) \
        .startswith("토론 확인 불가")


def test_verify_rerun_progress_line_is_not_a_final_failure():
    # 리뷰 11/30: 실제 모드에서 검증 실패 → 분석 재수행 중인데 진행 줄이 '문장 0개 삭제·PDF 없음'(최종 결과)으로 나왔다
    s = _state(status="running", verify={"passed": False}, next_step="analyze",
               notices=["검증 실패 → analyze부터 재수행 1/2"])
    assert progress_line("verify", s) == "검증 실패 → analyze부터 재수행 1/2"
    assert progress_line("verify", {**s, "notices": []}) == "검증 실패 → 다시 실행"
    assert "원문 대조 전" in verdict(_state())[1]                                     # 끝난 뒤에는 결과와 같은 기준
    assert progress_line("verify", _state()) == "화면 확인만 통과 (원문 대조 전 → 최종 PDF 보류)"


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
    _source_checked(monkeypatch)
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


# ---------- 13F 비교표 화면 연결 (B4, 11/29 E2E v0) ----------
def test_holding_table_from_sample_state():
    from src.ui.result import holding_table
    t = holding_table({"data": sample("manager_data")})
    assert "2026Q2 → 2026Q3" in t["title"] and "13F 보유 전체 기준" in t["title"]
    assert t["rows"] == [{"종목": "EXAMPLE NEW CO", "구분": "신규 편입", "비중 (직전 → 최신)": "0% → 19.1% (+19.1%p)",
                          "주식 수": "0주 → 10주", "금액": "$0 → $400"}]
    assert [e["source"] for e in t["evidence"]] == ["Form 13F 2026Q3", "Form 13F 2026Q2"]
    assert t["evidence"][0]["as_of"] == "2026-09-30" and t["evidence"][0]["url"].startswith("https://www.sec.gov/")


def test_holding_table_absent_without_13f_comparison():
    from src.ui.result import holding_table
    data = sample("manager_data")
    assert holding_table({"data": {**data, "holding_changes": []}}) is None
    assert holding_table({"data": None}) is None


def test_brown_screen_shows_13f_table_sorted_by_weight_change():
    at = _run(NAMES["demo2"])
    d = at.session_state["result"]["state"]["data"]
    assert any("13F 보유 전체 기준" in m.value for m in at.markdown)
    df = at.dataframe[0].value
    assert len(df) == len(d["holding_changes"]) and df.iloc[0]["종목"].startswith(d["holding_changes"][0]["issuer"])


def test_warburg_screen_has_no_13f_table():
    at = _run(NAMES["demo3"])
    assert not any("13F 보유 전체 기준" in m.value for m in at.markdown) and len(at.dataframe) == 0


# ---------- B5 결과 세 칸: 신호 카드 | 변화별 토론 | 선택지 (12/2~6) ----------
def _drafted(analysis=None, debate=None):
    from src.report.draft import draft_report
    s = {**_state(), "plan": {"manager_id": "demo1", "manager_name": "Example", "has_13f": True, "period": "2026H2"},
         "analysis": analysis or sample("analysis"), "debate": debate or sample("debate")}
    return {**s, "draft": draft_report(s)}


def test_result_view_groups_report_sentences_by_signal():
    from src.ui.result import result_view
    v = result_view(_drafted())
    assert v["recommendation"] == "변화 2건 중 미설명 2건 → 조건부 유지"
    c1, c2 = v["signals"]
    assert (c1["title"], c1["badge"]) == ("변화 1 · 핵심 인력", ("경보", "red"))
    assert (c2["title"], c2["badge"]) == ("변화 2 · 전략 이탈", ("관찰", "yellow"))
    assert c1["changes"][0]["text"] == "임원 1명 제외: LEE, JOHN(공동 CIO)" and c1["changes"][0]["evidence"]
    assert [x["text"].split(":")[0] for x in c1["debate"]] == ["유지 측", "해지 측", "심판"]
    assert v["other_changes"] == [] and v["other_debate"] == []
    assert [(o["label"], o["recommended"]) for o in v["options"]] == [("유지", False), ("조건부 유지", True), ("해지 검토", False)]
    assert v["options"][0]["body"] == "제시된 근거 없음" and len(v["questions"]) == 3


def test_result_view_without_signals_shows_no_debate_lines():
    from src.ui.result import result_view
    calm = {**sample("analysis"), "signals": [], "debate_required": False}
    v = result_view(_drafted(calm, {**sample("debate"), "held": False, "verdicts": [], "keep_args": [],
                                    "terminate_args": [], "unexplained_count": 0, "recommendation": "maintain",
                                    "questions": []}))
    assert v["signals"] == [] and [x["text"] for x in v["other_changes"]] == ["특이 변화 없음"]
    assert v["other_debate"][0]["text"].startswith("토론 개시 기준 미달") and v["questions"] == []


def test_result_view_uses_only_sentences_left_after_verification():
    # 검증에서 지운 문장이 세 칸에 다시 나오면 안 된다 (PDF 하단 재노출과 같은 문제)
    from src.ui.result import result_view
    s = _drafted()
    gone = s["draft"]["sentences"][1]["text"]                         # 첫 신호의 사실 문장
    s["draft"]["sentences"] = [x for x in s["draft"]["sentences"] if x["text"] != gone]
    v = result_view(s)
    assert gone not in [x["text"] for c in v["signals"] for x in c["changes"] + c["debate"]]
    assert result_view({**s, "draft": None}) is None


def test_markdown_text_is_escaped():
    from src.ui.result import md
    assert md("운용자산 $12B → $7.8B *주의* ADV_Filing_Data") == r"운용자산 \$12B → \$7.8B \*주의\* ADV_Filing_Data"
    # 리뷰 11/30: LLM 문장의 링크 모양·단어 끝 밑줄·줄 머리 제목·목록 표시도 글자 그대로
    assert md("[주의] _핵심_ 문장") == r"\[주의\] \_핵심\_ 문장"
    assert md("# 1 보유 종목") == r"\# 1 보유 종목" and md("- 항목") == r"\- 항목" and md("> 인용") == r"\> 인용"
    assert md("2026. 결과") == r"2026\. 결과" and md("첫 줄\n1) 둘째") == "첫 줄\n" + r"1\) 둘째"
    url = "https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=12"
    assert md(url) == url                                            # 단어 사이 밑줄은 그대로(링크가 깨지지 않게)


def test_sentence_line_marks_opinion_and_links_sources():
    from src.ui.result import sentence_line
    fact = {"text": "운용자산 $12B", "kind": "fact", "evidence": [
        {"source": "Form ADV Part 1A", "url": "https://x.example/a.zip#FilingID=1", "as_of": "2026-03-30", "page": None, "quote": None}]}
    assert sentence_line(fact) == r"운용자산 \$12B · [Form ADV Part 1A, 2026-03-30](https://x.example/a.zip#FilingID=1)"
    assert sentence_line({"text": "의견 문장", "kind": "opinion", "evidence": []}) == "의견 문장 _(의견)_"


def test_brown_screen_has_three_result_columns(monkeypatch):
    _own_results(monkeypatch)
    at = _run(NAMES["demo2"])
    assert not at.exception
    labels = [m.value for m in at.markdown]
    for title in ("#### 감지된 변화", "#### 변화별 토론", "#### 선택지별 근거", "#### 미팅 질문"):
        assert title in labels
    assert any(v.startswith("유지 측:") for v in labels) and any(v.startswith("1. ") for v in labels)


def test_recommendation_headline_is_marked_unverified_unless_verified(monkeypatch):
    _own_results(monkeypatch)
    monkeypatch.setattr(G, "verify_report", lambda *a: sample("verify"))   # 같은 운용사지만 검증 실패
    at = _run(NAMES["demo2"])
    assert "### 권고 (미검증): 조건부 유지" in [m.value for m in at.markdown]
    monkeypatch.undo()
    _own_results(monkeypatch)
    _source_checked(monkeypatch)
    at = _run(NAMES["demo2"])
    assert "### 권고: 조건부 유지" in [m.value for m in at.markdown]


# ---------- Codex 검수 (2026-12-01) ----------
def test_wrong_number_with_real_source_is_not_verified(monkeypatch):
    # Akre 초안에 정상 SEC 링크와 틀린 금액 $999B 를 넣어도 '검증 통과'·PDF 였다(Data 검증 함수가 항상 통과)
    # → 화면이 계약의 숫자 검사(format.unknown_numbers, 신호 값과 대조)를 직접 한다
    real = G.draft_report

    def with_wrong_amount(state, today=None):
        d = real(state, today)
        p = state["data"]["adv1_new"]
        ev = {"source": "Form ADV Part 1A", "url": p["url"], "as_of": p["filed_date"], "page": None, "quote": None}
        d["sentences"].append({"section": "changes", "text": "운용자산 $999B 로 급증", "kind": "fact", "signal_ids": [],
                               "evidence": [ev]})
        d["sources"].append(ev)
        return d
    monkeypatch.setattr(G, "draft_report", with_wrong_amount)
    at = _run(NAMES["demo1"])
    res = at.session_state["result"]
    assert any("999B" in w.value and "신호에 없는 숫자" in w.value for w in at.warning)
    assert not at.success and res["pdf"] is None and len(at.get("download_button")) == 0


def test_brown_screen_does_not_show_another_managers_debate():
    # 기본 Brown 화면에 demo1 샘플의 권고·논거·'공동 CIO' 질문이 Brown 신호(준법감시인 교체) 옆에 나왔다(PDF 만 막힘)
    at = _run(NAMES["demo2"])
    shown = [m.value for m in at.markdown] + [c.value for c in at.caption]
    assert not any("공동 CIO" in v or "CIO가 남아" in v for v in shown)
    assert any("GARRISON" in v for v in shown)                                   # Brown 자기 신호는 그대로
    assert any(v.startswith("### 권고: 확인 불가") for v in shown)
    assert not any(v.startswith("### 권고 (미검증)") for v in shown)
    assert any("토론 확인 불가" in v for v in shown) and len(at.get("download_button")) == 0
    # 12/01 재검수: 결과 칸은 '토론 확인 불가'인데 진행 줄에는 샘플의 '토론 완료: 미설명 2건'이 남았다
    lines = at.session_state["result"]["lines"]
    assert any(l.startswith("토론 확인 불가") for l in lines) and not any(l.startswith("토론 완료") for l in lines)


def test_progress_lines_do_not_show_another_managers_analysis(monkeypatch):
    _sample_results(monkeypatch)                                       # 분석·토론 모두 demo1 샘플, 고른 것은 demo2
    at = _run(NAMES["demo2"])
    lines = at.session_state["result"]["lines"]
    assert any(l.startswith("분석 확인 불가") for l in lines) and not any(l.startswith("신호 ") for l in lines)
    assert any(l.startswith("토론 확인 불가") for l in lines) and not any(l.startswith("토론 완료") for l in lines)


def test_debate_failure_is_reported_not_called_below_threshold(monkeypatch):
    # 토론이 필요한데 API 만 실패시켜도 진행 줄·초안·PDF 에 '토론 기준 미달'이 나왔다
    import src.debate as D
    monkeypatch.setattr(G, "run_debate", lambda a, d, demo: D._failed(a, "API 오류"))
    at = _run(NAMES["demo2"])
    res = at.session_state["result"]
    assert any(l.startswith("토론 실패") for l in res["lines"]) and not any("기준 미달" in l for l in res["lines"])
    assert any("토론을 완료하지 못" in w.value for w in at.warning) and res["pdf"] is None
    shown = [m.value for m in at.markdown]
    assert not any("토론 개시 기준 미달" in v for v in shown) and any("토론을 완료하지 못" in v for v in shown)


def test_missing_core_filings_are_not_reported_as_no_change(monkeypatch):
    # 공시 수집이 전부 실패해도 '특이 변화 없음 → 유지' PDF 가 나왔다
    real = G.collect

    def nothing_collected(plan, demo):
        d = copy.deepcopy(real(plan, demo))
        d.update(quarters=[], holding_changes=[], adv1_new=None, adv1_old=None, adv2a_new=None, adv2a_old=None,
                 person_changes=[], text_changes=[], item2_declares_no_change=None, has_new_filing=True,
                 unavailable=["13F 공시 목록: 확인 불가", "ADV Part 1 최신본: 확인 불가", "ADV 2A 최신본: 확인 불가"])
        return d
    monkeypatch.setattr(G, "collect", nothing_collected)
    at = _run(NAMES["demo2"])
    res = at.session_state["result"]
    assert any("핵심 공시" in w.value for w in at.warning) and not at.success and res["pdf"] is None
    shown = [m.value for m in at.markdown]
    assert not any(v.startswith("특이 변화 없음") for v in shown) and any("판단 보류" in v for v in shown)
    assert not any(v.startswith("### 권고") and "유지" in v for v in shown)


def test_missing_prior_adv1_is_a_missing_comparison(monkeypatch):
    # 12/01 재검수: Brown 직전 ADV Part 1 만 빠져도 임원 교체(GARRISON 추가·BURKS 제외)를 비교하지 못한 채
    # '특이 변화 없음 → 유지' PDF 가 나왔다 → 신·구본 비교에 필요한 직전본도 핵심 공시로 본다
    from src.collect.compare import compare_people
    real = G.collect

    def no_prior_adv1(plan, demo):
        d = copy.deepcopy(real(plan, demo))
        rows, unavailable = compare_people(d["adv1_new"], None, DEMO_MANAGERS[plan["manager_id"]]["last_check_date"])
        d.update(adv1_old=None, person_changes=rows, unavailable=d["unavailable"] + unavailable)   # 수집기 그대로
        return d
    monkeypatch.setattr(G, "collect", no_prior_adv1)
    at = _run(NAMES["demo2"])
    res = at.session_state["result"]
    assert any("직전본" in w.value and "임원" in w.value for w in at.warning) and not at.success and res["pdf"] is None
    shown = [m.value for m in at.markdown]
    assert not any(v.startswith("특이 변화 없음") for v in shown) and any("판단 보류" in v for v in shown)


def _akre_with(monkeypatch, change):
    real = G.collect

    def collect(plan, demo):
        d = copy.deepcopy(real(plan, demo))
        change(d)
        return d
    monkeypatch.setattr(G, "collect", collect)


def test_stale_brochure_list_or_blank_titles_hold_the_recommendation(monkeypatch):
    # 12/01 재검수: ADV 2A 목록을 오래된 저장본으로 대체했거나, 명단은 있어도 비교할 직함이 비어 '확인 불가'가 기록됐는데
    # 화면은 '핵심 공시가 다 있음'과 '특이 변화 없음 → 유지'였다(원문 대조가 켜지면 검증 통과·PDF)
    from src.collect.compare import compare_people
    from src.collect.form_adv import ADV2A_STALE
    _source_checked(monkeypatch)

    def stale(d):
        d["unavailable"] = d["unavailable"] + [f"{ADV2A_STALE} → 더 늦게 낸 브로셔가 있을 수 있음)"]

    def blank_title(d):
        d["adv1_old"]["people"][0]["title"] = ""
        rows, unavailable = compare_people(d["adv1_new"], d["adv1_old"], "2026-06-30")   # 수집기 비교 그대로
        d.update(person_changes=rows, unavailable=d["unavailable"] + unavailable)
    for change, word in ((stale, "목록이 최신인지"), (blank_title, "임원·소유주 비교 일부")):
        _akre_with(monkeypatch, change)
        at = _run(NAMES["demo1"])
        res = at.session_state["result"]
        assert any(word in w.value for w in at.warning) and not at.success and res["pdf"] is None
        shown = [m.value for m in at.markdown]
        assert "### 권고: 판단 보류" in shown and not any(v.startswith("특이 변화 없음") for v in shown)
        assert not any("핵심 공시가 다 있" in i.value for i in at.info)


def test_core_gap_holds_the_recommendation_even_with_signals(monkeypatch):
    # 신호가 있어도 핵심 비교가 빠졌으면 권고·선택지는 '판단 보류'(빠진 비교에 다른 변화가 있을 수 있다), 찾은 변화는 보인다
    from src.collect.form_adv import ADV2A_STALE
    _own_results(monkeypatch)
    real = G.collect
    monkeypatch.setattr(G, "collect", lambda plan, demo: {**real(plan, demo), "unavailable": [
        f"{ADV2A_STALE} → 더 늦게 낸 브로셔가 있을 수 있음)"]})
    at = _run(NAMES["demo2"])
    shown = [m.value for m in at.markdown]
    assert "### 권고: 판단 보류" in shown and not any("· 권고" in v for v in shown)
    assert any(v.startswith("임원 1명 제외") for v in shown)                    # 찾은 변화(샘플 신호)는 그대로
    assert any("판단하지 않았습니다" in c.value for c in at.caption)


def test_prior_brochure_is_needed_only_for_a_brochure_in_scope():
    from src.collect import load_demo
    from src.ui.result import missing_core
    brown = load_demo("demo2")                     # 2026-07-13 브로셔 > 직전 점검일 06-30 → 이번 점검 대상
    s = _state(plan={"manager_id": "demo2", "manager_name": "Brown", "has_13f": True}, data=brown)
    assert missing_core(s) == []
    assert any("ADV 2A 직전본" in m for m in missing_core({**s, "data": {**brown, "adv2a_old": None}}))
    no8 = copy.deepcopy(brown)
    no8["adv2a_old"]["items"].pop("8")
    assert any("Item 8" in m for m in missing_core({**s, "data": no8}))
    unread = copy.deepcopy(brown)
    unread["adv1_old"]["people"] = []              # 직전본 명단을 못 읽음 → 임원 비교 불가
    assert any("ADV Part 1 직전본" in m for m in missing_core({**s, "data": unread}))
    akre = load_demo("demo1")                      # 2026-03-31 브로셔 ≤ 06-30 → 대상 아님: 직전 브로셔가 없어도 된다
    a = _state(plan={"manager_id": "demo1", "manager_name": "Akre", "has_13f": True}, data={**akre, "adv2a_old": None})
    assert missing_core(a) == []


@pytest.mark.parametrize("text", ["운용자산이 1조 2천억 달러로 늘었다",          # 한글 금액 표기(숫자 검사 대상이 아님)
                                  "운용자산이 $7.8B 에서 $12B 로 늘었다"])      # 직전·최신 금액이 뒤바뀜(값은 신호에 있음)
def test_screen_check_does_not_claim_what_it_cannot_see(monkeypatch, text):
    # 12/01 재검수: 이런 문장도 화면 숫자 검사를 통과하는데 '검증 통과 — 숫자는 모두 신호 값과 같다'고 표시했다
    _own_results(monkeypatch)
    real = G.draft_report

    def with_sentence(state, today=None):
        d = real(state, today)
        p = state["data"]["adv1_new"]
        ev = {"source": "Form ADV Part 1A", "url": p["url"], "as_of": p["filed_date"], "page": None, "quote": None}
        d["sentences"].append({"section": "changes", "text": text, "kind": "fact", "signal_ids": [], "evidence": [ev]})
        return d
    monkeypatch.setattr(G, "draft_report", with_sentence)
    s = _demo_state("demo2")
    kind, message = verdict(s)
    assert kind == "info" and "검증 통과" not in message and pdf_file(s)[0] is None
    assert "한글 금액" in message and "방향" in message                 # 확인하지 못하는 범위를 밝힌다


def test_source_check_flag_follows_the_data_verifier():
    # 원문 대조가 실제로 동작하면(근거 없는 숫자 문장을 떨어뜨리면) 그때만 '검증 통과'·최종 PDF 를 연다.
    # Data 가 verify_report 를 구현하면 이 테스트가 깨진다 → SOURCE_CHECK_READY 를 True 로 바꾸고 handoff xfail 을 지운다
    from src.analysis.verify import verify_report
    import src.ui.result as R
    st = _demo_state("demo1")
    draft = copy.deepcopy(st["draft"])
    draft["sentences"].append({"section": "changes", "text": "운용자산이 $999B 로 늘었다", "kind": "fact",
                               "signal_ids": [], "evidence": []})
    works = not verify_report(draft, st["analysis"], st["debate"], st["data"])["passed"]
    assert R.SOURCE_CHECK_READY == works


def test_pdf_lists_removed_sentence_count_not_text(monkeypatch):
    # PDF 하단에 검증에서 지운 문장 원문이 다시 실렸다(PM render_pdf, xfail) → 화면이 만드는 PDF 에는 건수만 넘긴다
    _own_results(monkeypatch)
    _source_checked(monkeypatch)
    monkeypatch.setattr(G, "verify_report", lambda *a: {"passed": True, "failed_step": None, "mismatches": [],
                                                        "unsupported_idx": [1], "uncited_signals": []})
    at = _run(NAMES["demo2"])
    res = at.session_state["result"]
    gone = res["state"]["removed_sentences"]
    assert gone == ["임원 1명 제외: LEE, JOHN(공동 CIO)"] and res["pdf"]
    text = _pdf_text(res["pdf"])
    assert "LEE, JOHN" not in text and "1개" in text


def test_demo_does_not_start_unless_mock_mode_is_on(monkeypatch):
    # 분석 저장본이 수집본과 안 맞으면 데모 모드에서도 LLM 호출 경로에 들어갔다(LLM_MOCK=0 이면 실제 호출).
    # 12/01 재검수: 요청마다 공용 LLM_MOCK 을 바꾸면 동시에 돈 다른 데모가 실제 모델 경로에 들어간다
    # → 설정은 건드리지 않고, 모의 모드가 아니면 데모를 시작하지 않는다
    import src.analysis as A
    import src.llm as L
    import src.ui.result as R
    sent, saved, ran = [], [], []
    monkeypatch.setattr(A, "_save_cache", lambda data, result: saved.append(data["manager_id"]))   # 실제 저장본에 쓰지 않게
    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setenv("MODEL_ANALYST", "gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-not-a-real-key")             # 아래 가짜 전송이 받으므로 쓰이지 않는다
    monkeypatch.setattr(L, "_send_by_provider", lambda *a, **k: sent.append(a[0]) or ("{}", 0, 0))
    real_stream = R.stream_run
    monkeypatch.setattr(R, "stream_run", lambda *a, **k: ran.append(a) or real_stream(*a, **k))
    res = R.run_check(NAMES["demo2"])
    assert res["state"]["status"] == "failed" and ran == [] and sent == [] and saved == []
    assert any("LLM_MOCK" in n for n in res["state"]["notices"]) and res["pdf"] is None
    assert os.environ["LLM_MOCK"] == "0"                                    # 설정을 바꾸지 않는다


def test_demo_run_never_writes_the_shared_llm_setting(monkeypatch):
    # 실행 도중 같은 프로세스의 다른 요청이 보는 LLM_MOCK 이 바뀌면 안 된다 (Streamlit 은 한 프로세스에서 여러 요청을 돌린다)
    import src.ui.result as R
    writes = []

    class Watched(dict):
        def __setitem__(self, k, v):
            writes.append(k)
            super().__setitem__(k, v)

        def pop(self, k, *default):
            writes.append(k)
            return super().pop(k, *default)
    monkeypatch.setattr(os, "environ", Watched(os.environ))
    monkeypatch.delitem(os.environ, "LLM_MOCK", raising=False)              # 기본값(없음) = 모의 모드
    writes.clear()
    res = R.run_check(NAMES["demo1"])
    assert res["state"]["status"] == "done" and "LLM_MOCK" not in writes


def test_app_warns_before_start_when_mock_mode_is_off(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "0")
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert any("LLM_MOCK" in w.value for w in at.warning)
    at.button[0].click().run()
    assert any("LLM_MOCK" in e.value for e in at.error) and len(at.get("download_button")) == 0
