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
    assert progress_line("analyze", {**s, "analysis": {"signals": sig}}) == "신호 3건 감지 (경보 1건, 관찰 2건)"


def test_verify_rerun_progress_line_is_not_a_final_failure():
    # 리뷰 11/30: 실제 모드에서 검증 실패 → 분석 재수행 중인데 진행 줄이 '문장 0개 삭제·PDF 없음'(최종 결과)으로 나왔다
    s = _state(status="running", verify={"passed": False}, next_step="analyze",
               notices=["검증 실패 → analyze부터 재수행 1/2"])
    assert progress_line("verify", s) == "검증 실패 → analyze부터 재수행 1/2"
    assert progress_line("verify", {**s, "notices": []}) == "검증 실패 → 다시 실행"
    assert progress_line("verify", _state()) == verdict(_state())[1] == "검증 통과"   # 끝난 뒤에는 결과와 같은 기준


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
    _sample_results(monkeypatch)
    at = _run(NAMES["demo2"])
    assert not at.exception
    labels = [m.value for m in at.markdown]
    for title in ("#### 감지된 변화", "#### 변화별 토론", "#### 선택지별 근거", "#### 미팅 질문"):
        assert title in labels


def test_recommendation_headline_is_marked_unverified_unless_verified(monkeypatch):
    _sample_results(monkeypatch)
    at = _run(NAMES["demo2"])
    assert "### 권고 (미검증): 조건부 유지" in [m.value for m in at.markdown]
    monkeypatch.undo()
    _own_results(monkeypatch)
    at = _run(NAMES["demo2"])
    assert "### 권고: 조건부 유지" in [m.value for m in at.markdown]
