"""데모 저장본 만들기: python -m src.collect demo1 demo2 demo3 --live [--force] (Frontend B3 "조립")
핵심 공시를 못 받았거나, 기존 저장본보다 나빠진 결과(새 확인 불가, 분기·비교표가 줄어듦)로 정상 저장본을 덮어쓰지 않는다.
결과를 살펴보고 그래도 저장하려면 --force."""
import sys

from src.collect import collect_live, load_demo, save_demo
from src.config import DEMO_MANAGERS
from src.report.format import fmt_count


def problems(data: dict, old: dict | None = None) -> list[str]:
    """저장하면 안 되는 이유. 주식형인데 13F 0분기, ADV Part 1·2A 최신본 없음,
    그리고 기존 저장본(old)이 있으면 그보다 나빠진 것: 새로 생긴 확인 불가, 13F 분기 수·비교표·임원 변경이 줄어듦."""
    out = []
    if DEMO_MANAGERS[data["manager_id"]]["has_13f"] and not data["quarters"]:
        out.append("13F 분기 자료 없음 (받지 못했거나 최신 분기 비교가 안 돼 넘기지 않음)")
    if data["adv1_new"] is None:
        out.append("ADV Part 1 최신본 없음")
    if data["adv2a_new"] is None:
        out.append("ADV 2A 최신본 없음")
    if old:
        out += [f"기존 저장본에 없던 확인 불가: {u}" for u in data["unavailable"] if u not in old["unavailable"]]
        for key, label in (("quarters", "13F 분기"), ("holding_changes", "13F 비교표"), ("person_changes", "임원 변경"),
                           ("text_changes", "ADV 2A 문구 변경")):
            if len(data.get(key) or []) < len(old.get(key) or []):
                out.append(f"{label}: 줄어듦 ({fmt_count(len(old[key]), '개')} → {fmt_count(len(data.get(key) or []), '개')})")
        # 건수가 같아도 더 오래된 공시로 바뀌었으면(오래된 목록·묶음을 읽음) 저장하지 않는다
        last = lambda d, f: (d.get("quarters") or [{}])[-1].get(f)
        for label, before, after in (
                ("ADV Part 1 최신본 제출일", (old.get("adv1_new") or {}).get("filed_date"), (data.get("adv1_new") or {}).get("filed_date")),
                ("ADV 2A 최신본 제출일", (old.get("adv2a_new") or {}).get("filed_date"), (data.get("adv2a_new") or {}).get("filed_date")),
                ("13F 최신 분기", last(old, "period"), last(data, "period")),
                ("13F 최신 분기 제출일", last(old, "filed_date"), last(data, "filed_date"))):
            if before and after and after < before:
                out.append(f"{label}: 뒤로 감 ({before} → {after})")
    return out


def _saved(mid: str) -> dict | None:
    try:
        return load_demo(mid)
    except (OSError, ValueError, KeyError):   # 저장본이 없거나 읽을 수 없으면 지킬 것이 없다
        return None


def main(argv: list[str]) -> int:
    ids = [a for a in argv if not a.startswith("--")]
    unknown = [a for a in argv if a.startswith("--") and a not in ("--live", "--force")]
    if unknown:   # 모르는 옵션(--dry-run 등)을 무시하고 저장하면 안 된다
        print(f"모르는 옵션: {' '.join(unknown)}")
        return 2
    if "--live" not in argv or not ids or any(i not in DEMO_MANAGERS for i in ids):
        print(f"사용법: python -m src.collect <{'|'.join(DEMO_MANAGERS)}> ... --live [--force]")
        return 2
    code = 0
    for mid in ids:
        data = collect_live(mid)
        bad = problems(data, _saved(mid))
        if bad and "--force" not in argv:
            print(f"{mid}: 저장하지 않음 — {' / '.join(bad)} (기존 저장본 유지. 확인 후 그래도 저장하려면 --force)")
            code = 1
            continue
        print(f"{mid} {data['manager_name']}: 13F {fmt_count(len(data['quarters']), '개')} 분기, has_new_filing={data['has_new_filing']}, "
              f"확인 불가 {fmt_count(len(data['unavailable']), '건')} → {save_demo(data)}")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
