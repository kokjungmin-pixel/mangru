"""⑥ 검증 — verify_report (Data · 김지유, Data 문서 B6).

리포트 초안의 숫자·인용을 원본과 대조한다. **검증은 전부 코드다.** LLM 에게
"맞는지 봐줘"라고 시키지 않는다.

검사 6가지
1. 근거 없는 사실 문장        kind="fact" 인데 evidence 가 비었다        → unsupported_idx
2. 숫자                      unknown_numbers(문장, 그 운용사 신호 전체)  → "신호에 없는 숫자"
3. 개수·점수                  N건 은 리포트 개수 중 하나, N점 은 그 문장
                             signal_ids 의 심판 점수 중 하나             → "개수에 없는 숫자" /
                                                                          "심판 점수에 없는 숫자"
4. 인용                      evidence.quote 가 ADV 본문에 실제로 있는가  → "원문에 없는 인용"
5. 모든 신호 인용             신호 id 가 어느 문장에도 없다                → uncited_signals
6. 저장본 어긋남              detect_signals(data) 를 다시 돌려 숫자 비교  → "신호 값이 원본과 다름"

판정
- passed = 불일치 0개 and 인용되지 않은 신호 0개. 1번만 있으면 통과다
  (그 문장은 PM 이 삭제하고 리포트에 내역을 표시한다).
- failed_step: 6번이 있으면 "analysis". 아니고 debate/options/questions 문장의
  불일치가 있으면 "debate". 그 밖(=changes 문장의 숫자, 인용되지 않은 신호)은 리포트
  조립 코드의 문제라 다시 돌려도 고쳐지지 않으므로 None 으로 두고 PM 에게 버그로 알린다.

잡는 것: LLM 이 만든 숫자, 원문에 없는 인용, 빠진 신호, 저장본끼리 어긋난 값.
못 잡는 것: 계산식 자체가 틀린 경우(6번은 같은 코드로 다시 계산하므로).
            이건 B2 손 계산 테스트와 B7 수동 검수(docs/number_audit.md)로 잡는다.
"""
from __future__ import annotations

import logging

from src.analysis.signals import detect_signals
# 인용 비교는 전략 인용을 만들 때와 같은 규칙이어야 한다(연속 공백 정리 + 둥근따옴표 → 곧은따옴표).
# 저장된 quote 가 이미 이 규칙으로 정리된 문자열이라, 다른 규칙으로 비교하면 멀쩡한 인용이 걸린다.
from src.analysis.strategy import _norm as _norm_text
from src.report.format import fmt_count, number_tokens, unknown_numbers
from src.state import (AnalysisResult, DebateResult, ManagerData, Mismatch, ReportDraft,
                       Signal, VerifyResult)

log = logging.getLogger(__name__)

NUMERIC_FIELDS = ("before", "after", "change", "active_change", "percentile", "peer_median")
TOLERANCE = 1e-9
RERUN_SECTIONS = {"debate", "options", "questions"}
DRIFT_REASON = "신호 값이 원본과 다름"
SCORE_PARTS = ("numbers", "grounds", "rebuttal", "limits")


def verify_report(draft: ReportDraft, analysis: AnalysisResult, debate: DebateResult,
                  data: ManagerData) -> VerifyResult:
    sentences = (draft or {}).get("sentences") or []
    signals: list[Signal] = (analysis or {}).get("signals") or []

    count_tokens = _count_tokens(signals, debate)
    score_tokens = _score_tokens(debate)
    adv_bodies = _adv_bodies(data)

    mismatches: list[Mismatch] = []
    unsupported_idx: list[int] = []

    for i, sent in enumerate(sentences):
        text = sent.get("text") or ""

        # 1. 근거 없는 사실 문장
        if sent.get("kind") == "fact" and not (sent.get("evidence") or []):
            unsupported_idx.append(i)

        # 2. 신호로 설명되지 않는 숫자 ('건'·'점'은 3번에서 따로 본다)
        for token in unknown_numbers(text, signals):
            mismatches.append(_mismatch(i, token, "신호에 없는 숫자"))

        # 3. 개수(N건)와 심판 점수(N점)
        allowed_scores: set[str] = set()
        for sid in sent.get("signal_ids") or []:
            allowed_scores |= score_tokens.get(sid, set())
        for token in number_tokens(text, include_report_units=True):
            if token.endswith("건") and token not in count_tokens:
                mismatches.append(_mismatch(i, token, "개수에 없는 숫자"))
            elif token.endswith("점") and token not in allowed_scores:
                mismatches.append(_mismatch(i, token, "심판 점수에 없는 숫자"))

        # 4. 인용이 ADV 본문에 실제로 있는가
        for ev in sent.get("evidence") or []:
            quote = _norm_text(ev.get("quote") or "")
            if quote and not any(quote in body for body in adv_bodies):
                mismatches.append(_mismatch(i, ev.get("quote"), "원문에 없는 인용"))

    # 5. 리포트에 한 번도 인용되지 않은 신호
    cited = {sid for sent in sentences for sid in (sent.get("signal_ids") or [])}
    uncited_signals = [s["id"] for s in signals if s.get("id") not in cited]

    # 6. 저장본과 원본이 어긋났는가
    mismatches += _drift(signals, data, sentences)

    passed = not mismatches and not uncited_signals
    return {"passed": passed, "failed_step": _failed_step(mismatches, sentences),
            "mismatches": mismatches, "unsupported_idx": unsupported_idx,
            "uncited_signals": uncited_signals}


# ----------------------------------------------------------------------
def _mismatch(sentence_idx: int, token, reason: str) -> Mismatch:
    return {"sentence_idx": sentence_idx, "token": token or "", "reason": reason}


def _count_tokens(signals: list[Signal], debate: DebateResult) -> set[str]:
    """리포트에 써도 되는 'N건': 신호 수, 경보 수, 관찰 수, 미설명 수, 설명됨 수."""
    d = debate or {}
    verdicts = d.get("verdicts") or []
    counts = (len(signals),
              sum(1 for s in signals if s.get("level") == "alert"),
              sum(1 for s in signals if s.get("level") == "watch"),
              int(d.get("unexplained_count") or 0),
              sum(1 for v in verdicts if v.get("status") == "explained"))
    return {fmt_count(n, "건") for n in counts}


def _score_tokens(debate: DebateResult) -> dict[str, set[str]]:
    """신호 id → 그 신호에 대해 써도 되는 'N점' (항목별 점수와 양측 각각의 합계)."""
    out: dict[str, set[str]] = {}
    for v in (debate or {}).get("verdicts") or []:
        tokens: set[str] = set()
        for side in ("keep", "terminate"):
            score = v.get(side) or {}
            values = [score.get(k) for k in SCORE_PARTS]
            values = [x for x in values if isinstance(x, (int, float)) and not isinstance(x, bool)]
            tokens |= {fmt_count(int(x), "점") for x in values}
            tokens.add(fmt_count(int(sum(values)), "점"))
        out.setdefault(v.get("signal_id"), set()).update(tokens)
    return out


def _adv_bodies(data: ManagerData) -> list[str]:
    """ADV 2A 최신본·직전본의 모든 Item 본문 (비교용으로 정리한 것)."""
    bodies = []
    for key in ("adv2a_new", "adv2a_old"):
        adv = (data or {}).get(key) or {}
        for body in (adv.get("items") or {}).values():
            if body:
                bodies.append(_norm_text(body))
    return bodies


def _drift(signals: list[Signal], data: ManagerData, sentences: list) -> list[Mismatch]:
    """저장된 신호의 숫자가 지금 다시 계산한 값과 같은가."""
    try:
        fresh = {s["id"]: s for s in detect_signals(data)}
    except Exception as e:                       # 다시 계산할 수 없으면 이 검사만 건너뛴다
        log.warning("저장본 대조를 건너뜀(신호 재계산 실패): %s", e)
        return []
    out: list[Mismatch] = []
    for s in signals:
        sid = s.get("id")
        idx = next((i for i, sent in enumerate(sentences)
                    if sid in (sent.get("signal_ids") or [])), -1)
        now = fresh.get(sid)
        if now is None or _differs(s, now):
            out.append(_mismatch(idx, sid, DRIFT_REASON))
    return out


def _differs(saved: Signal, now: Signal) -> bool:
    for key in NUMERIC_FIELDS:
        a, b = saved.get(key), now.get(key)
        if a is None and b is None:
            continue
        if a is None or b is None or abs(float(a) - float(b)) > TOLERANCE:
            return True
    return False


def _failed_step(mismatches: list[Mismatch], sentences: list):
    if any(m["reason"] == DRIFT_REASON for m in mismatches):
        return "analysis"
    for m in mismatches:
        i = m["sentence_idx"]
        if 0 <= i < len(sentences) and sentences[i].get("section") in RERUN_SECTIONS:
            return "debate"
    return None
