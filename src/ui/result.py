"""화면에 그릴 값 만들기 (Frontend · 조재연). 계산은 하지 않고 상태 값을 옮기기만 한다 (B5 "지킬 것").
Streamlit 없이 테스트할 수 있게 app.py 와 나눴다."""
import re

from src.collect import comparison_gaps
from src.config import DEMO_MANAGERS
from src.graph import initial_state, stream_run
from src.llm import is_mock
from src.report.format import fmt_change_pp, fmt_count, fmt_usd, unknown_numbers
from src.report.pdf import render_pdf


# 원문 대조(Data verify_report: 리포트 숫자·인용을 수집한 공시 원문과 대조)가 실제로 동작하는가. 지금은 항상 '통과'를
# 돌려주는 가짜다(src/analysis/verify.py, handoff xfail test_unsourced_number_fails_verification). Data 가 구현하면
# tests/ui/test_app.py::test_source_check_flag_follows_the_data_verifier 가 깨진다 → 그때 True 로 바꾼다.
# 그 전에는 화면이 확인한 범위만 밝히고 '검증 통과'와 최종 PDF 를 주지 않는다 (12/01 재검수: 화면 숫자 검사는 한글 금액
# 표기·직전/최신이 뒤바뀐 금액을 못 보는데 '검증 통과'였다).
SOURCE_CHECK_READY = False
SCREEN_ONLY = ("화면 확인만 통과(원문 대조 전): 분석·토론·리포트가 이 운용사 것이고, 핵심 공시·비교가 빠짐없고, 출처는 모두 이 운용사의 "
               "SEC 공시이며, 리포트의 숫자 표기($·%·%p·배·명)는 모두 신호 값에 있습니다. 한글 금액 표기와 금액의 방향(직전 → 최신)은 "
               "화면이 확인하지 못하고, 숫자·인용의 원문 대조는 아직이라 최종 검증 표시와 PDF 를 보류합니다.")


def progress_line(step: str, s: dict) -> str | None:
    """stream_run 의 한 단계 → 진행 상황 한 줄 (B5 표). 'done' 은 줄을 만들지 않는다."""
    if s["status"] == "failed" and s["notices"]:
        return f"중단: {s['notices'][-1]}"
    if step == "plan":
        p = s["plan"]
        return f"계획: {p['manager_name']}, {'13F 포함' if p['has_13f'] else '13F 제외(ADV만)'}"
    if step == "collect":
        if s["status"] == "early_exit":
            return "새 공시 없음 → 종료"
        d = s["data"]
        return f"수집 완료: 13F {fmt_count(len(d['quarters']), '개')} 분기, ADV 신·구본 (확인 불가 {fmt_count(len(d['unavailable']), '건')})"
    if step == "analyze":
        if _foreign(s, "analysis"):   # 결과 칸과 같은 운용사 일치 기준 (12/01 재검수)
            return "분석 확인 불가: 다른 운용사 분석이 들어옴"
        sig = s["analysis"]["signals"]
        alerts = sum(1 for x in sig if x["level"] == "alert")
        return f"신호 {fmt_count(len(sig), '건')} 감지 (경보 {fmt_count(alerts, '건')}, 관찰 {fmt_count(len(sig) - alerts, '건')})"
    if step == "debate":
        d = s["debate"]
        if _foreign(s, "debate"):     # 샘플의 '토론 완료: 미설명 2건'이 남지 않게 (12/01 재검수)
            return "토론 확인 불가: 이 운용사의 토론 결과가 없음"
        if d["held"]:
            return f"토론 완료: 미설명 {fmt_count(d['unexplained_count'], '건')}"
        failed = debate_failed(s)   # 토론이 필요했는데 못 열었으면 '기준 미달'이 아니다 (Codex 12/01)
        return f"{failed} → 담당자 확인 필요" if failed else "토론 기준 미달 → 토론 없음"
    if step == "draft":
        return "리포트 초안 작성"
    if step == "verify":
        if s["status"] == "running":   # 검증 실패 → 분석·토론 재수행 중(실제 모드). 아직 결과가 아니라 verdict 를 쓰지 않는다
            rerun = [n for n in s["notices"] if n.startswith("검증 실패 →")]
            return rerun[-1] if rerun else "검증 실패 → 다시 실행"
        kind, message = verdict(s)     # 결과 표시·다운로드와 같은 기준
        return "화면 확인만 통과 (원문 대조 전 → 최종 PDF 보류)" if message == SCREEN_ONLY else message
    return None


def _foreign(s: dict, key: str) -> bool:
    """그 단계 결과가 고른 운용사 것이 아닌가 (mismatched 와 같은 기준, 진행 줄용)."""
    return bool(s.get(key)) and s[key].get("manager_id") != (s.get("plan") or {}).get("manager_id")


def mismatched(s: dict) -> list[str]:
    """분석·토론·리포트 중 고른 운용사 것이 아닌 단계 (다른 파트 mock 이 demo1 샘플을 돌려줄 때 생긴다)."""
    mid = (s.get("plan") or {}).get("manager_id")
    return [label for label, key in (("분석", "analysis"), ("토론", "debate"), ("리포트", "draft"))
            if s.get(key) and s[key].get("manager_id") != mid]


def foreign_sources(urls: list[str], data: dict) -> list[str]:
    """고른 운용사의 실제 공시가 아닌 출처 주소. 인정하는 것: 수집한 공시 주소 그대로(ADV 묶음#FilingID, 브로셔)이거나
    그 폴더 아래(13F 공시 폴더), 그 운용사 CIK 의 EDGAR 폴더, 그 CRD 의 IAPD 페이지."""
    parts = [data.get(k) for k in ("adv1_new", "adv1_old", "adv2a_new", "adv2a_old")]
    known = [q["url"] for q in data.get("quarters") or []] + [p["url"] for p in parts if p]
    prefixes = [k for k in known if k.endswith("/")]
    if data.get("cik"):
        prefixes.append(f"https://www.sec.gov/Archives/edgar/data/{int(data['cik'])}/")
    pages = [f"https://adviserinfo.sec.gov/firm/summary/{data['crd']}"] if data.get("crd") else []
    if data.get("crd"):
        prefixes.append(f"https://reports.adviserinfo.sec.gov/reports/ADV/{data['crd']}/")
    return [u for u in urls if u not in known and u not in pages and not any(u.startswith(p) for p in prefixes)]


def missing_core(s: dict) -> list[str]:
    """점검에 꼭 필요한데 받지 못한 공시·비교 (Codex 12/01: 수집이 모두 실패해도 '특이 변화 없음 → 유지' PDF 가 나왔다).
    최신본만이 아니라 신·구본 비교에 필요한 직전본도 본다 (12/01 재검수: Brown 직전 ADV Part 1 만 빠져도 임원 교체를
    비교하지 못한 채 같은 PDF 가 나왔다). 13F 최신 분기 비교(못 만들면 수집이 분기를 분석에 넘기지 않는다),
    ADV Part 1 최신본·직전본의 임원 명단(임원·소유주 비교), ADV 2A 최신본과 — 이번 점검 대상 브로셔면 — 직전본 Item 8."""
    d = s.get("data")
    if not d:
        return []
    out = ["13F 최신 분기 비교"] if (s.get("plan") or {}).get("has_13f") and not d.get("holding_changes") else []
    new1, old1 = d.get("adv1_new"), d.get("adv1_old")
    if not new1:
        out.append("ADV Part 1 최신본")
    else:
        if not new1.get("people"):
            out.append("ADV Part 1 최신본 임원 명단")
        if not old1 or not old1.get("people"):   # 직전본이 없으면 수집은 취임 연월로 '새 임원'만 찾는다(제외·직함 변경 못 봄)
            out.append("ADV Part 1 직전본 임원 명단(임원 교체 비교)")
    new2, old2 = d.get("adv2a_new"), d.get("adv2a_old")
    if not new2:
        out.append("ADV 2A 최신본")
    elif _brochure_in_scope(s, new2):
        if not old2:
            out.append("ADV 2A 직전본(문구 비교)")
        elif "8" not in (new2.get("items") or {}) or "8" not in (old2.get("items") or {}):
            out.append("ADV 2A Item 8(문구 비교)")
    return out + comparison_gaps(d)   # 최신본은 있어도 목록이 오래됐거나 일부만 비교한 곳 (12/01 재검수)


def _brochure_in_scope(s: dict, new2: dict) -> bool:
    """이번 점검 대상 브로셔인가: 직전 점검일 뒤에 낸 것 (수집 compare_text 와 같은 규칙, PM 11/25)."""
    since = last_check_date(s)
    return not since or new2["filed_date"] > since


def debate_failed(s: dict) -> str | None:
    """토론이 필요했는데(분석의 debate_required) 열리지 못했으면 그 사유. 리포트 초안은 이때도 '토론 개시 기준 미달'로
    적는다(PM draft, xfail) — 화면은 그 문장을 쓰지 않는다 (Codex 12/01)."""
    a, d = s.get("analysis") or {}, s.get("debate") or {}
    if not d or not a.get("debate_required") or d.get("held"):
        return None
    return next((w for w in d.get("warnings") or [] if w.startswith("토론 실패")), "토론 실패: 사유 확인 불가")


def last_check_date(s: dict) -> str | None:
    """고른 운용사의 직전 점검일. 수집(collect_live)이 새 공시 여부를 가를 때 쓴 값과 같은 설정값(config.DEMO_MANAGERS)."""
    return (DEMO_MANAGERS.get((s.get("plan") or {}).get("manager_id")) or {}).get("last_check_date")


def early_exit_view(s: dict) -> dict | None:
    """조기 종료(새 공시 없음) → 무엇을 확인했고 왜 끝냈는지 (12/01 PM: Warburg 화면에 보여 줄 것이 없음).
    수집이 새 공시 여부를 가른 공시마다 최신 제출일과 SEC 원문 링크. 날짜는 상태 그대로이고 비교·계산하지 않는다
    (조기 종료는 수집이 모든 제출일을 알고 전부 직전 점검일 이하일 때만 난다, collect._has_new_filing)."""
    if s["status"] != "early_exit" or not s.get("data"):
        return None
    d, plan = s["data"], s.get("plan") or {}

    def line(form: str, part: dict | None, label: str = "최신 제출일") -> str:
        if not part:
            return f"{form} · 확인 불가"
        return f"{form} · {label} {part['filed_date']} · [SEC 원문]({part['url']})"

    if plan.get("has_13f"):
        q = (d.get("quarters") or [None])[-1]
        first = line("Form 13F", q, f"받은 최신 분기 {q['period']} 제출일" if q else "")
    else:
        first = "Form 13F · 쓰지 않음 (주식형 운용사가 아님)"
    since = last_check_date(s)
    return {"lines": [first, line("Form ADV Part 1A", d.get("adv1_new")),
                      line("Form ADV Part 2A 브로셔", d.get("adv2a_new"))],
            "caption": (f"직전 점검일 {since} · " if since else "")
                       + "위 공시의 최신 제출일이 모두 직전 점검일 이전이라 분석·토론·리포트 단계를 실행하지 않았습니다."}


def verdict(s: dict) -> tuple[str, str]:
    """결과 상태 → (표시 종류 success/info/warning/error, 문장). 진행 줄·결과·PDF 다운로드가 모두 이 기준을 쓴다.
    success(= PDF 허용)는 ① 단계마다 고른 운용사 것 ② 출처와 사실 문장 근거가 모두 그 운용사의 실제 공시 ③ 검증 결과가 있고 통과."""
    if s["status"] == "failed":
        return "error", "점검 중단: " + (" / ".join(s["notices"]) or "원인 확인 필요")
    if s["status"] == "early_exit":
        since = f"직전 점검일({d}) 이후" if (d := last_check_date(s)) else "직전 점검 이후"
        return "info", f"{since} 새 공시가 없어 분석·토론 없이 점검을 끝냈습니다."
    no_pdf = " 검증되지 않은 결과라 PDF 를 내려받지 않습니다."
    wrong = mismatched(s)
    if wrong:   # 다른 운용사 수치·출처가 '검증 통과'로 보이면 안 된다
        return "warning", (f"{'·'.join(wrong)} 결과가 고른 운용사({s['plan']['manager_id']})가 아닌 다른 운용사 것입니다"
                           f"(가짜 샘플).{no_pdf}")
    missing = missing_core(s)
    if missing:   # 받지 못한 공시의 변화는 판단하지 않았다 → '변화 없음'으로 보이면 안 된다
        return "warning", (f"핵심 공시·비교가 빠져({', '.join(missing)}) 점검이 완전하지 않습니다. "
                           f"빠진 비교의 변화는 판단하지 않았습니다.{no_pdf}")
    failed = debate_failed(s)
    if failed:
        return "warning", f"토론이 필요한 변화가 있었지만 토론을 완료하지 못했습니다({failed}).{no_pdf}"
    draft, data = s.get("draft") or {}, s.get("data") or {}
    sentences = draft.get("sentences") or []
    urls = [e["url"] for e in draft.get("sources") or []] + [e["url"] for x in sentences for e in x["evidence"]]
    bad = list(dict.fromkeys(foreign_sources(urls, data)))
    if bad:     # 계약 샘플을 조금 바꿔도(경고 한 줄 등) 출처는 가짜 그대로다 → 출처로 가린다
        return "warning", f"출처 {fmt_count(len(bad), '개')}가 이 운용사의 실제 공시가 아닙니다(예: {bad[0]}).{no_pdf}"
    unsourced = sum(1 for x in sentences if x["kind"] == "fact" and not x["evidence"])
    if unsourced:
        return "warning", f"근거가 없는 사실 문장이 {fmt_count(unsourced, '개')} 있습니다.{no_pdf}"
    # 계약의 숫자 검사(Backend·Data 와 같은 함수): 리포트의 숫자 표기가 모두 이 운용사 신호 값으로 설명되는가.
    # Data 검증(verify_report)이 아직 항상 통과를 돌려줘 틀린 금액($999B)도 '검증 통과'였다 (Codex 12/01)
    signals = (s.get("analysis") or {}).get("signals") or []
    unknown = list(dict.fromkeys(t for x in sentences for t in unknown_numbers(x["text"], signals)))
    if unknown:
        return "warning", f"신호에 없는 숫자 {fmt_count(len(unknown), '개')}가 리포트에 있습니다(예: {unknown[0]}).{no_pdf}"
    v = s.get("verify")
    if not v:
        return "warning", f"검증 결과가 없습니다.{no_pdf}"
    if not v["passed"]:
        return "warning", (f"검증 실패: 문장 {fmt_count(len(s['removed_sentences']), '개')}를 리포트에서 뺐습니다."
                           " 검증을 통과하지 못한 리포트라 PDF 를 내려받지 않습니다.")
    if not SOURCE_CHECK_READY:
        return "info", SCREEN_ONLY
    return "success", ("검증 통과 — 숫자·인용의 원문 대조(Data)와 화면 확인(운용사·핵심 공시·출처·근거·숫자 표기)을 "
                       "모두 통과했습니다.")


def pdf_file(s: dict) -> tuple[bytes | None, str, str | None]:
    """→ (PDF, 파일 이름, 못 만든 이유). 검증 통과(verdict 가 success)일 때만 PDF 를 만든다."""
    mid = (s.get("plan") or {}).get("manager_id", "unknown")
    name = f"mangru_{mid}_{(s.get('draft') or {}).get('as_of', '')}.pdf"
    kind, message = verdict(s)
    if s["status"] == "early_exit":
        return None, name, "새 공시가 없어 리포트·PDF 를 만들지 않았습니다. 확인한 공시는 위 목록에 있습니다."
    if s["status"] != "done" or not s.get("draft"):
        return None, name, "리포트가 만들어지지 않아 PDF 가 없습니다."
    if message == SCREEN_ONLY:
        return None, name, "숫자·인용의 원문 대조 전이라 최종 PDF 를 보류합니다."
    if kind != "success":
        return None, name, message
    removed = s.get("removed_sentences") or []
    # PM render_pdf 는 하단에 지운 문장 원문을 다시 싣는다(xfail) → 건수만 넘긴다 (Codex 12/01)
    shown = [f"근거·숫자 문제로 {fmt_count(len(removed), '개')} 삭제 (원문은 싣지 않음)"] if removed else []
    try:
        return render_pdf({**s, "removed_sentences": shown}), name, None
    except Exception as e:  # noqa: BLE001 — PDF 실패가 화면 전체를 멈추지 않게
        return None, name, f"PDF 생성 실패: {type(e).__name__}: {e}"


def manager_facts(s: dict) -> list[str]:
    """운용사 정보(최신 ADV Part 1). 값은 상태 그대로, 표기는 format.py."""
    p = (s.get("data") or {}).get("adv1_new")
    if not p:
        return ["운용사 정보: 확인 불가"]
    show = lambda v, f: "확인 불가" if v is None else f(v)
    return [f"운용자산 {show(p['aum_usd'], fmt_usd)}", f"직원 {show(p['employees'], lambda n: fmt_count(n, '명'))}",
            f"사모펀드 {show(p['private_funds'], lambda n: fmt_count(n, '개'))}",
            f"기준: ADV 제출일 {p['filed_date']} ({p['url']})"]


HOLDING_KINDS = {"new": "신규 편입", "exit": "편출", "held": "계속 보유"}   # 직전에 없음 / 최신에 없음 / 둘 다 있음 (사실만)


def holding_table(s: dict) -> dict | None:
    """13F 분기 비교표(B4) → {"title", "rows", "evidence"}. 표가 없으면 None (13F 제외 운용사, 확인 불가).
    순서는 collect 가 정한 그대로(비중 변화가 큰 순). 비중은 13F 공시 전체(ETF 포함) 기준이라 Data 지표와 다를 수 있어
    제목에 밝힌다. 값은 상태 그대로이고 표기만 format.py 로 한다."""
    d = s.get("data") or {}
    changes = d.get("holding_changes") or []
    if not changes or len(d.get("quarters") or []) < 2:
        return None
    old, new = d["quarters"][-2], d["quarters"][-1]    # compare_holdings 가 비교한 두 분기
    rows = [{"종목": h["issuer"] + (f" ({h['ticker']})" if h["ticker"] else ""),
             "구분": HOLDING_KINDS[h["kind"]],
             "비중 (직전 → 최신)": fmt_change_pp(h["weight_before"], h["weight_after"]),
             "주식 수": f"{fmt_count(h['shares_before'], '주')} → {fmt_count(h['shares_after'], '주')}",
             "금액": f"{fmt_usd(h['value_before'])} → {fmt_usd(h['value_after'])}"} for h in changes]
    evidence = [{"source": f"Form 13F {q['period']}", "url": q["url"], "as_of": q["report_date"],
                 "page": None, "quote": None} for q in (new, old)]
    return {"title": f"13F 보유 비교 ({old['period']} → {new['period']}, 13F 보유 전체 기준)",
            "rows": rows, "evidence": evidence}


# ---------- B5 결과 세 칸 ----------
LEVEL_BADGES = {"alert": ("경보", "red"), "watch": ("관찰", "yellow")}   # B5: 강조색은 경보(빨강)·관찰(노랑)에만
SIGNAL_KINDS = {"strategy_drift": "전략 이탈", "key_person": "핵심 인력", "peer_anomaly": "Peer 대비 이상"}
_MD_SPECIAL = "\\`*~$[]"   # 어디에 있어도 서식이 되는 글자
# 밑줄은 단어 사이(ADV_Filing_Data, URL 의 crd_iapd)면 기울임이 되지 않으므로 그대로 두고, 단어 끝의 밑줄('_핵심_')만 막는다
_MD_UNDERSCORE = re.compile(r"(?<![0-9A-Za-z])_|_(?![0-9A-Za-z])")
# 줄 머리에서만 서식이 되는 것: 제목(#)·인용(>)·목록(-, +, '1.')·구분선/제목 밑줄(=, -)
_MD_LINE_HEAD = re.compile(r"(?m)^([ \t]*)([#>+=-]|\d+(?=[.)]))")


def md(text: str) -> str:
    """Streamlit 마크다운에서 글자 그대로 보이게. '$12B → $7.8B' 가 수식으로, '*'·'_핵심_' 이 기울임으로, '[주의]' 가 링크로,
    줄 머리의 '#'·'- '·'2026. ' 이 제목·목록으로 바뀌지 않게 한다 (리뷰 11/30: LLM 문장이 그대로 들어온다)."""
    out = _MD_UNDERSCORE.sub(r"\\_", "".join("\\" + ch if ch in _MD_SPECIAL else ch for ch in text))
    return _MD_LINE_HEAD.sub(lambda m: m.group(1) + (m.group(2) + "\\" if m.group(2)[0].isdigit() else "\\" + m.group(2)), out)


def sentence_line(x: dict) -> str:
    """리포트 문장 한 줄. 사실 문장은 옆에 출처 링크(문서명, 기준일), 의견은 '(의견)' (B5 "지킬 것")."""
    line = md(x["text"])
    if x["kind"] == "opinion":
        return line + " _(의견)_"
    links = [f"[{md(e['source'])}, {e['as_of']}]({e['url']})" for e in x["evidence"]]
    return " · ".join([line] + links)


def result_view(s: dict) -> dict | None:
    """검증을 거친 리포트 초안(draft) → 세 칸(신호 카드 | 변화별 토론 | 선택지) + 권고·미팅 질문. 초안이 없으면 None.
    문장은 초안에 남은 것만 쓴다(검증에서 지운 문장이 화면에 다시 나오지 않게). 신호 등급·종류·순서만 분석 결과에서 가져온다."""
    draft = s.get("draft")
    if not draft:
        return None
    sentences = draft["sentences"]
    signals = (s.get("analysis") or {}).get("signals") or []
    ids = {sig["id"] for sig in signals}
    of = lambda section: [x for x in sentences if x["section"] == section]
    cards = [{"id": sig["id"], "title": f"변화 {i} · {SIGNAL_KINDS[sig['kind']]}", "badge": LEVEL_BADGES[sig["level"]],
              "changes": [x for x in of("changes") if sig["id"] in x["signal_ids"]],
              "debate": [x for x in of("debate") if sig["id"] in x["signal_ids"]]}
             for i, sig in enumerate(signals, 1)]
    options = []
    for x in of("options"):   # draft 형식 "유지 (권고): 근거 …"
        head, _, body = x["text"].partition(": ")
        options.append({"label": head.removesuffix(" (권고)"), "recommended": head.endswith(" (권고)"),
                        "body": body, "sentence": x})
    rec = of("recommendation")
    view = {"recommendation": rec[0]["text"] if rec else None, "signals": cards,
            "other_changes": [x for x in of("changes") if not ids & set(x["signal_ids"])],
            "other_debate": [x for x in of("debate") if not ids & set(x["signal_ids"])],
            "options": options, "questions": [x["text"] for x in of("questions")], "withheld": {}, "note": None}
    return _withhold(s, view)


AREAS = ("recommendation", "changes", "debate", "options", "questions")


def _withhold(s: dict, view: dict) -> dict:
    """믿을 수 없는 칸은 내용을 비우고 이유만 남긴다 (Codex 12/01: PDF 만 막고 화면에는 다른 운용사 토론·
    사실이 아닌 '토론 기준 미달'·'특이 변화 없음'이 그대로 나왔다). view["withheld"] = {칸: 대신 보일 문장}."""
    wrong, w = mismatched(s), {}
    if "분석" in wrong or "리포트" in wrong:
        w = dict.fromkeys(AREAS, "확인 불가: 이 운용사의 분석 결과가 아닙니다(다른 운용사 샘플이 들어와 보여 주지 않음).")
    elif "토론" in wrong:
        w = dict.fromkeys(("recommendation", "debate", "options", "questions"),
                          "토론 확인 불가: 이 운용사의 토론 결과가 없습니다(다른 운용사 토론이 들어와 보여 주지 않음).")
    else:
        if failed := debate_failed(s):
            w["debate"] = f"토론을 완료하지 못했습니다({failed}). 담당자 확인이 필요합니다."
        if missing := missing_core(s):
            # 빠진 비교에 다른 변화가 있을 수 있어 권고·선택지는 신호가 있어도 '판단 보류' (12/01 재검수)
            w.update(dict.fromkeys(("recommendation", "options"),
                                   f"판단 보류: 빠진 핵심 비교({', '.join(missing)})가 있어 권고를 내지 않습니다."))
            if view["signals"]:
                view["note"] = f"빠진 핵심 비교({', '.join(missing)})의 변화는 판단하지 않았습니다."
            else:
                w.update(dict.fromkeys(AREAS, f"판단 보류: 빠진 핵심 비교({', '.join(missing)})가 있어 "
                                              "'특이 변화 없음'으로 볼 수 없습니다."))
    if "changes" in w:
        view["signals"], view["other_changes"] = [], []
    if "debate" in w:
        view["signals"] = [{**c, "debate": []} for c in view["signals"]]
        view["other_debate"] = []
    if "options" in w:
        view["options"] = []
    if "questions" in w:
        view["questions"] = []
    if "recommendation" in w:
        view["recommendation"] = None
    view["withheld"] = w
    return view


MOCK_REQUIRED = ("데모 모드는 모의 LLM(LLM_MOCK=1, 기본값)에서만 실행합니다. 지금 설정은 실제 모델 호출이라 점검을 "
                 "시작하지 않았습니다 (저장본과 맞지 않는 분석이 외부 모델을 부르지 않게).")


def demo_ready(demo_mode: bool = True) -> str | None:
    """데모를 시작해도 되는가 — 안 되면 그 이유. 데모 모드는 저장본만 쓰므로(A9) 모의 LLM 이 켜져 있어야 한다.
    공용 환경 변수는 바꾸지 않고 확인만 한다: 한 프로세스에서 여러 요청이 돌아, 요청마다 LLM_MOCK 을 바꾸면 동시에 돈
    다른 데모가 실제 모델 경로에 들어갈 수 있다 (Codex 12/01 재검수)."""
    return MOCK_REQUIRED if demo_mode and not is_mock() else None


def run_check(manager_name: str, demo_mode: bool = True) -> dict:
    """그래프를 한 번 돌려 화면에 보관할 결과를 만든다. 데모 모드인데 모의 LLM 이 아니면 시작하지 않는다(demo_ready)."""
    request = f"{manager_name} 반기 점검 준비해줘"
    lines, state = [], None
    if why := demo_ready(demo_mode):
        state = {**initial_state(request, demo_mode), "status": "failed", "notices": [why]}
    else:
        for ev in stream_run(request, demo_mode=demo_mode):
            state = ev["state"]
            line = progress_line(ev["step"], state) if ev["step"] != "done" else None
            if line and line not in lines:
                lines.append(line)
    pdf, name, pdf_error = pdf_file(state)
    return {"manager_name": manager_name, "state": state, "lines": lines, "pdf": pdf, "pdf_name": name,
            "pdf_error": pdf_error}
