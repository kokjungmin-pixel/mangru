"""신·구본 비교 (Frontend · 조재연). Frontend 문서 B4. 사실을 나란히 놓는 것까지 — 해석·신호 판정은 Data.
13F 분기 비교표(compare_holdings), ADV Part 1 임원·소유주 비교(compare_people), ADV 2A Item 2·8 문구 비교(compare_text).
"""
import difflib
import math
import re

from src.config import NEW_OFFICER_WINDOW_MONTHS, TEXT_MATERIAL_SIMILARITY
from src.report.format import fmt_count

SCHEDULE_A = "Form ADV Part 1A Schedule A"
# 비교가 일부만 된 기록의 머리말. 화면이 '핵심 비교가 빠짐'을 가릴 때 collect.comparison_gaps 가 같은 상수로 찾는다 (12/01 재검수)
PEOPLE_UNTYPED = "임원·소유주 비교: 개인·법인 구분이 비어 비교에서 뺌"
PEOPLE_DUPLICATE = "임원·소유주 비교: 같은 사람이 여러 번 나와 비교에서 뺌"
ONE_SIDE_EMPTY = "확인 불가 (한쪽 공시에 비어 있음"
ITEM2_UNKNOWN = "ADV 2A Item 2 '중요 변경 없음' 판정: 확인 불가"
_SUFFIXES = {"JR", "SR", "II", "III", "IV"}


# ---------- 13F 분기 비교 → HoldingChange ----------
def _qindex(period: str) -> int:
    return int(period[:4]) * 4 + int(period[-1])


def compare_holdings(quarters: list[dict], latest_listed: str | None = None) -> tuple[list[dict], list[str]]:
    """최신 분기 vs 바로 앞 분기 → (HoldingChange 목록, unavailable). 비중 = 종목 금액 ÷ 그 분기 전체(ETF 포함).
    비중 변화가 큰 순으로 정렬한다(화면 표 순서). 13F 를 쓰지 않는 운용사에는 부르지 않는다(collect_live).
    latest_listed: 공시 목록의 최신 분기. 그 분기를 받지 못했으면 더 오래된 두 분기의 비교를 '최신'으로 내놓지 않는다."""
    if latest_listed and quarters and quarters[-1]["period"] != latest_listed:
        return [], [f"13F 비교표: 확인 불가 (공시 목록의 최신 분기 {latest_listed} 를 받지 못함, "
                    f"{quarters[-1]['period']} 까지의 비교를 최신으로 쓰지 않음)"]
    if len(quarters) < 2:   # 13F 를 하나도 못 받은 경우(0개)도 '변화 없음'이 아니라 확인 불가
        return [], ["13F 비교표: 확인 불가 (분기가 2개 미만)"]
    old, new = quarters[-2], quarters[-1]
    if _qindex(new["period"]) - _qindex(old["period"]) != 1:   # 빠진 분기를 건너뛴 비교는 '직전 분기 대비'가 아니다
        i = _qindex(new["period"]) - 1
        missing = f"{(i - 1) // 4}Q{(i - 1) % 4 + 1}"
        return [], [f"13F 비교표: 확인 불가 (직전 분기 {missing} 가 없음, {old['period']} 와는 비교하지 않음)"]
    bad = {q["period"]: sum(1 for h in q["holdings"] if not all(math.isfinite(h[k]) and h[k] >= 0 for k in ("value_usd", "shares")))
           for q in (old, new)}
    if any(bad.values()):   # NaN 하나가 합계와 모든 비중을 NaN 으로 만든다
        return [], ["13F 비교표: 확인 불가 (금액·주식 수가 숫자가 아니거나 음수인 종목: "
                    + ", ".join(f"{p} {fmt_count(n, '개')}" for p, n in bad.items() if n) + ")"]
    totals = {q["period"]: sum(h["value_usd"] for h in q["holdings"]) for q in (old, new)}
    zero = [p for p, t in totals.items() if t <= 0]
    if zero:
        return [], [f"13F 비교표: 확인 불가 ({', '.join(zero)} 보유 금액 합계가 0)"]
    before = {h["cusip"]: h for h in old["holdings"]}
    after = {h["cusip"]: h for h in new["holdings"]}
    rows = []
    for cusip in list(after) + [c for c in before if c not in after]:
        a, b = after.get(cusip), before.get(cusip)
        rows.append({"cusip": cusip, "issuer": (a or b)["issuer"], "ticker": (a or {}).get("ticker") or (b or {}).get("ticker"),
                     "kind": "held" if a and b else ("new" if a else "exit"),
                     "shares_before": b["shares"] if b else 0.0, "shares_after": a["shares"] if a else 0.0,
                     "value_before": b["value_usd"] if b else 0.0, "value_after": a["value_usd"] if a else 0.0,
                     "weight_before": b["value_usd"] / totals[old["period"]] if b else 0.0,
                     "weight_after": a["value_usd"] / totals[new["period"]] if a else 0.0})
    rows.sort(key=lambda r: (-abs(r["weight_after"] - r["weight_before"]), r["cusip"]))
    return rows, []


# ---------- ADV Part 1 임원·소유주 비교 → PersonChange ----------
def _words(s: str) -> list[str]:
    return re.sub(r"[^\w\s]", " ", (s or "").upper().replace("&", " AND ")).split()


def person_key(p: dict) -> tuple[str, str]:
    """같은 사람인지 가리는 열쇠. 대문자·문장부호·호칭(JR 등)을 빼고, 개인은 '성 | 이름' 으로 맞춘다.
    성은 쉼표 앞(Schedule A 는 'LAST, FIRST, MIDDLE'), 쉼표가 없으면 마지막 단어('First Middle Last').
    성은 바꾸지 않으므로 'LEE, JAMES, PARK' 와 'PARK, JAMES, LEE' 는 다른 사람이다. 법인(DE/FE)은 단어 순서 그대로."""
    name = p["name"] or ""
    if p["entity_type"] != "I":
        return p["entity_type"] or "?", " ".join(_words(name))
    # shortcut: 쉼표 없는 이름의 여러 단어 성('Van Buren')은 마지막 단어만 성으로 본다. CSV 는 늘 쉼표 형식이라 아직 문제없음
    if "," in name:
        last, given = name.split(",", 1)
        surname = [w for w in _words(last) if w not in _SUFFIXES]
    else:
        words = [w for w in _words(name) if w not in _SUFFIXES]
        surname, given = words[-1:], " ".join(words[:-1])
    return "I", " ".join(surname) + " | " + " ".join(w for w in _words(given) if w not in _SUFFIXES)


def _evidence(part: dict, label: str = "") -> dict:
    return {"source": SCHEDULE_A + label, "url": part["url"], "as_of": part["filed_date"], "page": None, "quote": None}


def _since_cut(new: dict, last_check: str | None) -> tuple[str, bool]:
    """이전본이 없을 때 '새로 취임'으로 볼 기준 연월 → (연월, 그 달 포함 여부).
    직전 점검일이 있으면 그 달 다음부터, 없으면 최신 제출일 기준 최근 NEW_OFFICER_WINDOW_MONTHS 개월 (A8)."""
    if last_check:
        return last_check[:7], False
    y, m = int(new["filed_date"][:4]), int(new["filed_date"][5:7])
    i = y * 12 + m - 1 - NEW_OFFICER_WINDOW_MONTHS
    return f"{i // 12}-{i % 12 + 1:02d}", True


def _change(kind: str, before: dict | None, after: dict | None, evidence: list[dict]) -> dict:
    return {"kind": kind, "name": (after or before)["name"], "before": before, "after": after, "evidence": evidence}


def compare_people(new: dict | None, old: dict | None, last_check: str | None) -> tuple[list[dict], list[str]]:
    """최신본 vs 직전본 AdvPart1 → (PersonChange 목록, unavailable).
    added(최신본에만)·removed(직전본에만)·title_changed·ownership_changed. 근거는 [최신본, 직전본] 순."""
    if not new:
        return [], ["임원·소유주 비교: 확인 불가 (ADV Part 1 최신본 없음)"]
    if not new["people"]:   # Part 1 이 명단을 못 읽으면 [] → 비교하면 전원 삭제가 된다
        return [], ["임원·소유주 비교: 확인 불가 (최신본 Schedule A 명단을 읽지 못함)"]
    if not old or not old["people"]:
        cut, inclusive = _since_cut(new, last_check)
        rows = [_change("added", None, p, [_evidence(new)]) for p in new["people"]
                if p["since"] and (p["since"] >= cut if inclusive else p["since"] > cut)]
        why = "이전본 없음" if not old else "확인 불가 (직전본 Schedule A 명단을 읽지 못함)"
        return rows, [f"임원 제외 여부: {why} → 취임 연월로 새 임원만 찾음"]
    # 개인·법인 구분이 빈 사람은 열쇠가 달라져 가짜 추가·삭제가 생긴다 → 같은 이름은 양쪽 모두 비교에서 뺀다
    loose = lambda p: " ".join(sorted(w for w in _words(p["name"]) if w not in _SUFFIXES))
    untyped = {loose(p) for p in new["people"] + old["people"] if p["entity_type"] not in ("I", "DE", "FE")}
    unavailable = [f"{PEOPLE_UNTYPED}: "
                   f"{', '.join(sorted({p['name'] for p in new['people'] + old['people'] if loose(p) in untyped}))}"
                   ] if untyped else []
    people_new = [p for p in new["people"] if loose(p) not in untyped]
    people_old = [p for p in old["people"] if loose(p) not in untyped]
    keys_new = [person_key(p) for p in people_new]
    keys_old = [person_key(p) for p in people_old]
    dup = {k for ks in (keys_new, keys_old) for k in ks if ks.count(k) > 1}
    if dup:
        unavailable.append(f"{PEOPLE_DUPLICATE}: "
                           f"{', '.join(sorted({p['name'] for p, k in zip(people_new + people_old, keys_new + keys_old) if k in dup}))}")
    before = {k: p for k, p in zip(keys_old, people_old) if k not in dup}
    after = {k: p for k, p in zip(keys_new, people_new) if k not in dup}
    both = [_evidence(new), _evidence(old, " (직전본)")]
    rows = []
    for k, a in after.items():
        b = before.get(k)
        if b is None:
            rows.append(_change("added", None, a, both))
            continue
        # 한쪽 값이 비었으면 바뀐 것인지 알 수 없다 → 변경으로 적지 않고 확인 불가
        for field, kind, label, va, vb in (
                ("title", "title_changed", "직함", " ".join(_words(a["title"])), " ".join(_words(b["title"]))),
                ("ownership_code", "ownership_changed", "지분 코드", (a["ownership_code"] or "").strip(),
                 (b["ownership_code"] or "").strip())):
            if va != vb:
                if va and vb:
                    rows.append(_change(kind, b, a, both))
                else:
                    unavailable.append(f"임원 {a['name']} {label}: {ONE_SIDE_EMPTY}: 직전 {vb or '빈 값'!r}, 최신 {va or '빈 값'!r})")
    rows += [_change("removed", b, None, both) for k, b in before.items() if k not in after]
    return rows, unavailable


# ---------- ADV 2A 문구 비교 → TextChange ----------
TEXT_NEW_MIN_CHARS = 200   # A8: 이 길이 이상 문단이 생기거나 사라지면 실질 변경
# shortcut: A8 에 없는 값(PM 확인 전). 단어 절반도 안 겹치면 같은 문단을 고친 것이 아니라 다른 문단으로 본다
# (무관한 두 문단 0.07, Warburg 2025→2026 고친 문단 짝 0.19~0.84, verified.md 11/25). PM 이 정하면 config 로 옮긴다
TEXT_SAME_PARA_MIN = 0.5
_MONTHS = re.compile(r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b")
_BULLETS = "•\uf0b7"       # \uf0b7 = Symbol 글꼴의 글머리표 (Akre 2025본, 2026본은 •) — verified.md 11/25


def paragraphs(text: str) -> list[str]:
    """Item 본문 → 문단(원문 그대로). 빈 줄이 있으면 빈 줄로 나눈다(A8).
    빈 줄이 없으면(pdfplumber 는 빈 줄을 내지 않음, verified.md 11/21) 줄 끝이 '.'·':' 이고
    다음 줄이 대문자나 글머리표로 시작할 때 나눈다 (PM 11/25 승인). 쪽 번호 줄은 split_items 가 이미 뺐다."""
    if re.search(r"\n[ \t]*\n", text):
        parts = re.split(r"\n[ \t]*\n", text)
    else:
        parts, cur = [], []
        for line in text.splitlines():
            if cur and cur[-1].rstrip().endswith((".", ":")) and re.match(rf"[ \t]*[A-Z{_BULLETS}]", line):
                parts.append("\n".join(cur))
                cur = []
            cur.append(line)
        parts.append("\n".join(cur))
    return [p.strip() for p in parts if p.strip()]


def _norm(p: str) -> list[str]:
    """A8 정규화: 소문자, 숫자·날짜(월 이름) 제거, 공백 정리. 글머리표도 뺀다 — Akre 2025→2026 Item 8 차이가
    글머리표 글자뿐이었다(verified.md 11/21). 단어 목록으로 돌려줘 SequenceMatcher 가 단어 단위로 비교한다."""
    return _MONTHS.sub(" ", re.sub(rf"\d+|[{_BULLETS}]", " ", p.lower())).split()


def _text_ev(part: dict, n: str, quote: str, label: str = "") -> dict:
    return {"source": f"Form ADV Part 2A Item {n}{label}", "url": part["url"], "as_of": part["filed_date"],
            "page": part["pages"].get(n), "quote": quote[:200]}


def _text_row(n: str, new: dict, old: dict | None, before: str, after: str, material: bool) -> dict:
    ev = ([_text_ev(new, n, after)] if after else []) + ([_text_ev(old, n, before, " (직전본)")] if before else [])
    return {"item": n, "before": before, "after": after, "material": material, "evidence": ev}


def _diff_item(n: str, new: dict, old: dict) -> list[dict]:
    """최신본 문단마다 직전본에서 가장 비슷한 문단을 찾는다(정규화 후 같은 문단은 건너뜀).
    유사도 ≥ 기준(0.85) → 표현 수정(material=False). 기준 미만이면, 서로가 가장 비슷하고 유사도 ≥ TEXT_SAME_PARA_MIN 일 때만
    '고친 문단'(material=True), 아니면 '새 문단'(200자 이상만 material). 짝이 없는 직전본 문단은 '사라진 문단'."""
    a, b = paragraphs(new["items"][n]), paragraphs(old["items"][n])
    na, nb = [_norm(p) for p in a], [_norm(p) for p in b]
    same = {tuple(x) for x in na} & {tuple(y) for y in nb}
    ia = [i for i, x in enumerate(na) if tuple(x) not in same]
    ib = [j for j, y in enumerate(nb) if tuple(y) not in same]
    ratio = {(i, j): difflib.SequenceMatcher(None, na[i], nb[j], autojunk=False).ratio() for i in ia for j in ib}
    best_old = {i: max(ib, key=lambda j: (ratio[i, j], -j)) for i in ia} if ib else {}
    best_new = {j: max(ia, key=lambda i: (ratio[i, j], -i)) for j in ib} if ia else {}
    # 줄바꿈만 다시 짜여 문단 경계가 달라진 것(글은 상대편 Item 에 그대로 있음)은 실질 변경이 아니다 (리뷰 11/25)
    full_a, full_b = (f" {' '.join(w for p in ps for w in p)} " for ps in (na, nb))
    moved = lambda i, j: (i is None or f" {' '.join(na[i])} " in full_b) and (j is None or f" {' '.join(nb[j])} " in full_a)
    rows, used = [], set()
    for i in ia:
        j = best_old.get(i)
        if j is not None and (ratio[i, j] >= TEXT_MATERIAL_SIMILARITY
                              or (best_new[j] == i and ratio[i, j] >= TEXT_SAME_PARA_MIN)):
            used.add(j)
            rows.append(_text_row(n, new, old, b[j], a[i], ratio[i, j] < TEXT_MATERIAL_SIMILARITY and not moved(i, j)))
        else:
            rows.append(_text_row(n, new, old, "", a[i], len(a[i]) >= TEXT_NEW_MIN_CHARS and not moved(i, None)))
    rows += [_text_row(n, new, old, b[j], "", len(b[j]) >= TEXT_NEW_MIN_CHARS and not moved(None, j))
             for j in ib if j not in used]
    return rows


def compare_text(new: dict | None, old: dict | None, last_check: str | None,
                 item2: bool | None) -> tuple[list[dict], list[str], list[str]]:
    """최신본 vs 직전본 AdvPart2A → (TextChange 목록, notes, unavailable). 범위는 Item 2·8 (B4).
    PM 11/25: 직전 점검일 뒤에 낸 브로셔만 이번 점검 대상 → 아니면 Item 2 도 Item 8 비교도 하지 않고 notes 에 남긴다.
    Item 2 는 운용사가 밝힌 변경(item2=False)일 때만 before="" 로 넣는다. item2 는 item2_declares_no_change 결과."""
    if not new:
        return [], [], ["ADV 2A 문구 비교: 확인 불가 (최신본 없음)"]
    if last_check and new["filed_date"] <= last_check:
        # '새 브로셔 없음'이라고 쓰지 않는다: IAPD 목록이 저장본이면 더 늦은 브로셔가 있을 수 있다 (unavailable 에 따로 적힘)
        return [], [f"ADV 2A 문구 비교: 생략 (받은 최신 브로셔 {new['filed_date']} 가 직전 점검일 {last_check} 전에 "
                    f"제출됨 → Item 2 는 이번 점검 대상 아님)"], []
    rows, unavailable = [], []
    if item2 is False:
        rows.append(_text_row("2", new, None, "", new["items"]["2"], True))
    elif item2 is None:
        unavailable.append(ITEM2_UNKNOWN)
    if not old:
        return rows, [], unavailable + ["ADV 2A 문구 비교: 이전본 없음 → Item 2 만 처리"]
    missing = [label for label, part in (("최신본", new), ("직전본", old)) if "8" not in part["items"]]
    if missing:
        return rows, [], unavailable + [f"ADV 2A Item 8 문구 비교: 확인 불가 ({'·'.join(missing)}에 Item 8 없음)"]
    return rows + _diff_item("8", new, old), [], unavailable
