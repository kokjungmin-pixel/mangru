"""모든 SEC 요청은 sec_get 하나로 (Frontend · 조재연).

- User-Agent: "Mangru-Team <SEC_CONTACT_EMAIL>" (.env). 이메일은 로그에 남기지 않는다.
- 속도: 요청 사이 0.2초 이상(초당 5회. SEC 한도는 초당 10회).
- 실패: 최대 3번 시도(사이에 1초, 2초 대기). 404는 바로 None.
- 원본 저장: data_cache/raw/http/ 에 저장하고, 같은 주소는 다시 요청하지 않고 저장본을 쓴다.
- 예외를 던지지 않는다. 끝내 못 받으면 None.
- 큰 zip(월별 브로셔 묶음 0.4~3GB)은 sec_zip 으로 목차와 필요한 파일만 범위 요청(Range)으로 읽는다.
"""
import hashlib
import io
import json
import logging
import os
import threading
import time
import zipfile
from pathlib import Path
from typing import Literal

import requests
from dotenv import load_dotenv

from src.config import RAW_DIR, ROOT

log = logging.getLogger(__name__)

HTTP_CACHE_DIR: Path = RAW_DIR / "http"
MIN_INTERVAL_SEC = 0.2
MAX_ATTEMPTS = 3
BACKOFF_SEC = (1, 2)            # 1번째 실패 후 1초, 2번째 실패 후 2초
TIMEOUT_SEC = 30
_RETRY_STATUS = {429, 500, 502, 503, 504}

# 테스트에서 바꿔 끼울 수 있게 모듈 속성으로 둔다
_clock = time.monotonic
_sleep = time.sleep
_lock = threading.Lock()
_last_request_at: float | None = None
_session: requests.Session | None = None


def _user_agent() -> str | None:
    load_dotenv(ROOT / ".env", override=False)
    email = os.getenv("SEC_CONTACT_EMAIL", "").strip()
    return f"Mangru-Team {email}" if email else None


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
    return _session


def _cache_path(url: str) -> Path:
    return HTTP_CACHE_DIR / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".bin")


def _throttle() -> None:
    """직전 요청 뒤 MIN_INTERVAL_SEC 가 지날 때까지 기다린다(스레드 사이에서도)."""
    global _last_request_at
    with _lock:
        if _last_request_at is not None:
            wait = MIN_INTERVAL_SEC - (_clock() - _last_request_at)
            if wait > 0:
                _sleep(wait)
        _last_request_at = _clock()


def _decode(body: bytes, kind: str, url: str):
    if kind == "bytes":
        return body
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        log.warning("SEC 응답이 JSON이 아님: %s", url)
        return None


def _fetch(url: str, user_agent: str, byte_range: tuple[int, int] | None = None) -> requests.Response | None:
    headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
    want, extra = 200, {}
    if byte_range is not None:
        # 압축 응답이면 바이트 위치가 어긋나므로 Accept-Encoding 은 뺀다. stream 은 아래 200 처리용
        headers = {"User-Agent": user_agent, "Range": f"bytes={byte_range[0]}-{byte_range[1]}"}
        want, extra = 206, {"stream": True}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        _throttle()
        try:
            resp = _get_session().get(url, headers=headers, timeout=TIMEOUT_SEC, **extra)
            if resp.status_code == want:
                _ = resp.content   # stream 이면 본문을 여기서 받는다 → 도중에 끊겨도 아래 except 로 다시 시도
                return resp
        except requests.RequestException as e:
            reason = f"연결 오류({type(e).__name__})"
        else:
            if byte_range is not None:
                resp.close()   # stream 응답은 닫아야 연결을 놓는다
                if resp.status_code == 200:   # 범위를 무시하고 전체(수 GB)를 보내는 중 → 본문을 읽지 않고 끊는다
                    log.warning("SEC 범위 요청을 지원하지 않음: %s", url)
                    return None
            if resp.status_code == 404:
                log.info("SEC 404: %s", url)
                return None
            if resp.status_code not in _RETRY_STATUS:
                log.warning("SEC HTTP %s (재시도 안 함): %s", resp.status_code, url)
                return None
            reason = f"HTTP {resp.status_code}"
        log.warning("SEC 요청 실패 %d/%d %s: %s", attempt, MAX_ATTEMPTS, reason, url)
        if attempt < MAX_ATTEMPTS:
            _sleep(BACKOFF_SEC[attempt - 1])
    return None


def _save(path: Path, body: bytes, url: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    except OSError as e:
        log.warning("원본 저장 실패(%s): %s", type(e).__name__, url)


def _passes(check, value) -> bool:
    """모양 검사. 검사가 예외를 내면(예: 배열 자리에 dict 를 가정) '모양이 다름'으로 본다 — 저장본으로 넘어가게 (Codex 12/01)."""
    try:
        return bool(check(value))
    except Exception:  # noqa: BLE001 — 외부 응답이라 어떤 모양이든 올 수 있다
        return False


def _fetch_decoded(url: str, kind: str):
    """새로 받아 해석만 한다(저장하지 않음) → (값, 원본 bytes). 못 받거나 해석이 안 되면 값은 None."""
    user_agent = _user_agent()
    if user_agent is None:
        log.warning("SEC_CONTACT_EMAIL 이 .env 에 없어 SEC 요청을 보내지 않음: %s", url)
        return None, None
    resp = _fetch(url, user_agent)
    if resp is None:
        return None, None
    return _decode(resp.content, kind, url), resp.content


def _fresh(url: str, kind: str, check=None):
    """새로 받아 해석·모양 검사를 통과한 값만 저장하고 돌려준다. 아니면 None (점검 화면 HTML·오류 JSON 이 저장본을 덮어쓰지 않게)."""
    value, raw = _fetch_decoded(url, kind)
    if value is None or (check is not None and not _passes(check, value)):
        if value is not None:
            log.warning("SEC 응답 모양이 예상과 다름(저장하지 않음): %s", url)
        return None
    _save(_cache_path(url), raw, url)
    return value


def sec_get(url: str, kind: Literal["json", "bytes"] = "json", refresh: bool = False) -> dict | bytes | None:
    """SEC 주소 하나를 받아 JSON(dict) 또는 원본 bytes로 돌려준다. 404·끝내 실패하면 None. 저장본이 있으면 그것을 쓴다.
    refresh=True: 먼저 새로 받고 못 받으면 저장본 (Data 13F 데이터셋 안내 페이지 등 HTML). 모양 검사가 필요한 JSON 목록은 sec_get_list."""
    path = _cache_path(url)
    if path.exists() and not refresh:
        return _decode(path.read_bytes(), kind, url)
    value = _fresh(url, kind)
    if value is None and path.exists():
        return _decode(path.read_bytes(), kind, url)
    return value


def sec_get_list(url: str, check) -> tuple[dict | None, bool]:
    """바뀌는 목록(13F 제출 목록, IAPD 회사 정보)용 → (값, 새로 받았는가).
    저장본이 있어도 먼저 새로 받고, check(값)을 통과한 응답만 저장한다. 못 받거나 모양이 틀리면 저장본을 쓰되
    False 를 돌려준다 — 부르는 쪽은 '최신인지 모름'(새 공시 여부 확인 불가)으로 다뤄야 한다 (A4-5 "3회 시도 후 캐시")."""
    value = _fresh(url, "json", check)
    if value is not None:
        return value, True
    path = _cache_path(url)
    if path.exists():
        cached = _decode(path.read_bytes(), "json", url)
        if cached is not None and _passes(check, cached):
            log.warning("새로 받지 못해 저장본 사용: %s", url)
            return cached, False
    return None, False


def sec_get_list_parts(url: str, checks: dict) -> dict[str, tuple[dict | None, bool]]:
    """바뀌는 목록 하나를 여러 쪽이 나눠 쓸 때(IAPD 회사 정보: ADV Part 1 은 마지막 제출일, 2A 는 브로셔 목록)
    → {쪽: (값, 새로 받았는가)}. 새 응답에서 그 쪽 칸이 맞으면 새 값, 아니면 저장본에서 그 쪽 칸이 맞으면 저장본(최신 아님),
    둘 다 아니면 (None, False). 저장본은 모든 쪽 칸이 맞을 때만 교체한다 — 일부만 맞는 응답이 정상 저장본을 덮어쓰지 않고,
    한쪽 칸이 틀렸다고 다른 쪽까지 못 받지 않게 (12/01 재검수)."""
    value, raw = _fetch_decoded(url, "json")
    ok = {name: value is not None and _passes(check, value) for name, check in checks.items()}
    if value is not None and all(ok.values()):
        _save(_cache_path(url), raw, url)
    elif value is not None:
        log.warning("SEC 응답 일부만 모양이 맞음(저장하지 않음): %s", url)
    path, cached = _cache_path(url), None
    if not all(ok.values()) and path.exists():
        cached = _decode(path.read_bytes(), "json", url)
    out = {}
    for name, check in checks.items():
        if ok[name]:
            out[name] = (value, True)
        elif cached is not None and _passes(check, cached):
            log.warning("새로 받지 못해 저장본 사용(%s): %s", name, url)
            out[name] = (cached, False)
        else:
            out[name] = (None, False)
    return out


def sec_get_range(url: str, start: int, end: int) -> bytes | None:
    """주소의 start~end 바이트(end 포함)만 받는다. 큰 zip 에서 파일 하나만 읽을 때 쓴다.
    저장·재사용은 sec_get 과 같고, 응답에 전체 크기가 오면 함께 저장한다(sec_zip 이 씀)."""
    path = _cache_path(f"{url}#bytes={start}-{end}")
    if path.exists():
        return path.read_bytes()
    user_agent = _user_agent()
    if user_agent is None:
        log.warning("SEC_CONTACT_EMAIL 이 .env 에 없어 SEC 요청을 보내지 않음: %s", url)
        return None
    resp = _fetch(url, user_agent, (start, end))
    if resp is None:
        return None
    _save(path, resp.content, url)
    total = (resp.headers.get("Content-Range") or "").rpartition("/")[2]
    if total.isdigit():
        _save(_cache_path(f"{url}#size"), total.encode(), url)
    return resp.content


class _RemoteFile(io.RawIOBase):
    """zipfile 이 읽는 만큼만 범위 요청으로 받는 읽기 전용 파일."""

    def __init__(self, url: str, size: int):
        self.url, self.size, self.pos = url, size, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self.pos = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence] + offset
        return self.pos

    def readinto(self, b) -> int:
        if self.pos >= self.size or not len(b):
            return 0
        data = sec_get_range(self.url, self.pos, min(self.pos + len(b), self.size) - 1)
        if data is None:
            raise OSError(f"SEC 범위 요청 실패: {self.url}")
        data = data[:len(b)]   # 서버가 요청보다 길게 주어도 버퍼만큼만
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


def sec_zip(url: str) -> zipfile.ZipFile | None:
    """큰 zip 을 통째로 받지 않고 목차와 필요한 파일만 범위 요청으로 읽는 ZipFile. 없거나 못 읽으면 None.
    돌려받은 ZipFile 의 read() 도 네트워크를 쓰므로 예외가 날 수 있다(부르는 쪽이 잡는다)."""
    if sec_get_range(url, 0, 0) is None:
        return None
    size_path = _cache_path(f"{url}#size")
    if not size_path.exists():
        log.warning("SEC 응답에 전체 크기(Content-Range)가 없음: %s", url)
        return None
    try:
        raw = _RemoteFile(url, int(size_path.read_text()))
        return zipfile.ZipFile(io.BufferedReader(raw, buffer_size=1 << 20))
    except Exception as e:  # noqa: BLE001 — 외부 파일이라 zipfile 이 여러 종류의 예외를 던진다. 이 함수는 None 으로 끝낸다
        log.warning("zip 을 읽지 못함(%s): %s", type(e).__name__, url)
        return None
