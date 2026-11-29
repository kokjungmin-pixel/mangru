"""신·구본 비교 테스트 (Frontend B4). 사실만 나란히 놓는다 — 해석·신호는 Data."""
from src.collect.compare import compare_holdings, compare_people, compare_text, paragraphs, person_key
from src.state import HoldingChange, PersonChange, TextChange
from src.validate import validate


def _h(cusip, value, shares, issuer=None, ticker=None):
    return {"cusip": cusip, "issuer": issuer or f"CO {cusip}", "title_of_class": "COM", "value_usd": value,
            "shares": shares, "ticker": ticker, "issuer_cik": None, "sic": None, "shares_outstanding": None,
            "shares_outstanding_partial": False, "is_etf": False}


def _q(period, *holdings):
    return {"period": period, "report_date": "2026-06-30", "filed_date": "2026-08-14", "accession": "a",
            "url": "https://x/", "holdings": list(holdings)}


# ---------- 13F 비교표 ----------
def test_holdings_new_exit_held_with_weights():
    old = _q("2026Q1", _h("A", 600, 6, ticker="AAA"), _h("B", 400, 4))
    new = _q("2026Q2", _h("A", 300, 3, ticker="AAA"), _h("C", 700, 7, ticker="CCC"))
    rows, unavailable = compare_holdings([old, new])
    for r in rows:
        validate(r, HoldingChange)
    by = {r["cusip"]: r for r in rows}
    assert {c: r["kind"] for c, r in by.items()} == {"A": "held", "B": "exit", "C": "new"}
    assert (by["A"]["weight_before"], by["A"]["weight_after"]) == (0.6, 0.3)
    assert (by["B"]["shares_after"], by["B"]["value_after"], by["B"]["weight_after"]) == (0.0, 0.0, 0.0)
    assert (by["C"]["value_before"], by["C"]["ticker"]) == (0.0, "CCC")
    assert [r["cusip"] for r in rows] == ["C", "B", "A"]          # 비중 변화가 큰 순 (0.7, 0.4, 0.3)
    assert unavailable == []


def test_holdings_need_two_consecutive_quarters():
    assert compare_holdings([_q("2026Q2", _h("A", 1, 1))]) == ([], ["13F 비교표: 확인 불가 (분기가 2개 미만)"])
    rows, unavailable = compare_holdings([_q("2025Q4", _h("A", 1, 1)), _q("2026Q2", _h("A", 1, 1))])
    assert rows == [] and "2026Q1" in unavailable[0]               # 빠진 분기를 건너뛰어 비교하지 않는다
    rows, unavailable = compare_holdings([_q("2025Q4", _h("A", 1, 1)), _q("2026Q1", _h("A", 1, 1))])
    assert rows and unavailable == []                              # 해가 바뀌는 연속 분기


def test_holdings_zero_total_is_unavailable():
    rows, unavailable = compare_holdings([_q("2026Q1", _h("A", 0, 0)), _q("2026Q2", _h("A", 5, 1))])
    assert rows == [] and "2026Q1" in unavailable[0]


def test_no_quarters_at_all_is_unavailable_not_no_change():
    # 주식형인데 13F 를 하나도 못 받았으면 빈 표를 '변화 없음'으로 넘기지 않는다 (13F 를 안 쓰는 운용사는 부르지 않음)
    assert compare_holdings([]) == ([], ["13F 비교표: 확인 불가 (분기가 2개 미만)"])


# ---------- 임원·소유주 ----------
def _p(name, title="CEO", since="2012-01", own="NA", kind="I", control=True):
    return {"name": name, "entity_type": kind, "title": title, "since": since, "ownership_code": own,
            "is_control_person": control}


def _adv1(filed, *people, url=None):
    return {"filed_date": filed, "url": url or f"https://x/{filed}.zip#FilingID=1", "crd": "1", "aum_usd": 1.0,
            "employees": 1, "private_funds": 0, "people": list(people)}


def test_person_key_normalizes_names():
    assert person_key(_p("LEE, KEITH, ALLISON")) == person_key(_p("Keith Allison Lee"))
    assert person_key(_p("AKRE, CHARLES, THOMAS, JR.")) == person_key(_p("Charles Thomas Akre"))
    assert person_key(_p("BROWN CAPITAL MANAGEMENT HOLDINGS, INC.", kind="DE")) == \
        person_key(_p("Brown Capital Management Holdings Inc", kind="DE"))
    assert person_key(_p("SMITH, JOHN")) != person_key(_p("SMITH, JOHN", kind="DE"))   # 개인과 법인은 따로


def test_brown_06_30_shape_cco_replaced_only():
    # 실제 Brown 03-31 → 07-13 (verified.md 11/22): 같은 사람은 그대로, CCO 만 교체
    old = _adv1("2026-03-31", _p("BROWN, EDDIE, CARL", "FOUNDER"), _p("BURKS, ROBERT, E", "CHIEF COMPLIANCE OFFICER", "2019-02"))
    new = _adv1("2026-07-13", _p("BROWN, EDDIE, CARL", "FOUNDER"), _p("GARRISON, LISA, ANNE", "CHIEF COMPLIANCE OFFICER", "2026-06"))
    rows, unavailable = compare_people(new, old, "2026-06-30")
    for r in rows:
        validate(r, PersonChange)
    assert [(r["kind"], r["name"]) for r in rows] == [("added", "GARRISON, LISA, ANNE"), ("removed", "BURKS, ROBERT, E")]
    added, removed = rows
    assert added["before"] is None and added["after"]["since"] == "2026-06"
    assert [e["source"] for e in removed["evidence"]] == ["Form ADV Part 1A Schedule A",
                                                         "Form ADV Part 1A Schedule A (직전본)"]
    assert (removed["evidence"][0]["url"], removed["evidence"][1]["as_of"]) == (new["url"], "2026-03-31")
    assert unavailable == []


def test_title_and_ownership_changes_are_separate_rows():
    # Warburg 12-31: PERLMAN 지분 코드 NA → A, GLENN 직함 변경
    old = _adv1("2025-10-27", _p("PERLMAN, JEFFREY, DAVID", "CEO", own="NA"), _p("GLENN, STEVEN", "COO AND CFO"))
    new = _adv1("2026-03-31", _p("PERLMAN, JEFFREY, DAVID", "CEO", own="A"), _p("GLENN, STEVEN", "GLOBAL COO AND GLOBAL CFO"))
    rows, _ = compare_people(new, old, "2025-12-31")
    assert sorted((r["kind"], r["name"]) for r in rows) == [("ownership_changed", "PERLMAN, JEFFREY, DAVID"),
                                                            ("title_changed", "GLENN, STEVEN")]


def test_cosmetic_title_differences_are_not_changes():
    old = _adv1("2026-03-31", _p("LEE, KEITH", "CEO & SENIOR PORTFOLIO MANAGER"))
    new = _adv1("2026-07-13", _p("Lee, Keith", "CEO and Senior Portfolio  Manager"))
    assert compare_people(new, old, "2026-06-30") == ([], [])


def test_same_filing_on_both_sides_has_no_changes():
    a = _adv1("2026-03-31", _p("A, B"), _p("C, D"))
    assert compare_people(a, {**a, "people": [dict(p) for p in a["people"]]}, "2026-06-30") == ([], [])


def test_without_previous_uses_since_after_last_check():
    new = _adv1("2026-07-13", _p("OLD, HAND", since="2019-02"), _p("NEW, HIRE", since="2026-07"),
                _p("JUNE, HIRE", since="2026-06"))
    rows, unavailable = compare_people(new, None, "2026-06-30")
    assert [(r["kind"], r["name"]) for r in rows] == [("added", "NEW, HIRE")]   # 06-30 기준이면 6월 취임은 이전
    assert any("임원 제외 여부: 이전본 없음" in u for u in unavailable)


def test_without_previous_or_last_check_uses_six_month_window():
    new = _adv1("2026-07-13", _p("A, OLD", since="2025-12"), _p("B, NEW", since="2026-01"), _p("C, NONE", since=None))
    rows, _ = compare_people(new, None, None)
    assert [r["name"] for r in rows] == ["B, NEW"]                 # 07-13 기준 최근 6개월 = 2026-01 부터


def test_unreadable_people_list_is_not_compared():
    # Part 1 이 명단을 못 읽으면 people=[] + 확인 불가 → 비교하면 전원 추가·삭제가 된다
    old, new = _adv1("2026-03-31", _p("A, B")), _adv1("2026-07-13")
    rows, unavailable = compare_people(new, old, "2026-06-30")
    assert rows == [] and any("확인 불가" in u for u in unavailable)
    rows, unavailable = compare_people(None, old, "2026-06-30")
    assert rows == [] and any("최신본" in u for u in unavailable)


def test_duplicate_person_is_left_out_and_recorded():
    old = _adv1("2026-03-31", _p("A, B", "CEO"), _p("A, B", "CFO"), _p("C, D"))
    new = _adv1("2026-07-13", _p("A, B", "CEO"), _p("E, F"))
    rows, unavailable = compare_people(new, old, "2026-06-30")
    assert sorted((r["kind"], r["name"]) for r in rows) == [("added", "E, F"), ("removed", "C, D")]
    assert any("A, B" in u and "여러 번" in u for u in unavailable)


# ---------- Codex 검수 (2026-11-23) ----------
def test_latest_listed_quarter_missing_is_unavailable():
    qs = [_q("2026Q1", _h("A", 1, 1)), _q("2026Q2", _h("A", 2, 1))]
    rows, unavailable = compare_holdings(qs, latest_listed="2026Q3")
    assert rows == [] and any("2026Q3" in u for u in unavailable)
    rows, unavailable = compare_holdings(qs, latest_listed="2026Q2")
    assert rows and unavailable == []


def test_non_finite_values_are_unavailable():
    for bad in (float("nan"), float("inf"), -1.0):
        rows, unavailable = compare_holdings([_q("2026Q1", _h("A", 5, 1), _h("B", bad, 1)), _q("2026Q2", _h("A", 5, 1))])
        assert rows == [] and any("2026Q1" in u and "숫자" in u for u in unavailable)
    rows, unavailable = compare_holdings([_q("2026Q1", _h("A", 5, float("nan"))), _q("2026Q2", _h("A", 5, 1))])
    assert rows == [] and unavailable


def test_different_surname_is_a_different_person():
    assert person_key(_p("LEE, JAMES, PARK")) != person_key(_p("PARK, JAMES, LEE"))
    assert person_key(_p("SMITH JR, JOHN")) == person_key(_p("John Smith Jr."))
    old = _adv1("2026-03-31", _p("LEE, JAMES, PARK", title="CIO"))
    new = _adv1("2026-07-13", _p("PARK, JAMES, LEE", title="CIO"))
    rows, _ = compare_people(new, old, "2026-06-30")
    assert sorted(r["kind"] for r in rows) == ["added", "removed"]       # 임원 교체가 0건이 되면 안 된다


def test_blank_title_or_ownership_is_unavailable_not_a_change():
    old = _adv1("2026-03-31", _p("LEE, KEITH", title="CEO", own="NA"))
    new = _adv1("2026-07-13", _p("LEE, KEITH", title="", own=None))
    rows, unavailable = compare_people(new, old, "2026-06-30")
    assert rows == []
    assert any("직함" in u and "LEE, KEITH" in u for u in unavailable)
    assert any("지분 코드" in u and "LEE, KEITH" in u for u in unavailable)


def test_blank_entity_type_is_unavailable_not_added_and_removed():
    old = _adv1("2026-03-31", _p("LEE, KEITH", title="CEO"), _p("BROWN, EDDIE"))
    new = _adv1("2026-07-13", _p("LEE, KEITH", title="CEO", kind=None), _p("BROWN, EDDIE"))
    rows, unavailable = compare_people(new, old, "2026-06-30")
    assert rows == [] and any("개인·법인" in u and "LEE, KEITH" in u for u in unavailable)


# ---------- ADV 2A 문구 비교 → TextChange (PM 11/25 승인 규칙) ----------
def test_paragraphs_without_blank_lines_split_at_sentence_end_before_capital_or_bullet():
    # pdfplumber 글에는 빈 줄이 없다 (verified.md 11/21). 줄 끝 '.'·':' + 다음 줄 대문자·'•' 에서만 나눈다
    text = ("We buy and hold a small number of businesses. The\n"
            "methods include fundamental research.\n"
            "The Adviser employs the following strategies:\n"
            "• Concentrated equity\n"
            "Risks include market risk,\n"
            "Liquidity risk and others.\n"
            "smaller companies may lack resources.")
    assert paragraphs(text) == [
        "We buy and hold a small number of businesses. The\nmethods include fundamental research.",
        "The Adviser employs the following strategies:",
        "• Concentrated equity\nRisks include market risk,\nLiquidity risk and others.\nsmaller companies may lack resources."]


def test_paragraphs_use_blank_lines_when_present():
    assert paragraphs("First para.\nStill first.\n\n  \nSecond para.\nThird?") == \
        ["First para.\nStill first.", "Second para.\nThird?"]


def _p2a(filed, item8, item2="We made routine updates and clarifying changes.", url=None):
    return {"filed_date": filed, "url": url or f"https://x/{filed}.pdf", "items": {"2": item2, "8": item8},
            "pages": {"2": 2, "8": 6}}


LONG = ("The Adviser invests in a concentrated portfolio of high quality businesses with strong returns on capital, "
        "talented management teams and attractive reinvestment opportunities, and holds them for many years.")
RISK = ("Concentration risk. Because client portfolios hold a small number of securities, the decline of a single "
        "holding can have a large effect on the value of the account and on its performance over time, especially "
        "in volatile markets.")


def test_date_only_change_is_not_material():
    old = _p2a("2025-03-28", LONG + "\nAssets were valued as of December 31, 2024.\n" + RISK)
    new = _p2a("2026-03-31", LONG + "\nAssets were valued as of March 31, 2026.\n" + RISK)
    rows, notes, unavailable = compare_text(new, old, "2025-12-31", True)
    assert rows == [] and notes == [] and unavailable == []


def test_rewritten_paragraph_is_material_with_before_and_after():
    swapped = ("The Adviser invests in a diversified portfolio of fast growing small businesses with strong revenue "
               "growth, talented founders and attractive reinvestment opportunities, and trades them actively using "
               "leverage.")                                            # LONG 과 유사도 0.60: 같은 문단을 고쳐 씀
    old = _p2a("2025-03-28", LONG + "\n" + RISK)
    new = _p2a("2026-03-31", swapped + "\n" + RISK)
    rows, _, _ = compare_text(new, old, "2025-12-31", True)
    for r in rows:
        validate(r, TextChange)
    assert [(r["item"], r["before"], r["after"], r["material"]) for r in rows] == [("8", LONG, swapped, True)]
    ev_new, ev_old = rows[0]["evidence"]
    assert (ev_new["source"], ev_new["as_of"], ev_new["page"], ev_new["quote"]) == \
        ("Form ADV Part 2A Item 8", "2026-03-31", 6, swapped[:200])
    assert (ev_old["as_of"], ev_old["quote"]) == ("2025-03-28", LONG[:200])


def test_small_wording_edit_is_recorded_but_not_material():
    edited = LONG.replace("talented management teams", "talented and honest management teams")
    rows, _, _ = compare_text(_p2a("2026-03-31", edited + "\n" + RISK), _p2a("2025-03-28", LONG + "\n" + RISK),
                              "2025-12-31", True)
    assert [(r["before"], r["after"], r["material"]) for r in rows] == [(LONG, edited, False)]


def test_added_or_removed_paragraph_is_material_only_from_200_chars():
    short = "Cash is held at a custodian bank."
    added = ("ESG integration. The Adviser now considers environmental, social and governance factors in every "
             "investment decision and may exclude companies that fail its screens, which can reduce long-term returns.")
    assert len(short) < 200 <= len(added)
    rows, _, _ = compare_text(_p2a("2026-03-31", LONG + "\n" + added + "\n" + short),
                              _p2a("2025-03-28", LONG + "\n" + RISK), "2025-12-31", True)
    got = {(r["before"][:5], r["after"][:5]): r["material"] for r in rows}
    assert got == {("", "ESG i"): True, ("", "Cash "): False, ("Conce", ""): True}   # RISK 는 사라짐
    removed = next(r for r in rows if not r["after"])
    assert [e["source"] for e in removed["evidence"]] == ["Form ADV Part 2A Item 8 (직전본)"]


def test_rewrapped_paragraphs_are_not_material():
    # 리뷰 11/25: Warburg 2025→2026 실질 변경 119건 중 11건은 글이 상대편 원문에 그대로 있고 문단 경계만 달랐다.
    # 직전본은 두 문장이 한 줄(한 문단), 최신본은 줄을 나눠 두 문단 → 고친 문단·새 문단으로 잡혀도 실질 변경은 아니다
    old = _p2a("2025-03-28", LONG + " " + RISK)
    new = _p2a("2026-03-31", LONG + "\n" + RISK)
    rows, _, _ = compare_text(new, old, "2025-12-31", True)
    assert rows and not any(r["material"] for r in rows)
    rows, _, _ = compare_text(_p2a("2026-03-31", LONG + " " + RISK), _p2a("2025-03-28", LONG + "\n" + RISK),
                              "2025-12-31", True)                          # 반대로 두 문단 → 한 문단
    assert rows and not any(r["material"] for r in rows)
    added = ("ESG integration. The Adviser now considers environmental, social and governance factors in every "
             "investment decision and may exclude companies that fail its screens, which can reduce long-term returns.")
    rows, _, _ = compare_text(_p2a("2026-03-31", LONG + "\n" + RISK + "\n" + added), old, "2025-12-31", True)
    assert [r["after"][:5] for r in rows if r["material"]] == ["ESG i"]    # 진짜 새 문단은 그대로 실질 변경


def test_item2_declared_change_is_recorded_only_for_brochures_after_last_check():
    brown_item2 = "The following material changes have been made: • Item 4.B was updated for Types of Advisory Services"
    old = _p2a("2026-03-31", LONG)
    new = _p2a("2026-07-13", LONG, item2=brown_item2)
    rows, notes, _ = compare_text(new, old, "2026-06-30", False)
    assert [(r["item"], r["before"], r["after"], r["material"]) for r in rows] == [("2", "", brown_item2, True)]
    assert (rows[0]["evidence"][0]["page"], rows[0]["evidence"][0]["quote"]) == (2, brown_item2[:200])
    assert compare_text(new, old, "2026-06-30", True)[0] == []     # '중요 변경 없음'이면 Item 2 기록 없음
    # Akre 06-30: 브로셔를 03-31 에 냈다 → 이번 점검 대상 아님. Item 2 도, Item 8 비교도 하지 않는다
    akre = _p2a("2026-03-31", LONG, item2=brown_item2)
    rows, notes, unavailable = compare_text(akre, akre, "2026-06-30", False)
    assert rows == [] and unavailable == [] and any("이번 점검 대상 아님" in n for n in notes)


def test_no_previous_brochure_handles_item2_only():
    rows, _, unavailable = compare_text(_p2a("2026-07-13", LONG, item2="Item 4.E was amended."), None, None, False)
    assert [r["item"] for r in rows] == ["2"] and "ADV 2A 문구 비교: 이전본 없음 → Item 2 만 처리" in unavailable


def test_missing_item8_or_item2_judgement_is_unavailable():
    old = _p2a("2025-03-28", LONG)
    del old["items"]["8"]
    rows, _, unavailable = compare_text(_p2a("2026-03-31", LONG), old, "2025-12-31", None)
    assert rows == []
    assert any("Item 8" in u and "직전본" in u for u in unavailable)
    assert any("Item 2" in u and "확인 불가" in u for u in unavailable)
    assert compare_text(None, old, "2025-12-31", None) == ([], [], ["ADV 2A 문구 비교: 확인 불가 (최신본 없음)"])


def test_symbol_font_bullet_is_the_same_as_dot_bullet():
    # Akre 2025본 글머리표는 Symbol 글꼴 U+F0B7, 2026본은 '•'. 글자만 달라 문단이 다르게 나뉘면 가짜 실질 변경 20건 (verified.md 11/25)
    body = "The Adviser employs the following investment strategies:\n{b} Equity. " + LONG + "\n{b} Concentration. " + RISK
    old, new = _p2a("2025-03-28", body.format(b=chr(0xF0B7))), _p2a("2026-03-31", body.format(b="•"))
    assert len(paragraphs(old["items"]["8"])) == len(paragraphs(new["items"]["8"])) == 3
    assert compare_text(new, old, "2025-12-31", True)[0] == []
