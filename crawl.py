"""금융투자협회 채용게시판(m_96)에서 '신입'·'인턴' 제목검색 결과를 모아 JSON으로 저장한다.

KOFIA 는 해외 IP 를 막는다(GitHub Actions, Claude 클라우드 모두 연결 실패).
그래서 이 스크립트는 국내 리전 VM 에서 cron 으로 돈다. 적합도 판단과 노션 입력은
Claude 의 매일 아침 작업이 이 JSON 을 읽어서 한다.

표준 라이브러리만 쓴다. VM 에 pip 설치 없이 python3 만 있으면 돈다.
요청·파싱 방식은 sejeans/kofia-info(회원사동정, m_95) 를 따랐다. 두 게시판의
표 구조가 같다.

사용법:
    python3 crawl.py                 # data/kofia_jobs.json 갱신
    python3 crawl.py --out x.json    # 다른 경로
"""
from __future__ import annotations

import argparse
import html as _html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

KST = timezone(timedelta(hours=9))
BASE = "https://www.kofia.or.kr/brd/m_96/"
LIST_URL = BASE + "list.do"
VIEW_URL = BASE + "view.do?seq={seq}"

KEYWORDS = ["신입", "인턴"]
LOOKBACK_DAYS = 45      # 등록일이 이보다 오래된 글은 목록에서 더 넘기지 않는다
KEEP_DAYS = 60          # JSON 에 남겨두는 기간
MAX_PAGES = 10          # 검색어 하나당 최대 쪽수 (한 쪽 10건)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 30
MAX_RETRY = 2
GAP = 1.0               # 요청 사이 최소 간격(초)
_last = 0.0


def log(msg: str) -> None:
    print(f"[{datetime.now(KST):%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def fetch(url: str) -> tuple[str, str]:
    """(본문, 오류). 실패해도 예외를 올리지 않는다."""
    global _last
    for attempt in range(1, MAX_RETRY + 1):
        wait = GAP - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept-Language": "ko"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                return res.read().decode("utf-8", "replace"), ""
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == MAX_RETRY:
                return "", f"{type(exc).__name__}: {str(exc)[:120]}"
            log(f"  [재시도 {attempt}/{MAX_RETRY}] {url[:80]}")
            time.sleep(2 * attempt)
    return "", "알 수 없음"


# ---------------------------------------------------------------------------
# 목록 표 읽기 (kofia-info 의 표읽기와 같은 방식)
# ---------------------------------------------------------------------------

_NOISE = re.compile(r"\b(new|blind|hidden|skip|ico|icon)\b", re.I)
# 새 글 제목 칸에 class="left new" 가 붙는다. 표 뼈대는 잡음으로 보지 않는다.
_SKELETON = {"table", "thead", "tbody", "tfoot", "tr", "td", "th"}
_VOID = {"img", "br", "hr", "input", "meta", "link", "area", "base",
         "col", "embed", "source", "track", "wbr"}


class TableRows(HTMLParser):
    """줄마다 (칸 글자 목록, 그 줄의 링크들) 을 모은다."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[list[str], str]] = []
        self._cells: list[str] = []
        self._text: list[str] = []
        self._links: list[str] = []
        self._in_cell = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self._skip:
            if tag not in _VOID:
                self._skip += 1
            return
        if (tag not in _SKELETON and tag not in _VOID
                and _NOISE.search(a.get("class") or "")):
            self._skip = 1
            return
        if tag == "tr":
            self._end_cell()
            self._cells, self._links = [], []
        elif tag in ("td", "th"):
            self._end_cell()
            self._in_cell = True
        if a.get("href"):
            self._links.append(a["href"])

    def handle_endtag(self, tag):
        if self._skip:
            self._skip -= 1
            return
        if tag in ("td", "th"):
            self._end_cell()
        elif tag == "tr":
            self._end_cell()
            if self._cells:
                self.rows.append((self._cells, " ".join(self._links)))
            self._cells, self._links = [], []

    def handle_data(self, data):
        if not self._skip and self._in_cell:
            self._text.append(data)

    def _end_cell(self):
        if self._in_cell:
            self._cells.append(" ".join("".join(self._text).split()))
            self._text = []
            self._in_cell = False


def table_rows(page: str) -> list[tuple[list[str], str]]:
    p = TableRows()
    try:
        p.feed(page)
        p.close()
    except Exception:  # noqa: BLE001 - 깨진 HTML 이라도 읽은 데까지 쓴다
        pass
    return p.rows


_TAG = re.compile(r"(?s)<[^>]+>")
_BR = re.compile(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6]|table)\s*>")
_SCRIPT = re.compile(r"(?is)<(script|style)[^>]*>.*?</\1>")


def text_of(fragment: str) -> str:
    """HTML 조각을 줄바꿈을 살린 글로 바꾼다. 태그 처리 후 참조를 푼다."""
    s = _SCRIPT.sub(" ", fragment or "")
    s = _BR.sub("\n", s)
    s = re.sub(r"(?i)</t[dh]\s*>", "\t", s)
    s = _TAG.sub("", s)
    s = _html.unescape(s).replace("\xa0", " ")
    out, blank = [], 0
    for line in s.split("\n"):
        line = " ".join(line.replace("\t", " ").split())
        if line:
            out.append(line)
            blank = 0
        else:
            blank += 1
            if blank == 1 and out:
                out.append("")
    return "\n".join(out).strip()


def ymd(s: str) -> str:
    m = re.search(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", str(s or ""))
    if not m:
        return ""
    try:
        return f"{date(*(int(x) for x in m.groups())):%Y-%m-%d}"
    except ValueError:
        return ""


_SEQ = re.compile(r"view\.do\?seq=(\d+)")


def list_page(keyword: str, page: int) -> tuple[list[dict], str]:
    """검색 결과 한 쪽. 칸 순서: 번호 · 회원사명 · 제목 · 첨부 · 등록일."""
    q = urllib.parse.urlencode({"srchTp": "0", "srchWord": keyword,
                                "page": str(page)})
    body, err = fetch(f"{LIST_URL}?{q}")
    if err:
        return [], err
    posts, seen = [], set()
    for cells, links in table_rows(body):
        m = _SEQ.search(links)
        if not m or len(cells) < 4:
            continue
        seq = m.group(1)
        if seq in seen:
            continue
        reg = next((ymd(c) for c in reversed(cells) if ymd(c)), "")
        title = max(cells[1:], key=len, default="").strip()
        company = cells[1].strip() if len(cells) > 2 else ""
        if company == title:
            company = ""
        if not title:
            continue
        seen.add(seq)
        posts.append({"seq": seq, "회원사": company, "제목": title,
                      "등록일": reg, "링크": VIEW_URL.format(seq=seq)})
    return posts, ""


# ---------------------------------------------------------------------------
# 상세
# ---------------------------------------------------------------------------

_FIELD = r"<th[^>]*>\s*{0}\s*</th>\s*<td[^>]*>(.*?)</td>"


def field(page: str, name: str) -> str:
    m = re.search(_FIELD.format(name), page, re.S)
    return text_of(m.group(1)) if m else ""


def body_block(page: str) -> str:
    """<div id="write"> 안쪽. 안에 <div> 가 또 있어 </td> 까지 붙은 자리를 먼저 찾는다."""
    m = re.search(r'<div id="write"[^>]*>(.*?)</div>\s*</td>', page, re.S)
    if m:
        return m.group(1)
    m = re.search(r'<div id="write"[^>]*>(.*?)</div>', page, re.S)
    return m.group(1) if m else ""


def links_in_field(page: str, name_re: str, base: str) -> list[dict]:
    out = []
    for cell in re.findall(rf"<th[^>]*>\s*{name_re}\s*</th>\s*<td[^>]*>(.*?)</td>",
                           page, re.S):
        for href, inner in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                                      cell, re.S):
            name = text_of(inner)
            if not name:   # 첨부는 <img alt="... 파일 다운로드"> 로만 이름이 있다
                alt = re.search(r'alt="([^"]*)"', inner)
                name = _html.unescape(alt.group(1)) if alt else ""
                name = re.sub(r"\s*파일 다운로드$", "", name)
            out.append({"이름": name or "링크",
                        "url": urljoin(base, _html.unescape(href))})
    return out


def read_post(p: dict) -> tuple[dict, str]:
    page, err = fetch(p["링크"])
    if err:
        return p, err
    content = text_of(body_block(page))
    p = dict(p)
    p["제목"] = field(page, "제목") or p["제목"]
    p["회원사"] = field(page, "회원사명") or p["회원사"]
    reg = " ".join(field(page, "등록일").split())
    p["등록일시"] = reg[:16] if reg else p["등록일"]
    period = field(page, "접수기간")
    p["접수기간"] = period if period.strip(" ~") else ""   # 비어 있으면 '~' 만 나온다
    p["사이트"] = [x["url"] for x in links_in_field(page, "사이트바로가기", p["링크"])]
    p["첨부"] = links_in_field(page, r"첨부\d*", p["링크"])
    p["내용"] = content
    if not content:
        return p, "본문(div#write)을 찾지 못했습니다"
    return p, ""


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------

def collect(cutoff: str) -> tuple[dict[str, dict], list[str]]:
    """검색어별로 등록일이 cutoff 이후인 글을 모은다. {seq: 글}, 오류목록."""
    found: dict[str, dict] = {}
    errors: list[str] = []
    for kw in KEYWORDS:
        for page in range(1, MAX_PAGES + 1):
            posts, err = list_page(kw, page)
            if err:
                errors.append(f"'{kw}' 목록 {page}쪽: {err}")
                log(f"  [실패] '{kw}' {page}쪽 - {err}")
                break
            fresh = [p for p in posts if not p["등록일"] or p["등록일"] >= cutoff]
            for p in fresh:
                found.setdefault(p["seq"], {**p, "검색어": []})
                if kw not in found[p["seq"]]["검색어"]:
                    found[p["seq"]]["검색어"].append(kw)
            log(f"  '{kw}' {page}쪽 - {len(posts)}건 중 기간 안 {len(fresh)}건")
            oldest = min((p["등록일"] for p in posts if p["등록일"]), default="")
            if not posts or (oldest and oldest < cutoff):
                break
    return found, errors


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent / "data" / "kofia_jobs.json"))
    args = ap.parse_args()
    out = Path(args.out)

    now = datetime.now(KST)
    today = now.date()
    cutoff = f"{today - timedelta(days=LOOKBACK_DAYS):%Y-%m-%d}"
    keep_from = f"{today - timedelta(days=KEEP_DAYS):%Y-%m-%d}"

    old: dict[str, dict] = {}
    if out.exists():
        try:
            old = {x["seq"]: x for x in json.loads(out.read_text("utf-8"))["items"]}
        except Exception as exc:  # noqa: BLE001
            log(f"[주의] 기존 JSON 을 못 읽어 새로 만듭니다: {exc}")

    log(f"수집 시작 (등록일 {cutoff} 이후)")
    found, errors = collect(cutoff)

    items: dict[str, dict] = {}
    new_count = 0
    for seq, p in found.items():
        prev = old.get(seq)
        if prev and prev.get("내용"):
            # 이미 상세를 읽은 글은 다시 읽지 않는다. 검색어만 합친다.
            merged = dict(prev)
            merged["검색어"] = sorted(set(prev.get("검색어", [])) | set(p["검색어"]))
            items[seq] = merged
            continue
        full, err = read_post(p)
        if err:
            errors.append(f"seq={seq} 상세: {err}")
            log(f"  [실패] 상세 seq={seq} - {err}")
        full["처음수집"] = (prev or {}).get("처음수집") or now.isoformat(timespec="seconds")
        items[seq] = full
        new_count += 1

    # 이번 검색에서 안 보였어도 보관 기간 안의 글은 남긴다(일시 오류 대비).
    for seq, prev in old.items():
        if seq not in items and prev.get("등록일", "") >= keep_from:
            items[seq] = prev

    if not found and errors:
        # 목록을 한 장도 못 읽었으면 기존 데이터를 지우지 않고 상태만 남긴다.
        items = old

    ordered = sorted(items.values(), key=lambda x: int(x["seq"]), reverse=True)
    result = {
        "source": LIST_URL,
        "keywords": KEYWORDS,
        "updated_at": now.isoformat(timespec="seconds"),
        "status": "error" if (errors and not found) else ("partial" if errors else "ok"),
        "errors": errors,
        "new_this_run": new_count,
        "count": len(ordered),
        "items": ordered,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(out)
    log(f"완료 - 상태 {result['status']}, 전체 {len(ordered)}건, 새로 읽은 글 {new_count}건")
    return 1 if result["status"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
