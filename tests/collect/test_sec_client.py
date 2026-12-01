"""sec_get 테스트 (B7). 네트워크는 쓰지 않는다: 세션·시계·sleep 을 가짜로 바꾼다."""
import json

import pytest
import requests

from src.collect import sec_client


class FakeResp:
    def __init__(self, status: int, body: bytes = b""):
        self.status_code = status
        self.content = body


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, headers=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "at": sec_client._clock()})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, sec):
        self.sleeps.append(sec)
        self.now += sec


@pytest.fixture
def env(monkeypatch, tmp_path):
    clock = FakeClock()
    monkeypatch.setattr(sec_client, "HTTP_CACHE_DIR", tmp_path / "http")
    monkeypatch.setattr(sec_client, "_clock", clock.clock)
    monkeypatch.setattr(sec_client, "_sleep", clock.sleep)
    monkeypatch.setattr(sec_client, "_last_request_at", None)
    monkeypatch.setattr(sec_client, "_user_agent", lambda: "Mangru-Team test@example.com")

    def use(responses):
        s = FakeSession(responses)
        monkeypatch.setattr(sec_client, "_session", s)
        return s

    return clock, use


def test_user_agent_header_and_json(env):
    _, use = env
    s = use([FakeResp(200, json.dumps({"cik": "1"}).encode())])
    assert sec_client.sec_get("https://data.sec.gov/a.json") == {"cik": "1"}
    assert s.calls[0]["headers"]["User-Agent"] == "Mangru-Team test@example.com"


def test_requests_are_at_least_0_2s_apart(env):
    _, use = env
    s = use([FakeResp(200, b"{}") for _ in range(3)])
    for i in range(3):
        sec_client.sec_get(f"https://data.sec.gov/{i}.json")
    gaps = [b["at"] - a["at"] for a, b in zip(s.calls, s.calls[1:])]
    assert all(g >= 0.2 - 1e-9 for g in gaps)


def test_404_returns_none_without_retry(env):
    _, use = env
    s = use([FakeResp(404)])
    assert sec_client.sec_get("https://www.sec.gov/missing") is None
    assert len(s.calls) == 1


def test_connection_error_three_attempts_then_none(env):
    clock, use = env
    s = use([requests.ConnectionError("x")] * 3)
    assert sec_client.sec_get("https://www.sec.gov/down") is None
    assert len(s.calls) == 3
    assert 1 in clock.sleeps and 2 in clock.sleeps


def test_retry_then_success(env):
    _, use = env
    s = use([FakeResp(503), FakeResp(200, b"raw")])
    assert sec_client.sec_get("https://www.sec.gov/x.xml", kind="bytes") == b"raw"
    assert len(s.calls) == 2


def test_raw_saved_and_not_requested_again(env):
    _, use = env
    s = use([FakeResp(200, b'{"a": 1}')])
    url = "https://data.sec.gov/cached.json"
    assert sec_client.sec_get(url) == {"a": 1}
    assert sec_client.sec_get(url) == {"a": 1}
    assert len(s.calls) == 1
    assert sec_client._cache_path(url).exists()


def test_no_contact_email_returns_none(env, monkeypatch):
    _, use = env
    s = use([])
    monkeypatch.setattr(sec_client, "_user_agent", lambda: None)
    assert sec_client.sec_get("https://data.sec.gov/b.json") is None
    assert s.calls == []


# ---- 범위 요청 (큰 zip 에서 파일 하나만 읽기) ----
import io
import zipfile


class RangeResp:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self.content, self.headers = status, body, headers or {}
        self.closed = False

    def close(self):
        self.closed = True


class RangeServer:
    """Range 머리글대로 잘라 206 으로 주는 가짜 서버. honor=False 면 범위를 무시하고 200 으로 전체를 준다."""
    def __init__(self, files, honor=True):
        self.files, self.honor, self.calls, self.last = files, honor, [], None

    def get(self, url, headers=None, timeout=None, stream=False):
        self.calls.append({"url": url, "headers": headers, "stream": stream})
        body = self.files.get(url)
        if body is None:
            return RangeResp(404)
        if not self.honor or "Range" not in (headers or {}):
            self.last = RangeResp(200, body)
            return self.last
        a, b = map(int, headers["Range"].removeprefix("bytes=").split("-"))
        b = min(b, len(body) - 1)
        return RangeResp(206, body[a:b + 1], {"Content-Range": f"bytes {a}-{b}/{len(body)}"})


def _zip_bytes(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_range_request_sends_header_and_is_cached(env, monkeypatch):
    url = "https://reports.adviserinfo.sec.gov/a.zip"
    s = RangeServer({url: b"0123456789"})
    monkeypatch.setattr(sec_client, "_session", s)
    assert sec_client.sec_get_range(url, 2, 5) == b"2345"
    assert sec_client.sec_get_range(url, 2, 5) == b"2345"
    assert len(s.calls) == 1
    h = s.calls[0]["headers"]
    assert h["Range"] == "bytes=2-5" and h["User-Agent"].startswith("Mangru-Team")
    assert "Accept-Encoding" not in h and s.calls[0]["stream"] is True


def test_range_ignored_by_server_returns_none_without_reading(env, monkeypatch):
    url = "https://reports.adviserinfo.sec.gov/big.zip"
    s = RangeServer({url: b"x" * 100}, honor=False)
    monkeypatch.setattr(sec_client, "_session", s)
    assert sec_client.sec_get_range(url, 0, 9) is None       # 수 GB 를 통째로 받지 않게 끊는다
    assert s.last.closed and len(s.calls) == 1


def test_sec_zip_reads_one_member_with_ranges(env, monkeypatch):
    url = "https://reports.adviserinfo.sec.gov/briefs.zip"
    blob = _zip_bytes({"109242_1_1_20250328.pdf": b"%PDF akre", "other.pdf": b"y" * 5000,
                       "map.csv": b"CRDNumber\n109242\n"})
    s = RangeServer({url: blob})
    monkeypatch.setattr(sec_client, "_session", s)
    z = sec_client.sec_zip(url)
    assert sorted(z.namelist()) == ["109242_1_1_20250328.pdf", "map.csv", "other.pdf"]
    assert z.read("109242_1_1_20250328.pdf") == b"%PDF akre"
    assert all("Range" in c["headers"] for c in s.calls)
    n = len(s.calls)
    z2 = sec_client.sec_zip(url)                                # 두 번째는 저장본만 쓴다
    assert z2.read("109242_1_1_20250328.pdf") == b"%PDF akre" and len(s.calls) == n


def test_sec_zip_missing_returns_none(env, monkeypatch):
    monkeypatch.setattr(sec_client, "_session", RangeServer({}))
    assert sec_client.sec_zip("https://reports.adviserinfo.sec.gov/none.zip") is None


def test_range_failure_closes_streamed_response(env, monkeypatch):
    s = RangeServer({})
    monkeypatch.setattr(sec_client, "_session", s)
    resp = RangeResp(404)
    s.get = lambda url, headers=None, timeout=None, stream=False: resp
    assert sec_client.sec_get_range("https://reports.adviserinfo.sec.gov/x.zip", 0, 9) is None
    assert resp.closed                                          # 연결을 붙잡아 두지 않는다


def test_sec_zip_member_read_error_does_not_escape_as_unknown(env, monkeypatch):
    # 목차는 읽었는데 파일 본문 범위 요청이 실패 → OSError 로 올라온다 (form_adv 가 잡는다)
    url = "https://reports.adviserinfo.sec.gov/briefs2.zip"
    blob = _zip_bytes({"a.pdf": bytes(range(256)) * 20000})       # 5MB 쯤: 목차 읽기와 다른 범위
    s = RangeServer({url: blob})
    monkeypatch.setattr(sec_client, "_session", s)
    z = sec_client.sec_zip(url)
    s.files = {}                                                # 이후 요청은 404
    try:
        z.read("a.pdf")
        raise AssertionError("읽히면 안 됨")
    except OSError:
        pass


def test_range_body_cut_midway_is_retried(env, monkeypatch):
    class CutResp(RangeResp):
        @property
        def content(self):
            raise requests.ConnectionError("끊김")

        @content.setter
        def content(self, v):
            pass

    url = "https://reports.adviserinfo.sec.gov/cut.zip"
    ok = RangeResp(206, b"2345", {"Content-Range": "bytes 2-5/10"})
    calls = []
    monkeypatch.setattr(sec_client, "_session", type("S", (), {
        "get": lambda self, u, headers=None, timeout=None, stream=False: calls.append(u) or (CutResp(206) if len(calls) == 1 else ok)})())
    assert sec_client.sec_get_range(url, 2, 5) == b"2345"       # 예외가 새지 않고 두 번째에 받는다
    assert len(calls) == 2


def test_list_fetches_again_and_saves_only_checked_responses(env):
    _, use = env
    s = use([FakeResp(200, b'{"v": 1}'), FakeResp(200, b'{"v": 2}'), FakeResp(200, b'{"error": "Too Many Requests"}')])
    url = "https://data.sec.gov/submissions/CIK1.json"
    ok = lambda d: "v" in d
    assert sec_client.sec_get_list(url, ok) == ({"v": 1}, True)
    assert sec_client.sec_get_list(url, ok) == ({"v": 2}, True) and len(s.calls) == 2   # 저장본이 있어도 새로 받는다
    # Codex 3차: 오류 JSON 은 모양 검사에서 걸러 저장본을 덮어쓰지 않고, '새로 받지 못함'(False)으로 알린다
    assert sec_client.sec_get_list(url, ok) == ({"v": 2}, False)
    assert sec_client._cache_path(url).read_bytes() == b'{"v": 2}'


def test_list_failure_falls_back_to_cache_and_says_so(env, monkeypatch):
    _, use = env
    use([FakeResp(200, b'{"v": 1}'), FakeResp(404), FakeResp(200, b"<html>maintenance</html>")])
    url = "https://api.adviserinfo.sec.gov/search/firm/2"
    ok = lambda d: "v" in d
    sec_client.sec_get_list(url, ok)
    assert sec_client.sec_get_list(url, ok) == ({"v": 1}, False)        # 404 → 저장본, 최신 아님
    assert sec_client.sec_get_list(url, ok) == ({"v": 1}, False)        # HTML → 저장본, 최신 아님
    monkeypatch.setattr(sec_client, "_user_agent", lambda: None)
    assert sec_client.sec_get_list(url, ok) == ({"v": 1}, False)
    assert sec_client.sec_get_list("https://api.adviserinfo.sec.gov/none", ok) == (None, False)


def test_list_check_error_counts_as_wrong_shape_and_keeps_cache(env):
    # Codex 12/01: 모양 검사가 예외를 내면(filings 가 배열) 정상 저장본으로 넘어가지 못하고 13F 수집 전체가 멈췄다
    _, use = env
    use([FakeResp(200, b'{"filings": {"recent": {}}}'), FakeResp(200, b'{"filings": [{"recent": {}}]}')])
    url = "https://data.sec.gov/submissions/CIK3.json"
    check = lambda d: isinstance(d["filings"].get("recent"), dict)       # 배열이면 AttributeError
    assert sec_client.sec_get_list(url, check) == ({"filings": {"recent": {}}}, True)
    assert sec_client.sec_get_list(url, check) == ({"filings": {"recent": {}}}, False)   # 예외 없이 저장본, 최신 아님
    assert json.loads(sec_client._cache_path(url).read_bytes()) == {"filings": {"recent": {}}}


def test_list_parts_use_the_valid_part_and_replace_cache_only_when_all_valid(env):
    # 12/01 재검수: 한 응답을 여러 쪽이 나눠 쓰는데 한쪽 칸만 틀려도 양쪽 다 못 받았다
    _, use = env
    a, b = (lambda d: d.get("a") == 1), (lambda d: d.get("b") == 1)
    url = "https://api.adviserinfo.sec.gov/search/firm/9"
    use([FakeResp(200, b'{"a": 1, "b": 0}'),       # 저장본 없음 + a 만 맞음
         FakeResp(200, b'{"a": 1, "b": 1}'),       # 둘 다 맞음 → 저장
         FakeResp(200, b'{"a": 0, "b": 1}'),       # b 만 맞음 → b 는 새 값, a 는 저장본(최신 아님)
         FakeResp(404)])
    parts = {"a": a, "b": b}
    assert sec_client.sec_get_list_parts(url, parts) == {"a": ({"a": 1, "b": 0}, True), "b": (None, False)}
    assert not sec_client._cache_path(url).exists()                    # 일부만 맞는 응답은 저장하지 않는다
    assert sec_client.sec_get_list_parts(url, parts) == {"a": ({"a": 1, "b": 1}, True), "b": ({"a": 1, "b": 1}, True)}
    assert sec_client.sec_get_list_parts(url, parts) == {"a": ({"a": 1, "b": 1}, False), "b": ({"a": 0, "b": 1}, True)}
    assert sec_client.sec_get_list_parts(url, parts) == {"a": ({"a": 1, "b": 1}, False), "b": ({"a": 1, "b": 1}, False)}
    assert json.loads(sec_client._cache_path(url).read_bytes()) == {"a": 1, "b": 1}   # 정상 저장본 그대로


def test_iapd_part1_and_2a_are_checked_separately(env):
    # 12/01 재검수: 저장본이 없을 때 브로셔 목록만 비어도 Part 1 조회까지 멈췄고, 제출일만 빠져도 2A 를 못 받았다
    from src.collect import form_adv
    _, use = env
    basic = {"advFilingDate": "07/13/2026"}
    one = {"brochureVersionID": 1051519, "brochureName": "B", "dateSubmitted": "7/13/2026"}
    wrap = lambda ia: json.dumps({"hits": {"hits": [{"_source": {"iacontent": json.dumps(ia)}}]}}).encode()
    part1_only = wrap({"basicInformation": basic, "brochures": {"brochuredetails": []}})
    brochures_only = wrap({"brochures": {"brochuredetails": [one]}})
    use([FakeResp(200, part1_only), FakeResp(200, part1_only), FakeResp(200, brochures_only), FakeResp(200, brochures_only)])
    ia, fresh = form_adv._iacontent("105633", "part1")
    assert ia["basicInformation"] == basic and fresh is True
    assert form_adv._iacontent("105633", "2a") == (None, False)
    ia, fresh = form_adv._iacontent("105633", "2a")
    assert ia["brochures"]["brochuredetails"] == [one] and fresh is True
    assert form_adv._iacontent("105633", "part1") == (None, False)
    assert not sec_client._cache_path(form_adv.IAPD_FIRM_URL.format(crd="105633")).exists()


def test_non_json_first_response_is_not_cached(env):
    _, use = env
    s = use([FakeResp(200, b"<html>x</html>"), FakeResp(200, b'{"v": 2}')])
    url = "https://data.sec.gov/submissions/CIK2.json"
    assert sec_client.sec_get(url) is None and not sec_client._cache_path(url).exists()
    assert sec_client.sec_get(url) == {"v": 2} and len(s.calls) == 2     # 다음에 다시 받는다


def test_refresh_fetches_again_and_falls_back_to_cache(env):
    # Data scripts/analysis_load_13f.py 는 13F 데이터셋 안내 페이지(HTML)를 refresh=True 로 받는다 (리뷰 11/25)
    _, use = env
    s = use([FakeResp(200, b"<html>v1</html>"), FakeResp(200, b"<html>v2</html>"), FakeResp(404)])
    url = "https://www.sec.gov/dera/data/form-13f"
    assert sec_client.sec_get(url, "bytes", refresh=True) == b"<html>v1</html>"
    assert sec_client.sec_get(url, "bytes", refresh=True) == b"<html>v2</html>" and len(s.calls) == 2
    assert sec_client.sec_get(url, "bytes", refresh=True) == b"<html>v2</html>"   # 못 받으면 저장본
    assert sec_client.sec_get(url, "bytes") == b"<html>v2</html>" and len(s.calls) == 3   # refresh 없으면 저장본만
