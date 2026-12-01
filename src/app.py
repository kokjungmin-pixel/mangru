"""Streamlit 화면 (Frontend · 조재연). 실행: streamlit run src/app.py
구성(B5): 운용사 선택 → 실행 → 진행 상황 → 결과(권고 한 줄 · 세 칸[감지된 변화 | 변화별 토론 | 선택지별 근거] ·
미팅 질문 · 13F 비교표 · 알림 · 출처 · 운용사 정보) → PDF 다운로드.
화면 값은 src/ui/result.py 가 상태에서 옮겨 만들고, 여기서는 그리기만 한다(계산하지 않음).
실행 결과는 st.session_state 에 두어 화면을 다시 그려도 그래프를 또 돌리지 않고 결과가 남는다 (B5 "지킬 것").
TODO(조재연): 실제 모드 스위치(API 키가 있을 때만, A9).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # streamlit 실행 시 src 찾기

import streamlit as st

from src.config import DEMO_MANAGERS
from src.report.draft import OPTION_LABELS
from src.report.format import fmt_count
from src.ui.result import (demo_ready, early_exit_view, holding_table, manager_facts, md, result_view, run_check,
                           sentence_line, verdict)


def _lines(items):
    for x in items:
        st.markdown(sentence_line(x))


st.set_page_config(page_title="망루", page_icon="🗼", layout="wide")
st.title("망루 — 위탁운용사 점검 AI")
st.caption("데모 모드: 미리 받아 둔 SEC 공시 저장본으로 실행합니다.")
name = st.selectbox("운용사", [m["name"] for m in DEMO_MANAGERS.values()])
if not_ready := demo_ready():   # 모의 LLM 이 아니면 데모를 시작하지 않는다 (공용 설정은 바꾸지 않음)
    st.warning(md(not_ready))
if st.button("점검 시작"):
    with st.spinner("점검 중…"):
        st.session_state["result"] = run_check(name)

res = st.session_state.get("result")
if res:
    s = res["state"]
    st.subheader(f"결과: {res['manager_name']}")
    for line in res["lines"]:
        st.write(f"✅ {md(line)}")
    kind, message = verdict(s)
    getattr(st, kind)(md(message))
    exit_view = early_exit_view(s)
    if exit_view:   # 새 공시 없음: 무엇을 확인하고 왜 끝냈는지 (제출일·SEC 원문)
        st.markdown("#### 확인한 공시")
        for line in exit_view["lines"]:
            st.markdown(line)
        st.caption(exit_view["caption"])
    view = result_view(s)
    withheld = view["withheld"] if view else {}
    if "recommendation" in withheld:   # 다른 운용사 토론·자료 부족이면 권고를 보이지 않는다 (Codex 12/01)
        st.markdown("### 권고: " + ("판단 보류" if withheld["recommendation"].startswith("판단 보류") else "확인 불가"))
        st.caption(md(withheld["recommendation"]))
    elif s.get("debate"):
        unverified = " (미검증)" if kind != "success" else ""   # 경고 상태의 권고가 확정처럼 보이지 않게
        st.markdown(f"### 권고{unverified}: {OPTION_LABELS[s['debate']['recommendation']]}")
        st.caption((md(view["recommendation"]) + " · " if view and view["recommendation"] else "")
                   + "공시 변화에 한정한 권고이며 최종 결정은 담당자가 합니다.")
    for label, items in (("알림", s["notices"]), ("확인 불가", s["unavailable"]),
                         ("검증에서 삭제된 문장", s["removed_sentences"])):
        if items:
            with st.expander(f"{label} {fmt_count(len(items), '건')}"):
                for it in items:
                    st.write(f"- {md(it)}")
    if view:
        left, mid, right = st.columns(3, gap="medium")
        with left:
            st.markdown("#### 감지된 변화")
            if "changes" in withheld:
                st.markdown(md(withheld["changes"]))
            if view["note"]:
                st.caption(md(view["note"]))
            for c in view["signals"]:
                with st.container(border=True):
                    st.badge(c["badge"][0], color=c["badge"][1])
                    st.markdown(f"**{c['title']}**")
                    _lines(c["changes"])
            _lines(view["other_changes"])
        with mid:
            st.markdown("#### 변화별 토론")
            if "debate" in withheld:
                st.markdown(md(withheld["debate"]))
            for c in view["signals"]:
                if c["debate"]:
                    with st.container(border=True):
                        st.markdown(f"**{c['title']}**")
                        _lines(c["debate"])
            _lines(view["other_debate"])
        with right:
            st.markdown("#### 선택지별 근거")
            if "options" in withheld:
                st.markdown(md(withheld["options"]))
            for o in view["options"]:
                with st.container(border=True):
                    st.markdown(f"**{md(o['label'])}**" + (" · 권고" if o["recommended"] else ""))
                    st.markdown(md(o["body"]) + " _(의견)_")
        if "questions" in withheld:
            st.markdown("#### 미팅 질문")
            st.markdown(md(withheld["questions"]))
        elif view["questions"]:
            st.markdown("#### 미팅 질문")
            st.markdown("\n".join(f"{i}. {md(q)}" for i, q in enumerate(view["questions"], 1)))
    table = holding_table(s)
    if table:   # 수집한 사실 그대로 (해석·신호 판정은 위 '감지된 변화')
        st.markdown(f"#### {table['title']}")
        st.dataframe(table["rows"], hide_index=True)
        st.caption("비중 변화가 큰 순 · 출처: " + " / ".join(
            f"[{e['source']}, 기준일 {e['as_of']}]({e['url']})" for e in table["evidence"]))
    if (s.get("draft") or {}).get("sources"):
        with st.expander(f"출처 {fmt_count(len(s['draft']['sources']), '건')}"):
            for e in s["draft"]["sources"]:
                st.markdown(f"- [{md(e['source'])}]({e['url']}) · 기준일 {e['as_of']}")
    if s.get("data"):
        st.caption(md(" · ".join(manager_facts(s))))
    if res["pdf"]:
        st.download_button("PDF 다운로드", data=res["pdf"], file_name=res["pdf_name"], mime="application/pdf")
    else:
        st.caption(res["pdf_error"])
