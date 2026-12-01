"""② 수집 — collect (Frontend · 조재연). Frontend 문서 B3 "조립".
- demo_mode=True : data_cache/demo/<id>/manager_data.json 을 읽는다. 없으면 어떤 파일이 없는지 알려 주는 오류.
- demo_mode=False: 13F(주식형만)·ADV Part 1·ADV 2A 를 SEC 에서 받아 조립한다. 저장은 명령줄
  `python -m src.collect demo1 --live` 만 한다(테스트가 실제 모드로 돌 때 데모 저장본을 덮어쓰지 않게).
신·구본 비교는 compare.py (13F 비교표·임원 변경·ADV 2A Item 2·8 문구).
"""
import json
from datetime import datetime, timezone

from src.collect.compare import (ITEM2_UNKNOWN, ONE_SIDE_EMPTY, PEOPLE_DUPLICATE, PEOPLE_UNTYPED, compare_holdings,
                                 compare_people, compare_text)
from src.collect.form_adv import ADV2A_STALE, IAPD_STALE, collect_adv1, collect_adv2a, item2_declares_no_change
from src.config import DEMO_DIR, DEMO_MANAGERS
from src.report.format import fmt_count
from src.state import ManagerData, Plan
from src.validate import validate

DEMO_FILE = "manager_data.json"


def _has_new_filing(last_check: str | None, latest: dict[str, str | None]) -> tuple[bool, list[str]]:
    """latest: {공시 이름: 최신 제출일 또는 None(받지 못함)}. 조기 종료는 모든 공시의 제출일을 알고 전부 기준일 이하일 때만."""
    if last_check is None:
        return True, []
    known = [d for d in latest.values() if d]
    if any(d > last_check for d in known):
        return True, []
    missing = [k for k, d in latest.items() if not d]
    if missing:   # 받지 못한 공시가 새로 나왔을 수 있으니 조기 종료하지 않는다
        return True, [f"새 공시 여부: 확인 불가 ({', '.join(missing)} 제출일을 받지 못함) → 조기 종료하지 않고 점검"]
    return False, []


def comparison_gaps(data: dict) -> list[str]:
    """수집 기록(unavailable)으로 본, 최신본은 있어도 핵심 비교가 일부만 된 곳 (화면 '판단 보류'용, 12/01 재검수).
    ① ADV 2A 목록을 오래된 저장본으로 대체(더 늦게 낸 브로셔가 있을 수 있음) ② 임원 일부를 비교하지 못함(한쪽에 빈 직함·
    지분 코드, 개인·법인 구분 없음, 같은 사람이 여러 번) ③ 이번 점검 대상 브로셔의 Item 2 판정 불가(대상이 아니면 기록이 없다).
    기록 문구는 compare·form_adv 의 상수와 같다."""
    un = data.get("unavailable") or []
    gaps = []
    if any(u.startswith(ADV2A_STALE) for u in un):
        gaps.append("ADV 2A 최신본(목록이 최신인지 모름)")
    if any(u.startswith((PEOPLE_UNTYPED, PEOPLE_DUPLICATE)) or (u.startswith("임원 ") and ONE_SIDE_EMPTY in u) for u in un):
        gaps.append("임원·소유주 비교 일부(직함·지분 코드·개인/법인 구분이 비었거나 같은 사람이 여러 번 나와 비교하지 못한 사람)")
    if any(u.startswith(ITEM2_UNKNOWN) for u in un):
        gaps.append("ADV 2A Item 2 판정(이번 점검 대상 브로셔)")
    return gaps


def collect_live(manager_id: str) -> ManagerData:
    """SEC 에서 받아 ManagerData 로 조립한다. 받지 못한 것은 unavailable 에 적고 끝까지 간다."""
    # 여기서 불러온다: 맨 위에서 부르면 analysis.securities → collect.sec_client → 이 파일 → form13f → securities 순환
    from src.collect.form13f import collect_13f
    m = DEMO_MANAGERS[manager_id]
    notes: list[str] = []
    unavailable: list[str] = []

    def run(label, call, empty):   # 한 수집기의 예외가 나머지(예: 13F → ADV)를 건너뛰게 하지 않는다
        try:
            return call()
        except Exception as e:  # noqa: BLE001 — 외부 데이터라 예상하지 못한 예외도 '확인 불가'로 남기고 계속
            unavailable.append(f"{label} 수집: 확인 불가 (오류 {type(e).__name__}: {e})")
            return empty

    quarters, listed = [], {}
    if m["has_13f"]:
        quarters, ns, us, listed = run("13F", lambda: collect_13f(m["cik"]), ([], [], [], {}))
        notes += ns
        unavailable += us
    else:
        notes.append("13F: 쓰지 않음 (주식형이 아님, config has_13f=False)")
    adv1_new, adv1_old, ns, us = run("ADV Part 1", lambda: collect_adv1(m["crd"], m["last_check_date"]), (None, None, [], []))
    notes += ns
    unavailable += us
    adv2a_new, adv2a_old, ns, us = run("ADV 2A", lambda: collect_adv2a(m["crd"], m["last_check_date"]), (None, None, [], []))
    notes += ns
    unavailable += us
    adv2a_stale = any(IAPD_STALE in u for u in us)
    item2 = item2_declares_no_change((adv2a_new or {}).get("items", {}).get("2"))
    # 오래된 목록(저장본으로 대체)에서 얻은 날짜는 '받지 못함'과 같게 본다 → 새 공시 여부 확인 불가, 조기 종료하지 않음
    latest = {"ADV Part 1": (adv1_new or {}).get("filed_date"),
              "ADV 2A": None if adv2a_stale else (adv2a_new or {}).get("filed_date")}
    if m["has_13f"]:
        # 받은 분기가 아니라 공시 목록의 제출일: 최신 13F 원문을 못 받아도 새 공시가 있었다는 사실은 남는다
        latest["13F"] = max(listed.values(), default=None) if listed is not None else None
    has_new, us = _has_new_filing(m["last_check_date"], latest)
    if not m["has_13f"]:
        holding_changes, u1 = [], []
    elif listed is None:
        holding_changes, u1 = [], ["13F 비교표: 확인 불가 (공시 목록이 최신인지 확인하지 못해 최신 분기를 모름)"]
    else:
        holding_changes, u1 = compare_holdings(quarters, next(reversed(listed), None))
    if holding_changes:   # HoldingChange 에는 분기 칸이 없어(state.py) 무엇과 무엇을 비교했는지 기록으로 남긴다
        notes.append(f"13F 비교표: {quarters[-2]['period']} → {quarters[-1]['period']} (공시 전체 기준 비중)")
    elif m["has_13f"] and quarters:
        # 최신 분기 비교가 안 되면(최신 분기를 못 받음·목록이 오래됨·직전 분기 없음 등) 받은 분기를 분석에 넘기지 않는다.
        # 넘기면 Data 가 남은 과거 두 분기의 변화를 이번 점검의 13F 신호로 낸다 (Codex 12/01). ADV 는 그대로 진행
        u1 = u1 + [f"13F 신호: 확인 불가 (최신 분기 비교가 안 돼 받은 분기 {fmt_count(len(quarters), '개')}를 분석에 넘기지 않음)"]
        quarters = []
    person_changes, u2 = compare_people(adv1_new, adv1_old, m["last_check_date"])
    text_changes, ns, u3 = compare_text(adv2a_new, adv2a_old, m["last_check_date"], item2)
    notes += ns
    us += u1 + u2 + u3
    data: ManagerData = {
        "manager_id": manager_id, "manager_name": m["name"], "cik": m["cik"], "crd": m["crd"],
        "quarters": quarters, "holding_changes": holding_changes,
        "adv1_new": adv1_new, "adv1_old": adv1_old, "adv2a_new": adv2a_new, "adv2a_old": adv2a_old,
        "person_changes": person_changes, "text_changes": text_changes, "item2_declares_no_change": item2,
        "has_new_filing": has_new, "notes": notes, "unavailable": unavailable + us,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    validate(data, ManagerData)
    return data


def save_demo(data: ManagerData) -> str:
    """데모 저장본 쓰기. 형식은 CONTRACT A9 ({"fingerprint", "result"}, manager_data 는 입력이 없어 fingerprint=None).
    만들 때 쓴 직전 점검일(last_check_date)을 result 밖에 함께 적는다 — 새 공시 여부·임원·문구 비교가 모두 이 날짜 기준이라
    설정이 바뀐 뒤 옛 저장본을 쓰면 결과가 틀린다(Codex 12/01). result 밖이라 Data 분석 저장본 fingerprint 는 그대로다."""
    path = DEMO_DIR / data["manager_id"] / DEMO_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = {"fingerprint": None, "last_check_date": DEMO_MANAGERS[data["manager_id"]]["last_check_date"], "result": data}
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(path)


def load_demo(manager_id: str) -> ManagerData:
    path = DEMO_DIR / manager_id / DEMO_FILE
    if not path.exists():
        raise FileNotFoundError(f"데모 저장본 없음: {path} (python -m src.collect {manager_id} --live 로 만든다)")
    saved = json.loads(path.read_text(encoding="utf-8"))
    data = saved["result"]
    if data.get("manager_id") != manager_id:   # 다른 운용사 저장본을 잘못 넣었으면 그대로 쓰지 않는다
        raise ValueError(f"데모 저장본의 운용사가 다름: {path} 안은 {data.get('manager_id')!r}")
    want, got = DEMO_MANAGERS[manager_id]["last_check_date"], saved.get("last_check_date", "기록 없음")
    if got != want:   # 다른 기준일로 만든 저장본: 새 공시 여부·변경 비교가 지금 설정과 맞지 않는다 (Codex 12/01)
        raise ValueError(f"데모 저장본의 직전 점검일({got})이 설정({want})과 다름: {path} "
                         f"→ python -m src.collect {manager_id} --live 로 다시 만든다")
    validate(data, ManagerData)
    return data


def collect(plan: Plan, demo_mode: bool = True) -> ManagerData:
    return load_demo(plan["manager_id"]) if demo_mode else collect_live(plan["manager_id"])
