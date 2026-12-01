"""ADV Part 2A 브로셔 나누기 테스트 (B3, B7 여섯·일곱째 줄).
가짜 브로셔는 실제 데모 3곳 현재 브로셔의 모양을 본떴다 (docs/verified.md 2026-11-21)."""
from src.collect.form_adv import item2_declares_no_change, split_items

COVER = "Example Capital Management, LLC\nForm ADV Part 2A\nMarch 31, 2026"
TOC = ("Item 3. Table of Contents\n"
       "Item 2. Material Changes ........................................ 2\n"
       "Item 4. Advisory Business………………………………………………3\n"
       "Item 8. Methods of Analysis, Investment Strategies and Risk of Loss ........ 3\n"
       "Item 9. Disciplinary Information ............................. 3")
BODY_4 = "Item 4. Advisory Business\nWe manage concentrated long-only equity portfolios."
BODY_8 = ("Item 8. Methods of Analysis, Investment Strategies and Risk of Loss\n"
          "We buy and hold a small number of high-quality businesses for the long term.")
BODY_9 = "Item 9. Disciplinary Information\nThere are no legal or disciplinary events."


def test_skips_table_of_contents_and_finds_start_pages():
    pages = [COVER + "\n" + TOC,
             "Item 2. Material Changes\nThere have been no material changes since the last update.",
             BODY_4 + "\n" + BODY_8 + "\n" + BODY_9]
    items, starts = split_items(pages)
    assert items["2"].startswith("There have been no material changes")
    assert items["8"].startswith("We buy and hold") and "Disciplinary" not in items["8"]
    assert starts == {"2": 2, "3": 1, "4": 3, "8": 3, "9": 3}


def test_item_references_inside_item2_are_not_headings():
    # Brown: "Item 4.E was amended ..." / Warburg: 줄바꿈된 "Item 8. Methods ..., Item 10. Other ..."
    item2 = ("Item 2 – Material Changes\n"
             "The following changes have been made since our last annual amendment:\n"
             "Item 4.E was amended to update the Assets Under Management as of\n"
             "Item 13.A was amended to update Periodic Review of Accounts\n"
             "including with respect to Item 4. Advisory Business, Item 7, Types of Clients,\n"
             "Item 8. Methods of Analysis, Investment Strategies and Risk of Loss, Item 10. Other Financial Industry\n"
             "Activities and Affiliations.")
    items, starts = split_items([COVER, item2, BODY_4 + "\n" + BODY_8 + "\n" + BODY_9])
    assert "Item 13.A was amended" in items["2"] and items["2"].endswith("Activities and Affiliations.")
    assert "13" not in items
    assert starts["8"] == 3 and items["8"].startswith("We buy and hold")


def test_stops_before_part_2b_supplement():
    # Akre: 본문 뒤 "Brochure Supplement" 부터는 Part 2B. 그 안의 Item 2 가 더 길어도 잡지 않는다
    supplement = ("Brochure Supplement\nJohn Neff\nThis brochure supplement provides information about John Neff.\n"
                  "Item 2. Educational Background and Business Experience\n" + "He joined the firm in 2009. " * 30)
    pages = [COVER, "Item 2. Material Changes\nRoutine updates only.",
             BODY_4 + "\n" + BODY_8 + "\n" + BODY_9, supplement]
    items, starts = split_items(pages)
    assert items["2"] == "Routine updates only." and starts["2"] == 2
    assert "John Neff" not in items["9"]


def test_item2_declares_no_change():
    assert item2_declares_no_change("There have been no material changes since our last annual update.") is True
    assert item2_declares_no_change("The following changes have been made:\nItem 4.E was amended.") is False
    assert item2_declares_no_change("") is None and item2_declares_no_change(None) is None


# 데모 3곳 2026본 Item 2 원문 (verified.md 2026-11-21)
AKRE_ITEM2 = ("Since the Adviser’s last annual update of the brochure, which was filed on March 28, 2025, the Adviser has\n"
              "made routine updates and clarifying changes to the brochure.")
BROWN_ITEM2 = ("This Brochure dated updates and replaces the annual amendment filed on March 30, 2026.\n"
               "The following material changes have been made since our last annual amendment: • Item 4.B was updated "
               "for Types of Advisory Services\n•\nItem 4.E was amended to update the Assets Under Management as of\n"
               "6/30/2026 •\nItem 5.A was updated for Adviser Compensation •")
WARBURG_ITEM2 = ("The Firm filed its most recent Form ADV Part 2 on March 28, 2025. This annual amendment updates and\n"
                 "incorporates additional disclosures regarding the description of the business practices of Warburg Pincus\n"
                 "Additionally, the brochure reflects certain routine updates made throughout the brochure for clarity and\n"
                 "consistency, and supplements existing disclosures relating to Warburg Pincus’ practices and related\n"
                 "potential conflicts of interest, including with respect to Item 4. Advisory Business, Item 5. Fees and")


def test_item2_routine_only_is_no_material_change():
    # PM 11/25: routine·clarifying 수정'만' 밝혔으면 '중요 변경 없음'(True). 다른 내용 문장이 하나라도 있으면 False
    assert item2_declares_no_change(AKRE_ITEM2) is True
    assert item2_declares_no_change("Our last annual update was filed on March 28, 2025. Since then, we have made "
                                    "routine updates and clarifying changes to the brochure.") is True
    assert item2_declares_no_change("We made routine updates. We also expanded our investment universe to include "
                                    "emerging markets.") is False
    assert item2_declares_no_change("We made routine updates and added a new small-cap strategy.") is False
    # 'updated'·'including' 은 일상 수정을 설명할 때도 쓰는 말이라 내용 변경 낱말이 아니다 (리뷰 11/25)
    assert item2_declares_no_change("Since our last annual update filed on March 28, 2025, we have made routine "
                                    "updates, including clarifying changes.") is True
    assert item2_declares_no_change("Since the last annual amendment filed on March 28, 2025, we have updated the "
                                    "brochure for routine updates only.") is True
    assert item2_declares_no_change("We made routine updates. We now invest in private credit.") is False
    # 'updated' 는 브로셔 자체를 고쳤다는 뜻일 때만 일상 수정. 다른 것을 고쳤으면 내용 변경 (리뷰 11/25)
    assert item2_declares_no_change("Since our last annual update filed on March 28, 2025, we made routine updates "
                                    "and updated our fee schedule.") is False


def test_item2_listing_items_is_a_declared_change():
    assert item2_declares_no_change(BROWN_ITEM2) is False
    assert item2_declares_no_change(WARBURG_ITEM2) is False        # routine 문장이 있어도 Item 을 나열하면 False
    # Symbol 글꼴 글머리표(U+F0B7, Akre 2025본)로 나열해도 '•' 와 같다 (리뷰 11/25)
    listed = "Since our last update filed on March 28, 2025, we made routine updates and the following: {} Fee schedule."
    assert item2_declares_no_change(listed.format("•")) is False
    assert item2_declares_no_change(listed.format("\uf0b7")) is False
    # '중요 변경 없음'이라면서 Item 을 나열하면 규칙으로는 가를 수 없다 → None (확인 불가)
    assert item2_declares_no_change("There have been no material changes. Item 4.E was updated for AUM.") is None
    assert item2_declares_no_change("There have been no material changes. See Item 4 and Item 5 for details.") is None
    # Brown 2026-03 본: 글머리표 없이 '−' 로 Item 하나를 고쳤다고 적음 → 번호 + 변경 낱말
    assert item2_declares_no_change("The following material changes were made since our last annual amendment: −\n"
                                    "Item 4.E was amended to update the Assets Under Management") is False
    assert item2_declares_no_change("We made routine updates. Item 5 was updated to reflect our fee schedule.") is False


def test_item2_reference_alone_is_not_a_listing():
    # 리뷰 11/30: 'Item 숫자' 가 나오기만 해도 나열로 봐서 '변경 없음' 이 None, routine 수정이 False 가 됐다.
    # 자기 소개(this Item 2)와 참조 한 번(See Item 4 for …)은 바뀐 곳 나열이 아니다
    assert item2_declares_no_change("There have been no material changes to this Item 2 since our last annual update.") is True
    assert item2_declares_no_change("There have been no material changes since our last annual amendment. "
                                    "See Item 4 for a description of our services.") is True
    assert item2_declares_no_change("Since our last annual update filed on March 28, 2025, we have made routine updates "
                                    "and clarifying changes, as summarized in this Item 2.") is True
    # 이 절 소개 문장은 제출일 안내처럼 틀 문장이다 (Codex 12/01: 소개만 있어도 '변경 있음'이 됐다)
    assert item2_declares_no_change("This Item 2 discusses material changes since our last annual update. "
                                    "We have made routine updates and clarifying changes to the brochure.") is True


def test_item2_guide_only_or_unclear_is_unknown():
    # Codex 12/01: 안내 문구만 있으면 '변경 있음'(False)으로 판정됐다 → 판단 불가(None)
    assert item2_declares_no_change("This Item 2 discusses only specific material changes that have been made to the "
                                    "brochure since our last annual update.") is None
    assert item2_declares_no_change("In this Item, we are required to discuss any material changes made to the brochure. "
                                    "We will provide you with a new brochure, as required, based on changes or new "
                                    "information, at no charge.") is None
    assert item2_declares_no_change("Please read this brochure carefully.") is None          # 변경 낱말 없는 다른 문장


def test_item2_no_change_declaration_scope():
    # Codex 12/01: '수수료는 변경 없음' + '전략 폐지' 가 '변경 없음'(True)으로 판정됐다
    assert item2_declares_no_change("There have been no material changes to our fee schedule since our last annual "
                                    "update. We have discontinued our Small Cap Growth strategy.") is False
    assert item2_declares_no_change("There have been no material changes to our fee schedule.") is None   # 일부만
    assert item2_declares_no_change("Our fee schedule has not been materially changed.") is None
    # 브로셔 전체의 '변경 없음' + 다른 변경 문장 → 규칙으로 가를 수 없음
    assert item2_declares_no_change("There have been no material changes since our last annual update. "
                                    "We have discontinued our Small Cap Growth strategy.") is None
    # 브로셔 전체 범위는 그대로 True
    assert item2_declares_no_change("There have been no material changes to this brochure since our last annual "
                                    "update.") is True
    assert item2_declares_no_change("This brochure has not been materially amended since our last annual update. "
                                    "Our brochure may be requested by contacting us at (410) 555-0100.") is True
    # 변경 낱말을 넓혔다: 사람·전략 변화
    assert item2_declares_no_change("Since our last annual update, Jane Doe became our Chief Compliance Officer.") is False
    # 제출일 안내의 '이전 브로셔를 대신한다'는 내용 변경이 아니다
    assert item2_declares_no_change("This Brochure dated March 31, 2026 updates and replaces the annual amendment filed "
                                    "on March 28, 2025. We made routine updates and clarifying changes.") is True


def test_item2_change_clause_inside_the_same_sentence():
    # 12/01 재검수: 한 문장 안에서 '변경 없음' 뒤에 but·except 로 변경을 적으면 놓쳤다 (except·other than 은 True 까지 나왔다)
    assert item2_declares_no_change("There have been no material changes to our fee schedule, but we have discontinued "
                                    "our Small Cap Growth strategy.") is False
    assert item2_declares_no_change("There have been no material changes since our last annual update, except that we "
                                    "have discontinued our Small Cap Growth strategy.") is False
    assert item2_declares_no_change("Other than the discontinuation of our Small Cap Growth strategy, there have been no "
                                    "material changes since our last annual update.") is False
    # 브로셔 전체의 '변경 없음' + but 로 이어진 변경 → 규칙으로 가를 수 없음(다른 변경 문장과 같은 규칙)
    assert item2_declares_no_change("There have been no material changes to this brochure, but we have discontinued our "
                                    "Small Cap Growth strategy.") is None
    # 예외가 일상 수정뿐이거나 but 뒤가 틀 문장(브로셔 전달 안내)이면 그대로 '변경 없음'
    assert item2_declares_no_change("There have been no material changes since our last annual update, except for "
                                    "routine updates and clarifying changes.") is True
    assert item2_declares_no_change("There have been no material changes to this brochure, but we will provide you with "
                                    "a new brochure upon request.") is True


def test_item2_change_written_inside_a_delivery_sentence():
    # 12/01 재검수: 브로셔 전달 안내에 변경 사실을 함께 적으면 문장 전체를 안내로 분류해 전략 폐지를 놓쳤다
    delivery = "We will provide you with a new brochure reflecting the discontinuation of our Small Cap Growth strategy."
    assert item2_declares_no_change(delivery) is False
    assert item2_declares_no_change("There have been no material changes since our last annual update. " + delivery) is None
    # 상투적인 전달·요청 안내(Brown 원문)는 그대로 틀 문장
    assert item2_declares_no_change("We made routine updates and clarifying changes. We will provide you with a new "
                                    "Brochure, as required, based on changes or new information, at no charge. Our Brochure "
                                    "may be requested, at any time, by contacting Compliance at (410) 837-3234.") is True


def test_toc_lines_are_dropped_from_bodies():
    # Akre: "Item 3" 제목 없이 Item 2 바로 뒤에 목차가 와서 Item 2 본문에 목차 줄이 붙음
    pages = [COVER, "Item 2. Material Changes\nThere have been no material changes.\n2",
             "Table of Contents\n" + "\n".join(TOC.splitlines()[1:]), BODY_4 + "\n" + BODY_8 + "\n" + BODY_9]
    items, _ = split_items(pages)
    assert "...." not in items["2"] and "………" not in items["2"]
    assert len(items["2"]) < 80
    assert item2_declares_no_change(items["2"]) is True


def test_wrapped_reference_inside_body_does_not_cut_it():
    # Warburg 2025본 p78: "(see\nItem 11. Code of Ethics, ..." 처럼 본문 속 참조가 줄 머리에 오면 제목처럼 보인다.
    # 그 줄이 Item 8 안에 있으면 Item 8 이 잘리고, 진짜 Item 9 본문이 짧으면 가짜가 '가장 긴 본문'으로 뽑힌다
    item8 = (BODY_8 + "\nFor conflicts, see\nItem 9. Disciplinary Information below and our policies. "
             + "Concentration risk is significant. " * 20)
    items, starts = split_items([COVER, "Item 2. Material Changes\nNone.", BODY_4 + "\n" + item8,
                                 "Item 9. Disciplinary Information\nNot applicable."])
    assert items["8"].endswith("Concentration risk is significant.") and "see\nItem 9." in items["8"]
    assert items["9"] == "Not applicable." and starts["9"] == 4


def test_dotless_toc_entries_are_not_chosen():
    # 목차 줄에 점선이 없으면(Bain Capital RE) 목차도 제목 모양 → 본문 쪽 제목을 골라야 한다
    toc = "Table of Contents\nItem 2. Material Changes 2\nItem 4. Advisory Business 3\nItem 8. Methods of Analysis 3\nItem 9. Disciplinary Information 3"
    items, starts = split_items([COVER + "\n" + toc, "Item 2. Material Changes\nNo material changes.",
                                 BODY_4 + "\n" + BODY_8 + "\n" + BODY_9])
    assert starts == {"2": 2, "4": 3, "8": 3, "9": 3}
    assert items["8"].startswith("We buy and hold")


def test_item2_at_end_of_brochure_is_kept():
    # Akre 2025본: Item 2 가 Item 19 뒤(문서 끝)에 있다
    pages = [COVER + "\n" + TOC, BODY_4 + "\n" + BODY_8 + "\n" + BODY_9,
             "Item 19. Requirements for State-Registered Advisers\nNot applicable.\n"
             "Item 2. Material Changes\nRoutine updates and clarifying changes.\n16"]
    items, starts = split_items(pages)
    assert items["2"] == "Routine updates and clarifying changes." and starts["2"] == 3


def test_page_numbers_and_toc_title_are_dropped():
    # Akre 2026본: Item 2 뒤에 쪽 번호 "2", 목차 머리글 "TABLE OF / CONTENTS / Page" 가 붙었다. Brown 은 "ii"
    pages = [COVER, "Item 2. Material Changes\nRoutine updates only.\n2\nTABLE OF\nCONTENTS\nPage\n3",
             "ii\n" + BODY_4 + "\n" + BODY_8 + "\n7\n" + BODY_9]
    items, _ = split_items(pages)
    assert items["2"] == "Routine updates only."
    assert items["8"] == "We buy and hold a small number of high-quality businesses for the long term."
