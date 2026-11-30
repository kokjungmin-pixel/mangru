"""화면에 그릴 값 만들기 (Frontend · 조재연). 계산은 하지 않고 상태 값을 옮기기만 한다 (B5 "지킬 것").
Streamlit 없이 테스트할 수 있게 app.py 와 나눴다."""
import re

from src.config import DEMO_MANAGERS
from src.graph import stream_run
from src.report.format import fmt_change_pp, fmt_count, fmt_usd
from src.report.pdf import render_pdf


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
        sig = s["analysis"]["signals"]
        alerts = sum(1 for x in sig if x["level"] == "alert")
        return f"신호 {fmt_count(len(sig), '건')} 감지 (경보 {fmt_count(alerts, '건')}, 관찰 {fmt_count(len(sig) - alerts, '건')})"
    if step == "debate":
        d = s["debate"]
        return f"토론 완료: 미설명 {fmt_count(d['unexplained_count'], '건')}" if d["held"] else "토론 기준 미달 → 토론 없음"
    if step == "draft":
        return "리포트 초안 작성"
    if step == "verify":
        if s["status"] == "running":   # 검증 실패 → 분석·토론 재수행 중(실제 모드). 아직 결과가 아니라 verdict 를 쓰지 않는다
            rerun = [n for n in s["notices"] if n.startswith("검증 실패 →")]
            return rerun[-1] if rerun else "검증 실패 → 다시 실행"
        return verdict(s)[1]           # 결과 표시·다운로드와 같은 기준
    return None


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
    draft, data = s.get("draft") or {}, s.get("data") or {}
    sentences = draft.get("sentences") or []
    urls = [e["url"] for e in draft.get("sources") or []] + [e["url"] for x in sentences for e in x["evidence"]]
    bad = list(dict.fromkeys(foreign_sources(urls, data)))
    if bad:     # 계약 샘플을 조금 바꿔도(경고 한 줄 등) 출처는 가짜 그대로다 → 출처로 가린다
        return "warning", f"출처 {fmt_count(len(bad), '개')}가 이 운용사의 실제 공시가 아닙니다(예: {bad[0]}).{no_pdf}"
    unsourced = sum(1 for x in sentences if x["kind"] == "fact" and not x["evidence"])
    if unsourced:
        return "warning", f"근거가 없는 사실 문장이 {fmt_count(unsourced, '개')} 있습니다.{no_pdf}"
    v = s.get("verify")
    if not v:
        return "warning", f"검증 결과가 없습니다.{no_pdf}"
    if not v["passed"]:
        return "warning", (f"검증 실패: 문장 {fmt_count(len(s['removed_sentences']), '개')}를 리포트에서 뺐습니다."
                           " 검증을 통과하지 못한 리포트라 PDF 를 내려받지 않습니다.")
    return "success", "검증 통과"


def pdf_file(s: dict) -> tuple[bytes | None, str, str | None]:
    """→ (PDF, 파일 이름, 못 만든 이유). 검증 통과(verdict 가 success)일 때만 PDF 를 만든다."""
    mid = (s.get("plan") or {}).get("manager_id", "unknown")
    name = f"mangru_{mid}_{(s.get('draft') or {}).get('as_of', '')}.pdf"
    kind, message = verdict(s)
    if s["status"] == "early_exit":
        return None, name, "새 공시가 없어 리포트·PDF 를 만들지 않았습니다. 확인한 공시는 위 목록에 있습니다."
    if s["status"] != "done" or not s.get("draft"):
        return None, name, "리포트가 만들어지지 않아 PDF 가 없습니다."
    if kind != "success":
        return None, name, message
    try:
        return render_pdf(s), name, None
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
    return {"recommendation": rec[0]["text"] if rec else None, "signals": cards,
            "other_changes": [x for x in of("changes") if not ids & set(x["signal_ids"])],
            "other_debate": [x for x in of("debate") if not ids & set(x["signal_ids"])],
            "options": options, "questions": [x["text"] for x in of("questions")]}


def run_check(manager_name: str, demo_mode: bool = True) -> dict:
    """그래프를 한 번 돌려 화면에 보관할 결과를 만든다."""
    lines, state = [], None
    for ev in stream_run(f"{manager_name} 반기 점검 준비해줘", demo_mode=demo_mode):
        state = ev["state"]
        line = progress_line(ev["step"], state) if ev["step"] != "done" else None
        if line and line not in lines:
            lines.append(line)
    pdf, name, pdf_error = pdf_file(state)
    return {"manager_name": manager_name, "state": state, "lines": lines, "pdf": pdf, "pdf_name": name,
            "pdf_error": pdf_error}
