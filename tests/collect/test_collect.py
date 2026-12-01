"""collect() 조립과 그래프 호출부 테스트 (B3 "조립"). 수집기는 가짜로 바꿔 끼워 네트워크 없이 본다."""
import json

import pytest

import src.collect as C
import src.graph as G
from src.state import ManagerData
from src.validate import validate


def _adv1(filed, tag):
    return {"filed_date": filed, "url": f"https://x/{tag}.zip#FilingID=1", "crd": "?", "aum_usd": 1e9,
            "employees": 10, "private_funds": 0,
            "people": [{"name": tag, "entity_type": "I", "title": "CEO", "since": "2020-01",
                        "ownership_code": "NA", "is_control_person": True}]}


def _adv2a(filed, item2="There have been no material changes."):
    return {"filed_date": filed, "url": "https://x/b.pdf", "items": {"2": item2, "8": "Strategy."},
            "pages": {"2": 2, "8": 5}}


def _quarter(filed):
    return {"period": "2026Q2", "report_date": "2026-06-30", "filed_date": filed, "accession": "a", "url": "https://x/",
            "holdings": []}


@pytest.fixture
def fake(monkeypatch):
    calls = {"13f": [], "adv1": [], "adv2a": []}
    state = {"adv1": ("2026-07-13", "2026-03-31"), "adv2a": ("2026-07-13", "2026-03-31"), "13f": "2026-08-14"}

    def c13f(cik):
        calls["13f"].append(cik)
        return [_quarter(state["13f"])], ["13F 기록"], [], {"2026Q2": state["13f"]}

    def c1(crd, last):
        calls["adv1"].append((crd, last))
        new, old = state["adv1"]
        return (_adv1(new, f"new-{crd}") if new else None), (_adv1(old, f"old-{crd}") if old else None), \
            ["P1 기록"], ([] if new else ["ADV Part 1 최신본: 확인 불가"])

    def c2(crd, last):
        calls["adv2a"].append((crd, last))
        new, old = state["adv2a"]
        return (_adv2a(new) if new else None), (_adv2a(old) if old else None), [], []
    monkeypatch.setattr("src.collect.form13f.collect_13f", c13f)
    monkeypatch.setattr(C, "collect_adv1", c1)
    monkeypatch.setattr(C, "collect_adv2a", c2)
    return calls, state


def test_live_collect_fills_the_selected_manager(fake):
    calls, _ = fake
    data = C.collect_live("demo2")
    validate(data, ManagerData)
    assert (data["manager_id"], data["manager_name"], data["cik"], data["crd"]) == \
        ("demo2", "Brown Capital Management, LLC", "0000885062", "105633")
    assert calls == {"13f": ["0000885062"], "adv1": [("105633", "2026-06-30")], "adv2a": [("105633", "2026-06-30")]}
    assert data["adv1_new"]["people"][0]["name"] == "new-105633" and data["adv1_old"]["people"][0]["name"] == "old-105633"
    assert data["item2_declares_no_change"] is True and data["has_new_filing"] is True
    assert "P1 기록" in data["notes"] and not any("문구 비교" in u for u in data["unavailable"])


def test_warburg_skips_13f_and_has_no_new_filing(fake):
    calls, state = fake
    state.update(adv1=("2026-03-31", "2026-03-31"), adv2a=("2026-03-31", "2026-03-31"))
    data = C.collect_live("demo3")
    assert calls["13f"] == [] and data["quarters"] == [] and data["holding_changes"] == []
    assert data["has_new_filing"] is False
    assert any("13F" in n and "has_13f=False" in n for n in data["notes"])


def test_missing_source_does_not_early_exit(fake):
    _, state = fake
    state.update(adv1=(None, "2026-03-31"), adv2a=("2026-03-31", "2026-03-31"))
    data = C.collect_live("demo3")
    assert data["has_new_filing"] is True                         # Part 1 최신본을 몰라 새 공시가 있을 수 있다
    assert any("새 공시 여부" in u and "ADV Part 1" in u for u in data["unavailable"])


def test_has_new_filing_rules():
    assert C._has_new_filing(None, {"ADV": "2020-01-01"}) == (True, [])
    assert C._has_new_filing("2026-06-30", {"13F": "2026-08-14", "ADV": None})[0] is True   # 하나라도 뒤면 새 공시
    assert C._has_new_filing("2026-06-30", {"13F": "2026-05-15", "ADV": "2026-06-30"}) == (False, [])


# ---------- 데모 저장본 ----------
def test_demo_save_and_load(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(C, "DEMO_DIR", tmp_path)
    data = C.collect_live("demo2")
    path = C.save_demo(data)
    assert json.loads(open(path, encoding="utf-8").read())["fingerprint"] is None     # A9 형식
    plan = {"manager_id": "demo2", "manager_name": "Brown", "has_13f": True, "checks": [], "period": "2026H2"}
    assert C.collect(plan, demo_mode=True) == data


def test_demo_missing_file_says_which(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "DEMO_DIR", tmp_path)
    with pytest.raises(FileNotFoundError, match="demo3"):
        C.load_demo("demo3")


def test_demo_file_for_another_manager_is_rejected(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(C, "DEMO_DIR", tmp_path)
    data = C.collect_live("demo1")
    (tmp_path / "demo2").mkdir()
    (tmp_path / "demo2" / "manager_data.json").write_text(json.dumps({"fingerprint": None, "result": data}),
                                                         encoding="utf-8")
    with pytest.raises(ValueError, match="demo1"):
        C.load_demo("demo2")


def test_demo_file_records_and_checks_its_baseline(fake, tmp_path, monkeypatch):
    # Codex 12/01: 설정의 직전 점검일만 2025-12-31 로 바꾸면 06-30 기준 저장본으로 '2025-12-31 이후 새 공시 없음'과
    # 2026-03-31 공시가 함께 나왔다 → 저장본에 만든 기준일을 적고, 읽을 때 설정과 다르면 쓰지 않는다
    monkeypatch.setattr(C, "DEMO_DIR", tmp_path)
    saved = json.loads(open(C.save_demo(C.collect_live("demo3")), encoding="utf-8").read())
    assert saved["last_check_date"] == "2026-06-30" and saved["fingerprint"] is None
    assert C.load_demo("demo3")["manager_id"] == "demo3"
    monkeypatch.setitem(C.DEMO_MANAGERS["demo3"], "last_check_date", "2025-12-31")
    with pytest.raises(ValueError, match="2026-06-30.*2025-12-31"):
        C.load_demo("demo3")
    (tmp_path / "demo2").mkdir()
    (tmp_path / "demo2" / "manager_data.json").write_text(
        json.dumps({"fingerprint": None, "result": C.collect_live("demo2")}), encoding="utf-8")
    with pytest.raises(ValueError, match="기록 없음"):                      # 기준일을 모르는 저장본도 쓰지 않는다
        C.load_demo("demo2")


def test_committed_demo_files_match_configured_baseline():
    for mid in C.DEMO_MANAGERS:
        assert C.load_demo(mid)["manager_id"] == mid


def test_comparison_gaps_from_collect_records():
    # 12/01 재검수: 최신본이 있어도 목록이 오래됐거나 임원 일부를 비교하지 못하면 '핵심 비교가 빠짐'
    from src.collect.compare import ITEM2_UNKNOWN, ONE_SIDE_EMPTY, PEOPLE_DUPLICATE, PEOPLE_UNTYPED
    from src.collect.form_adv import ADV2A_STALE
    gaps = lambda *u: C.comparison_gaps({"unavailable": list(u)})
    assert gaps() == [] and gaps("ADV 2A 문구 비교: 생략 …", "13F 2026Q3: 확인 불가 (…)") == []
    assert gaps(f"{ADV2A_STALE} → 더 늦게 낸 브로셔가 있을 수 있음)") == ["ADV 2A 최신본(목록이 최신인지 모름)"]
    people = ["임원·소유주 비교 일부(직함·지분 코드·개인/법인 구분이 비었거나 같은 사람이 여러 번 나와 비교하지 못한 사람)"]
    assert gaps(f"임원 KIM, A 직함: {ONE_SIDE_EMPTY}: 직전 '빈 값', 최신 'CEO')") == people
    assert gaps(f"{PEOPLE_UNTYPED}: KIM, A") == people and gaps(f"{PEOPLE_DUPLICATE}: KIM, A") == people
    assert gaps(ITEM2_UNKNOWN) == ["ADV 2A Item 2 판정(이번 점검 대상 브로셔)"]
    for mid in C.DEMO_MANAGERS:                                         # 데모 저장본에는 빠진 비교가 없다
        assert C.comparison_gaps(C.load_demo(mid)) == []


def test_records_use_the_shared_markers(fake, monkeypatch):
    # 기록 문구와 판정이 어긋나지 않게: 실제 비교 함수가 남기는 기록을 comparison_gaps 가 알아본다
    from src.collect.compare import compare_people
    new, old = _adv1("2026-07-13", "KIM, A"), _adv1("2026-03-31", "KIM, A")
    old["people"][0]["title"] = ""
    _, unavailable = compare_people(new, old, "2026-06-30")
    assert C.comparison_gaps({"unavailable": unavailable})


# ---------- 그래프 호출부: 실제 수집 결과가 상태에 들어가는가 ----------
def test_graph_live_mode_calls_collect_adv1_for_selected_manager(fake):
    calls, _ = fake
    evs = list(G.stream_run("Brown Capital 점검해줘", demo_mode=False))
    collect_state = next(e["state"] for e in evs if e["step"] == "collect")
    assert calls["adv1"] == [("105633", "2026-06-30")]
    d = collect_state["data"]
    assert d["manager_id"] == "demo2" and d["adv1_new"]["people"][0]["name"] == "new-105633"
    assert d["adv1_old"]["filed_date"] == "2026-03-31"


def test_graph_warburg_early_exit_without_13f(fake):
    calls, state = fake
    state.update(adv1=("2026-03-31", "2026-03-31"), adv2a=("2026-03-31", "2026-03-31"))
    evs = list(G.stream_run("Warburg Pincus 점검", demo_mode=False))
    assert [e["step"] for e in evs] == ["plan", "collect", "done"]
    last = evs[-1]["state"]
    assert last["status"] == "early_exit" and last["data"]["manager_id"] == "demo3" and calls["13f"] == []


def test_live_collect_fills_comparisons(fake):
    data = C.collect_live("demo2")
    assert [(c["kind"], c["name"]) for c in data["person_changes"]] == [("added", "new-105633"), ("removed", "old-105633")]
    assert data["holding_changes"] == [] and "13F 비교표: 확인 불가 (분기가 2개 미만)" in data["unavailable"]
    assert data["text_changes"] == []                                    # 같은 Item 8, Item 2 '변경 없음'


def test_live_collect_fills_text_changes_only_for_brochures_after_last_check(fake, monkeypatch):
    _, state = fake
    listed = "The following material changes have been made: • Item 4.B was updated."
    monkeypatch.setattr(C, "collect_adv2a", lambda crd, last: (_adv2a("2026-07-13", listed), _adv2a("2026-03-31"), [], []))
    brown = C.collect_live("demo2")                                      # 07-13 브로셔 > 직전 점검일 06-30
    assert brown["item2_declares_no_change"] is False
    assert [(t["item"], t["after"], t["material"]) for t in brown["text_changes"]] == [("2", listed, True)]
    monkeypatch.setattr(C, "collect_adv2a", lambda crd, last: (_adv2a("2026-03-31", listed), _adv2a("2026-03-31"), [], []))
    warburg = C.collect_live("demo3")                                    # 03-31 브로셔 ≤ 06-30: 이번 점검 대상 아님
    assert warburg["text_changes"] == [] and any("이번 점검 대상 아님" in n for n in warburg["notes"])


def test_holdings_table_unavailable_only_for_13f_managers(fake, monkeypatch):
    calls, state = fake
    state.update(adv1=("2026-03-31", "2026-03-31"), adv2a=("2026-03-31", "2026-03-31"))
    warburg = C.collect_live("demo3")                                    # 13F 를 안 쓰는 운용사: 기록 없음
    assert warburg["holding_changes"] == [] and not any("13F 비교표" in u for u in warburg["unavailable"])
    monkeypatch.setattr("src.collect.form13f.collect_13f", lambda cik: ([], [], ["13F 공시 목록: 확인 불가"], {}))
    brown = C.collect_live("demo2")                                      # 주식형인데 13F 를 못 받음: 확인 불가
    assert brown["holding_changes"] == [] and "13F 비교표: 확인 불가 (분기가 2개 미만)" in brown["unavailable"]


# ---------- Codex 검수 (2026-11-23): 최신 13F 를 못 받은 경우 ----------
def test_listed_new_13f_counts_even_if_download_failed(fake, monkeypatch):
    # 목록에는 직전 점검일 뒤의 13F(2026Q3, 11-13 제출)가 있는데 원문을 못 받음 → 조기 종료하면 안 된다
    _, state = fake
    state.update(adv1=("2026-03-31", "2026-03-31"), adv2a=("2026-03-31", "2026-03-31"))
    q1, q2 = {**_quarter("2026-05-15"), "period": "2026Q1"}, {**_quarter("2026-06-20"), "period": "2026Q2"}
    monkeypatch.setattr("src.collect.form13f.collect_13f", lambda cik: (
        [q1, q2], [], ["13F 2026Q3: 확인 불가 (공시를 받지 못함: 원본 a)"],
        {"2026Q1": "2026-05-15", "2026Q2": "2026-06-20", "2026Q3": "2026-11-13"}))
    data = C.collect_live("demo2")
    assert data["has_new_filing"] is True
    assert data["holding_changes"] == []                               # 2026Q1→Q2 를 최신 비교로 내놓지 않는다
    assert any("13F 비교표" in u and "2026Q3" in u for u in data["unavailable"])


def test_holdings_compared_quarters_are_recorded(fake, monkeypatch):
    h = {"cusip": "A", "issuer": "A", "title_of_class": "COM", "value_usd": 1.0, "shares": 1.0, "ticker": None,
         "issuer_cik": None, "sic": None, "shares_outstanding": None, "shares_outstanding_partial": False, "is_etf": False}
    q2, q3 = ({**_quarter(f), "period": p, "holdings": [h]} for p, f in (("2026Q2", "2026-08-14"), ("2026Q3", "2026-11-13")))
    monkeypatch.setattr("src.collect.form13f.collect_13f",
                        lambda cik: ([q2, q3], [], [], {"2026Q2": "2026-08-14", "2026Q3": "2026-11-13"}))
    data = C.collect_live("demo2")
    assert len(data["holding_changes"]) == 1 and "13F 비교표: 2026Q2 → 2026Q3 (공시 전체 기준 비중)" in data["notes"]


def test_stale_13f_quarters_are_not_passed_to_analysis(fake, monkeypatch):
    # Codex 12/01: 최신 2026Q3 를 못 받으면 비교표는 막혔는데, 받은 분기가 그대로 넘어가 Data 가 남은 Q1→Q2 변화를
    # 이번 점검의 13F 신호로 냈다 → 최신 비교가 안 되면 받은 분기를 분석에 넘기지 않는다 (ADV 는 그대로 진행)
    from src.analysis.signals import detect
    h = {"cusip": "A", "issuer": "A", "title_of_class": "COM", "value_usd": 1.0, "shares": 1.0, "ticker": None,
         "issuer_cik": None, "sic": None, "shares_outstanding": None, "shares_outstanding_partial": False, "is_etf": False}
    q1, q2 = ({**_quarter(f), "period": p, "holdings": [h]} for p, f in (("2026Q1", "2026-05-15"), ("2026Q2", "2026-08-14")))
    monkeypatch.setattr("src.collect.form13f.collect_13f", lambda cik: (
        [q1, q2], [], ["13F 2026Q3: 확인 불가 (공시를 받지 못함: 원본 a)"],
        {"2026Q1": "2026-05-15", "2026Q2": "2026-08-14", "2026Q3": "2026-11-13"}))
    data = C.collect_live("demo2")
    assert data["holding_changes"] == [] and data["quarters"] == []
    assert any(u.startswith("13F 신호: 확인 불가") and "2개" in u for u in data["unavailable"])
    assert data["adv1_new"] is not None and data["has_new_filing"] is True
    assert not [x for x in detect(data).signals if x["source_form"] == "13F"]
    # 최신 비교가 되면 받은 분기를 그대로 넘긴다
    q3 = {**_quarter("2026-11-13"), "period": "2026Q3", "holdings": [h]}
    monkeypatch.setattr("src.collect.form13f.collect_13f", lambda cik: (
        [q1, q2, q3], [], [], {"2026Q1": "2026-05-15", "2026Q2": "2026-08-14", "2026Q3": "2026-11-13"}))
    ok = C.collect_live("demo2")
    assert len(ok["quarters"]) == 3 and ok["holding_changes"] and not any(u.startswith("13F 신호") for u in ok["unavailable"])


# ---------- Codex 3차 검수 (2026-11-25) ----------
def test_13f_crash_does_not_skip_adv(fake, monkeypatch):
    calls, _ = fake
    def boom(cik):
        raise KeyError("filings")
    monkeypatch.setattr("src.collect.form13f.collect_13f", boom)
    data = C.collect_live("demo2")
    assert calls["adv1"] and calls["adv2a"] and data["adv1_new"] is not None
    assert any("13F" in u and "KeyError" in u for u in data["unavailable"]) and data["has_new_filing"] is True


def test_stale_13f_list_means_new_filing_unknown(fake, monkeypatch):
    _, state = fake
    state.update(adv1=("2026-03-31", "2026-03-31"), adv2a=("2026-03-31", "2026-03-31"))
    monkeypatch.setattr("src.collect.form13f.collect_13f", lambda cik: (
        [{**_quarter("2026-05-15"), "period": "2026Q1"}, {**_quarter("2026-06-20"), "period": "2026Q2"}], [],
        ["13F 공시 목록: 새로 받지 못해 저장본 사용"], None))
    data = C.collect_live("demo2")
    assert data["has_new_filing"] is True and data["holding_changes"] == []        # 오래된 목록으로 조기 종료하지 않는다
    assert any("새 공시 여부" in u and "13F" in u for u in data["unavailable"])
    assert any("13F 비교표" in u and "최신" in u for u in data["unavailable"])


def test_stale_iapd_brochure_list_means_new_filing_unknown(fake, monkeypatch):
    from src.collect.form_adv import IAPD_STALE
    _, state = fake
    state.update(adv1=("2026-03-31", "2026-03-31"), adv2a=("2026-03-31", "2026-03-31"))
    real = C.collect_adv2a
    monkeypatch.setattr(C, "collect_adv2a", lambda crd, last: (lambda r: (r[0], r[1], r[2], r[3] + [f"ADV 2A 최신본: 확인 불가 ({IAPD_STALE})"]))(real(crd, last)))
    data = C.collect_live("demo3")
    assert data["has_new_filing"] is True and any("새 공시 여부" in u and "ADV 2A" in u for u in data["unavailable"])
