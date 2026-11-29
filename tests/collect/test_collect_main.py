"""데모 저장본 만들기 명령 (python -m src.collect … --live). 수집이 실패하면 정상 저장본을 덮어쓰지 않는다 (Codex 검수 2026-11-23)."""
import src.collect.__main__ as M


def _data(mid, quarters=1, adv1=True, adv2a=True):
    return {"manager_id": mid, "manager_name": mid, "quarters": [{}] * quarters, "has_new_filing": True,
            "unavailable": [], "adv1_new": {} if adv1 else None, "adv2a_new": {} if adv2a else None}


def _run(monkeypatch, data, argv, old=None):
    """old: 기존 저장본(없으면 None). 실제 data_cache/demo 파일에 기대지 않는다."""
    saved = []
    monkeypatch.setattr(M, "collect_live", lambda mid: data)
    monkeypatch.setattr(M, "_saved", lambda mid: old)
    monkeypatch.setattr(M, "save_demo", lambda d: saved.append(d["manager_id"]) or "path")
    return M.main(argv), saved


def test_failed_collection_does_not_overwrite(monkeypatch, capsys):
    code, saved = _run(monkeypatch, _data("demo2", quarters=0, adv1=False), ["demo2", "--live"])
    assert code == 1 and saved == []
    out = capsys.readouterr().out
    assert "저장하지 않음" in out and "13F" in out and "ADV Part 1" in out


def test_force_saves_anyway_and_good_data_saves(monkeypatch):
    assert _run(monkeypatch, _data("demo2", adv2a=False), ["demo2", "--live", "--force"]) == (0, ["demo2"])
    assert _run(monkeypatch, _data("demo1"), ["demo1", "--live"]) == (0, ["demo1"])


def test_warburg_without_13f_is_not_a_failure(monkeypatch):
    assert _run(monkeypatch, _data("demo3", quarters=0), ["demo3", "--live"]) == (0, ["demo3"])


def test_usage_errors(monkeypatch):
    assert _run(monkeypatch, _data("demo1"), ["demo1"])[0] == 2              # --live 없음
    assert _run(monkeypatch, _data("demo1"), ["demo9", "--live"])[0] == 2    # 없는 운용사


def _saved(quarters=14, changes=58, unavailable=("ADV 2A 문구 비교: 확인 불가",)):
    return {**_data("demo2", quarters=quarters), "holding_changes": [{}] * changes, "unavailable": list(unavailable)}


def test_partial_failure_keeps_existing_cache(monkeypatch, capsys):
    # Codex 재검수: 최신 13F 만 빠져도 14분기·비교표 58건이 2분기·0건으로 바뀌고 명령은 성공으로 끝났다
    worse = _saved(quarters=2, changes=0, unavailable=["ADV 2A 문구 비교: 확인 불가",
                                                       "13F 2026Q3: 확인 불가 (공시를 받지 못함: 원본 a)"])
    code, saved = _run(monkeypatch, worse, ["demo2", "--live"], old=_saved())
    out = capsys.readouterr().out
    assert code == 1 and saved == [] and "13F 2026Q3" in out and "14" in out and "58" in out


def test_same_or_better_result_replaces_cache(monkeypatch):
    assert _run(monkeypatch, _saved(), ["demo2", "--live"], old=_saved()) == (0, ["demo2"])
    assert _run(monkeypatch, _saved(quarters=2, changes=0), ["demo2", "--live"]) == (0, ["demo2"])   # 저장본 없음


def test_unreadable_existing_cache_counts_as_none(monkeypatch, tmp_path):
    import src.collect as C
    monkeypatch.setattr(C, "DEMO_DIR", tmp_path)                       # 저장본 없음 → 지킬 것 없음
    assert M._saved("demo2") is None



def test_older_filing_does_not_replace_newer_cache(monkeypatch, capsys):
    # Codex 3차: 건수가 같아도 ADV 가 2026-03-31 → 2025-10-27 로 뒤로 가면 저장하지 않는다
    old = {**_saved(), "adv1_new": {"filed_date": "2026-03-31"}, "adv2a_new": {"filed_date": "2026-03-31"},
           "quarters": [{"period": "2026Q3", "filed_date": "2026-11-13"}] * 14}
    new = {**old, "adv1_new": {"filed_date": "2025-10-27"},
           "quarters": [{"period": "2026Q2", "filed_date": "2026-08-14"}] * 14}
    code, saved = _run(monkeypatch, new, ["demo2", "--live"], old=old)
    out = capsys.readouterr().out
    assert code == 1 and saved == [] and "2026-03-31 → 2025-10-27" in out and "2026Q3 → 2026Q2" in out


def test_unknown_option_is_an_error(monkeypatch):
    assert _run(monkeypatch, _data("demo1"), ["demo1", "--live", "--dry-run"]) == (2, [])
