"""13F 분기 수집 조립 테스트 (B3-1·2·6). 네트워크 없이 주소별 가짜 응답으로."""
from src.collect import form13f
from src.state import QuarterHoldings
from src.validate import validate
from tests.collect.test_form13f import NS, _cover, _row

CIK = "0001112520"
SUB = f"https://data.sec.gov/submissions/CIK{CIK}.json"


def _folder(acc):
    return f"https://www.sec.gov/Archives/edgar/data/1112520/{acc.replace('-', '')}"


def _table(*rows):
    return (f'<?xml version="1.0"?><informationTable xmlns="{NS}">' + "".join(rows)
            + "</informationTable>").encode("utf-8")


def _cover_n(amend, n):
    return _cover(amend).replace(b"</coverPage>", f"</coverPage><summaryPage><tableEntryTotal>{n}"
                                 "</tableEntryTotal></summaryPage>".encode())


def _filing(web, acc, cover, table, xml_name="infotable.xml"):
    web[_folder(acc) + "/index.json"] = {"directory": {"item": [{"name": "primary_doc.xml"}, {"name": xml_name}]}}
    web[_folder(acc) + "/primary_doc.xml"] = cover
    web[_folder(acc) + "/" + xml_name] = table


def _web():
    web = {SUB: {"filings": {"recent": {
        "form":            ["13F-HR",     "13F-HR/A",   "13F-HR",     "13F-NT",     "13F-HR",     "10-K"],
        "reportDate":      ["2024-06-30", "2024-03-31", "2024-03-31", "2023-12-31", "2023-12-31", ""],
        "filingDate":      ["2024-08-14", "2024-05-23", "2024-05-13", "2024-02-14", "2024-02-14", "2024-03-01"],
        "accessionNumber": ["0001112520-24-000003",     "0001112520-24-000002",     "0001112520-24-000001",     "0001112520-24-000000",     "0001112520-23-000009",     "x"],
    }}}}
    a, b = _row("AAA INC", "000000AA1", 1000, 10), _row("BBB CORP", "000000BB2", 3000, 30)
    _filing(web, "0001112520-24-000001", _cover_n(None, 1), _table(a))
    _filing(web, "0001112520-24-000002", _cover_n("NEW HOLDINGS", 2), _table(a, b), xml_name="inftable3.xml")  # 원본 재기재 + 1종목
    _filing(web, "0001112520-24-000003", _cover_n(None, 2), _table(a, b))
    return web


def _run(monkeypatch, web, n=2):
    calls = []
    monkeypatch.setattr(form13f, "sec_get", lambda url, kind="json": web.get(url))
    monkeypatch.setattr(form13f, "sec_get_list", lambda url, check: ((lambda v: (v, True) if v is not None and check(v) else (None, False))(web.get(url))))
    monkeypatch.setattr(form13f, "enrich_cusips", lambda cusips, as_of: (calls.append((tuple(cusips), as_of)) or {
        "000000AA1": {"ticker": "AAA", "issuer_cik": "0000000001", "sic": "3571", "shares_outstanding": 1e6,
                      "shares_outstanding_partial": False, "is_etf": False}}))
    return form13f.collect_13f(CIK, n), calls


def test_picks_latest_quarters_and_builds_quarter_holdings(monkeypatch):
    (quarters, notes, unavailable, listed), calls = _run(monkeypatch, _web())
    assert [q["period"] for q in quarters] == ["2024Q1", "2024Q2"]          # 오래된 → 최신, 13F-NT·10-K 제외
    q1 = quarters[0]
    assert (q1["report_date"], q1["filed_date"], q1["accession"]) == ("2024-03-31", "2024-05-13", "0001112520-24-000001")
    assert q1["url"] == _folder("0001112520-24-000001") + "/"
    assert [h["cusip"] for h in q1["holdings"]] == ["000000AA1", "000000BB2"]
    assert q1["holdings"][0]["value_usd"] == 1000.0                         # 2023-01-03 이후 제출 → 달러 그대로
    assert q1["holdings"][0]["ticker"] == "AAA" and q1["holdings"][0]["sic"] == "3571"
    assert q1["holdings"][1]["ticker"] is None and q1["holdings"][1]["is_etf"] is False   # 못 찾은 종목
    for q in quarters:
        validate(q, QuarterHoldings)
    assert calls[0] == (("000000AA1", "000000BB2"), "2024-03-31")           # 분기 말일로 종목 식별
    assert any("겹친 1건 제외" in s for s in notes)
    assert unavailable == []
    assert listed == {"2024Q1": "2024-05-23", "2024Q2": "2024-08-14"}    # 목록상 분기별 마지막 제출일(정정본 포함)


def test_quarter_with_unreachable_filing_is_unavailable(monkeypatch):
    web = _web()
    del web[_folder("0001112520-24-000003") + "/index.json"]
    (quarters, notes, unavailable, listed), _ = _run(monkeypatch, web)
    assert [q["period"] for q in quarters] == ["2024Q1"]
    assert any("2024Q2" in s for s in unavailable)
    assert list(listed)[-1] == "2024Q2"                                  # 받지 못해도 목록에는 최신 분기가 있다


def test_no_submissions_is_unavailable_and_fewer_quarters_noted(monkeypatch):
    (quarters, _, unavailable, listed), _ = _run(monkeypatch, {})
    assert quarters == [] and len(unavailable) == 1
    (quarters, notes, _, _), _ = _run(monkeypatch, _web(), n=14)
    assert len(quarters) == 2 and any("3개" in s for s in notes)          # 목록엔 3개, 2023Q4 는 응답 없음


def test_missing_original_with_only_new_holdings_is_unavailable(monkeypatch):
    web = _web()
    del web[_folder("0001112520-24-000001") + "/index.json"]                 # 2024Q1 원본을 못 받음, 정정본만 받음
    (quarters, _, unavailable, listed), _ = _run(monkeypatch, web)
    assert [q["period"] for q in quarters] == ["2024Q2"]
    assert any("2024Q1" in s and "원본" in s for s in unavailable)


def test_unreachable_info_table_drops_filing(monkeypatch):
    web = _web()
    del web[_folder("0001112520-24-000003") + "/infotable.xml"]               # 표지는 받았는데 정보표를 못 받음
    (quarters, notes, unavailable, _), _ = _run(monkeypatch, web)
    assert [q["period"] for q in quarters] == ["2024Q1"]
    assert any("2024Q2" in s for s in unavailable)
    assert any("0001112520-24-000003" in s and "정보표" in s for s in notes)


def test_missing_amendment_makes_quarter_unavailable(monkeypatch):
    web = _web()
    del web[_folder("0001112520-24-000002") + "/index.json"]                 # 2024Q1 원본은 받았는데 정정본을 못 받음
    (quarters, _, unavailable, listed), _ = _run(monkeypatch, web)
    assert [q["period"] for q in quarters] == ["2024Q2"]       # 원본만으로 만들지 않는다
    assert any("2024Q1" in s and "0001112520-24-000002" in s for s in unavailable)


def test_bad_number_in_info_table_isolates_that_quarter(monkeypatch):
    # Codex 재검수: 비숫자 금액 한 건이 예외로 수집 전체(ADV 까지)를 멈췄다 → 그 분기만 확인 불가
    web = _web()
    _filing(web, "0001112520-24-000003", _cover_n(None, 1), _table(_row("AAA INC", "000000AA1", "NaN", 10)))
    (quarters, notes, unavailable, listed), _ = _run(monkeypatch, web)
    assert [q["period"] for q in quarters] == ["2024Q1"] and list(listed)[-1] == "2024Q2"
    assert any("2024Q2" in u for u in unavailable) and any("0001112520-24-000003" in n and "NaN" in n for n in notes)


# ---------- Codex 3차 검수 (2026-11-25) ----------
def test_cover_row_count_mismatch_makes_quarter_unavailable(monkeypatch):
    web = _web()
    _filing(web, "0001112520-24-000003", _cover_n(None, 3), _table(_row("AAA INC", "000000AA1", 1000, 10),
                                                       _row("BBB CORP", "000000BB2", 3000, 30)))   # 표지 3행, 읽은 2행
    (quarters, notes, unavailable, _), _ = _run(monkeypatch, web)
    assert [q["period"] for q in quarters] == ["2024Q1"] and any("2024Q2" in u for u in unavailable)
    assert any("0001112520-24-000003" in n and "표지 3행" in n and "2행" in n for n in notes)


def test_blank_amount_makes_quarter_unavailable(monkeypatch):
    web = _web()
    _filing(web, "0001112520-24-000003", _cover_n(None, 1), _table(_row("AAA INC", "000000AA1", "", 10)))
    (quarters, notes, unavailable, _), _ = _run(monkeypatch, web)
    assert [q["period"] for q in quarters] == ["2024Q1"] and any("0001112520-24-000003" in n and "비어" in n for n in notes)


def test_error_json_list_is_unavailable_not_exception(monkeypatch):
    web = _web()
    web[SUB] = {"error": "Too Many Requests"}
    (quarters, notes, unavailable, listed), _ = _run(monkeypatch, web)
    assert quarters == [] and listed == {} and any("13F 공시 목록" in u for u in unavailable)


def test_stale_list_means_latest_unknown(monkeypatch):
    web = _web()
    (quarters, _, unavailable, listed), _ = _run(monkeypatch, web)
    monkeypatch.setattr(form13f, "sec_get_list", lambda url, check: (web.get(url), False))   # 저장본으로 대체됨
    quarters, notes, unavailable, listed = form13f.collect_13f(CIK, 2)
    assert listed is None and [q["period"] for q in quarters] == ["2024Q1", "2024Q2"]
    assert any("13F 공시 목록" in u and "저장본" in u for u in unavailable)


def test_submissions_shape_check_rejects_wrong_types_and_empty_lists():
    # Codex 12/01: filings 가 배열이면 예외, 네 목록이 모두 비면 통과해 정상 저장본을 덮어썼다
    good = {"filings": {"recent": {"form": ["13F-HR"], "reportDate": ["2024-06-30"], "filingDate": ["2024-08-14"],
                                   "accessionNumber": ["0001112520-24-000003"]}}}
    assert form13f._is_submissions(good) is True
    recent = good["filings"]["recent"]
    bad = [None, [], "x", {"filings": []}, {"filings": [{"recent": {}}]}, {"filings": {"recent": []}},
           {"filings": {"recent": {**recent, "form": "13F-HR"}}},
           {"filings": {"recent": {**recent, "form": ["13F-HR", "13F-HR"]}}},
           {"filings": {"recent": {"form": [], "reportDate": [], "filingDate": [], "accessionNumber": []}}}]
    assert [form13f._is_submissions(b) for b in bad] == [False] * len(bad)


def test_submissions_13f_rows_need_dates_and_accession():
    # 12/01 재검수: 13F 행의 필수값이 null 이어도 통과해 정상 저장본을 덮어썼다
    recent = {"form": ["13F-HR", "10-K"], "reportDate": ["2024-06-30", ""], "filingDate": ["2024-08-14", "2024-03-01"],
              "accessionNumber": ["0001112520-24-000003", "x"]}
    assert form13f._is_submissions({"filings": {"recent": recent}}) is True        # 13F 가 아닌 행의 빈 날짜는 괜찮다
    for col, bad in (("reportDate", None), ("reportDate", ""), ("reportDate", "06/30/2024"), ("filingDate", None),
                     ("accessionNumber", None), ("accessionNumber", " "),
                     # 12/01 재검수: 없는 날짜·접수번호 형식이 아닌 값도 통과해 저장본을 덮어썼다
                     ("reportDate", "2026-02-30"), ("filingDate", "2024-13-01"), ("accessionNumber", "pending"),
                     ("accessionNumber", "0001112520-24-12")):
        broken = {**recent, col: [bad, recent[col][1]]}
        assert form13f._is_submissions({"filings": {"recent": broken}}) is False, (col, bad)


def test_submissions_in_wrong_shape_is_unavailable_not_an_error(monkeypatch):
    (quarters, notes, unavailable, listed), _ = _run(monkeypatch, {SUB: {"filings": [{"recent": {}}]}})
    assert quarters == [] and listed == {} and any("13F 공시 목록: 확인 불가" in u for u in unavailable)
