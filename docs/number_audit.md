# 숫자 검수 (B7)

`python scripts/analysis_number_audit.py` 가 만든다. 대상: demo1, demo2, demo3.

## 수치 원문 일치 **506/506**

| 검수 방법 | 일치 | 뜻 |
|---|---|---|
| 다시 계산 | 486/486 | SEC 원문에서 값을 따로 계산해 화면 숫자와 맞춰 봤다 |
| 원문 대조 | 11/11 | 이름·인용이 원문 안에 그대로 있는지 찾아봤다 |
| 표기 확인 | 9/9 | 수집한 값을 화면이 바꾸지 않고 그대로 쓰는지 봤다 |

**다시 계산**하는 코드는 `src/analysis/metrics.py` 를 부르지 않는다. `docs/metrics.md` 1~4장을
보고 따로 한 번 더 구현했다. 같은 코드를 두 번 돌리면 검수가 되지 않기 때문이다.
분할 보정 상수도 `config` 가 아니라 문서에 적힌 값(1.4 / 0.7~1.4 / 0.55~1.8)을 썼다.

## 일치하지 않은 것

없음.

## 전체

| 운용사 | 항목 | 화면 표기 | 원문 위치 | 직접 계산 | 방법 | 일치 |
|---|---|---|---|---|---|---|
| Akre Capital Management, LLC | 13F 비교표 숫자 (표 21줄 × 6) | 126개 | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000022/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000014/) | 정보표에서 다시 계산 | 다시 계산 | O |
| Akre Capital Management, LLC | 상위 10종목 비중 (최신) | 86.5% | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000022/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000014/) | 86.5% | 다시 계산 | O |
| Akre Capital Management, LLC | 상위 10종목 비중 (직전) | 87.9% | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000022/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000014/) | 87.9% | 다시 계산 | O |
| Akre Capital Management, LLC | 회전율 | 0.6% | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000022/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/1112520/000111252026000014/) | 0.6% | 다시 계산 | O |
| Akre Capital Management, LLC | 운용자산 | $11.8B | [Form ADV Part 1A (2026-06-04)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260601_20260630.zip#FilingID=2111026) | Item 5.F 수집값 11,821,915,481 | 표기 확인 | O |
| Akre Capital Management, LLC | 직원 수 | 12명 | [Form ADV Part 1A (2026-06-04)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260601_20260630.zip#FilingID=2111026) | Item 5.A 수집값 12 | 표기 확인 | O |
| Akre Capital Management, LLC | 사모펀드 수 | 3개 | [Form ADV Part 1A (2026-06-04)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260601_20260630.zip#FilingID=2111026) | Schedule D 7.B.(1) 수집값 3 | 표기 확인 | O |
| Akre Capital Management, LLC | Schedule A 임원 수 | 10명 | [Form ADV Part 1A (2026-06-04)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260601_20260630.zip#FilingID=2111026) | 10명 | 다시 계산 | O |
| Akre Capital Management, LLC | 전략 인용 | "Client accounts focus on capital growth wherein the Adviser ..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1034720) p.6 | Item 8 본문에 있음 | 원문 대조 | O |
| Akre Capital Management, LLC | 전략 인용 | "The Adviser engages in the following types of arbitrage: eve..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1034720) p.6 | Item 8 본문에 있음 | 원문 대조 | O |
| Akre Capital Management, LLC | 전략 인용 | "The Adviser engages or may engage in the following types of ..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1034720) p.6 | Item 8 본문에 있음 | 원문 대조 | O |
| Akre Capital Management, LLC | 13F 분기 수 | 14개 | SEC EDGAR 13F-HR 목록 | 14개 | 다시 계산 | O |
| Brown Capital Management, LLC | 13F 비교표 숫자 (표 58줄 × 6) | 348개 | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/885062/000139834426018883/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/885062/000139834426012784/) | 정보표에서 다시 계산 | 다시 계산 | O |
| Brown Capital Management, LLC | 상위 10종목 비중 (최신) | 46.3% | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/885062/000139834426018883/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/885062/000139834426012784/) | 46.3% | 다시 계산 | O |
| Brown Capital Management, LLC | 상위 10종목 비중 (직전) | 45.7% | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/885062/000139834426018883/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/885062/000139834426012784/) | 45.7% | 다시 계산 | O |
| Brown Capital Management, LLC | 회전율 | 8.8% | [13F 2026Q3](https://www.sec.gov/Archives/edgar/data/885062/000139834426018883/) · [직전 2026Q2](https://www.sec.gov/Archives/edgar/data/885062/000139834426012784/) | 8.8% | 다시 계산 | O |
| Brown Capital Management, LLC | 운용자산 | $4.5B | [Form ADV Part 1A (2026-07-13)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363) | Item 5.F 수집값 4,536,497,889 | 표기 확인 | O |
| Brown Capital Management, LLC | 직원 수 | 37명 | [Form ADV Part 1A (2026-07-13)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363) | Item 5.A 수집값 37 | 표기 확인 | O |
| Brown Capital Management, LLC | 사모펀드 수 | 0개 | [Form ADV Part 1A (2026-07-13)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363) | Schedule D 7.B.(1) 수집값 0 | 표기 확인 | O |
| Brown Capital Management, LLC | Schedule A 임원 수 | 10명 | [Form ADV Part 1A (2026-07-13)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363) | 10명 | 다시 계산 | O |
| Brown Capital Management, LLC | 신호 demo2-key_person-1 | 임원 1명 추가: GARRISON, LISA, ANNE(CHIEF COMPLIANCE OFFICER) | [Form ADV Part 1A Schedule A](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363) | GARRISON, LISA, ANNE(CHIEF COMPLIANCE OFFICER) | 원문 대조 | O |
| Brown Capital Management, LLC | 신호 demo2-key_person-2 | 임원 1명 제외: BURKS, ROBERT, E(CHIEF COMPLIANCE OFFICER) | [Form ADV Part 1A Schedule A](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363) | BURKS, ROBERT, E(CHIEF COMPLIANCE OFFICER) | 원문 대조 | O |
| Brown Capital Management, LLC | 전략 인용 | "BCM's approach is primarily one of fundamental analysis in e..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1051519) p.8 | Item 8 본문에 있음 | 원문 대조 | O |
| Brown Capital Management, LLC | 전략 인용 | "Primary among these aspects are our evaluation of a company'..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1051519) p.8 | Item 8 본문에 있음 | 원문 대조 | O |
| Brown Capital Management, LLC | 전략 인용 | "The investment strategy employed by Brown Capital Management..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1051519) p.8 | Item 8 본문에 있음 | 원문 대조 | O |
| Brown Capital Management, LLC | 13F 분기 수 | 14개 | SEC EDGAR 13F-HR 목록 | 14개 | 다시 계산 | O |
| Warburg Pincus LLC | 운용자산 | $108.7B | [Form ADV Part 1A (2026-03-31)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260301_20260331.zip#FilingID=2062833) | Item 5.F 수집값 108,658,034,720 | 표기 확인 | O |
| Warburg Pincus LLC | 직원 수 | 829명 | [Form ADV Part 1A (2026-03-31)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260301_20260331.zip#FilingID=2062833) | Item 5.A 수집값 829 | 표기 확인 | O |
| Warburg Pincus LLC | 사모펀드 수 | 213개 | [Form ADV Part 1A (2026-03-31)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260301_20260331.zip#FilingID=2062833) | Schedule D 7.B.(1) 수집값 213 | 표기 확인 | O |
| Warburg Pincus LLC | Schedule A 임원 수 | 7명 | [Form ADV Part 1A (2026-03-31)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260301_20260331.zip#FilingID=2062833) | 7명 | 다시 계산 | O |
| Warburg Pincus LLC | 전략 인용 | "The Firm focuses on thesis-driven investments in companies w..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1034638) p.17 | Item 8 본문에 있음 | 원문 대조 | O |
| Warburg Pincus LLC | 전략 인용 | "Our investment philosophy prioritizes operational performanc..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1034638) p.17 | Item 8 본문에 있음 | 원문 대조 | O |
| Warburg Pincus LLC | 전략 인용 | "The Firm's investment professionals focus primarily on growt..." | [Form ADV Part 2A Item 8](https://files.adviserinfo.sec.gov/IAPD/Content/Common/crd_iapd_Brochure.aspx?BRCHR_VRSN_ID=1034638) p.17 | Item 8 본문에 있음 | 원문 대조 | O |
| Warburg Pincus LLC | 13F 분기 수 | 0개 | SEC EDGAR 13F-HR 목록 | 0개 | 다시 계산 | O |

## 발표 전에 사람이 한 번 더 볼 것

아래는 **계산이 아니라 옮겨 적은 값**이라 코드로는 더 볼 게 없다. 원문을 열어 눈으로 맞춰 본다.

- [ ] Akre Capital Management, LLC 운용자산 = $11.8B — [Form ADV Part 1A (2026-06-04)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260601_20260630.zip#FilingID=2111026)
- [ ] Akre Capital Management, LLC 직원 수 = 12명 — [Form ADV Part 1A (2026-06-04)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260601_20260630.zip#FilingID=2111026)
- [ ] Akre Capital Management, LLC 사모펀드 수 = 3개 — [Form ADV Part 1A (2026-06-04)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260601_20260630.zip#FilingID=2111026)
- [ ] Brown Capital Management, LLC 운용자산 = $4.5B — [Form ADV Part 1A (2026-07-13)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363)
- [ ] Brown Capital Management, LLC 직원 수 = 37명 — [Form ADV Part 1A (2026-07-13)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363)
- [ ] Brown Capital Management, LLC 사모펀드 수 = 0개 — [Form ADV Part 1A (2026-07-13)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260701_20260731.zip#FilingID=2115363)
- [ ] Warburg Pincus LLC 운용자산 = $108.7B — [Form ADV Part 1A (2026-03-31)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260301_20260331.zip#FilingID=2062833)
- [ ] Warburg Pincus LLC 직원 수 = 829명 — [Form ADV Part 1A (2026-03-31)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260301_20260331.zip#FilingID=2062833)
- [ ] Warburg Pincus LLC 사모펀드 수 = 213개 — [Form ADV Part 1A (2026-03-31)](https://reports.adviserinfo.sec.gov/reports/foia/advFilingData/2026/ADV_Filing_Data_20260301_20260331.zip#FilingID=2062833)

## 이 검수가 못 잡는 것

- 원문 자체가 틀린 경우(운용사가 잘못 제출한 공시).
- 수집 단계에서 원문을 잘못 읽은 경우. 13F 정보표를 읽는 부분은 `docs/verified.md` 의 손 대조 기록으로 확인한다.
- LLM 이 쓴 설명 문장의 숫자. 그쪽은 `src/analysis/verify.py`(B6)가 실행할 때마다 자동으로 잡는다.
