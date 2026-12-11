"""Find short, attributable excerpts in a creator's published Korean source text."""

import json
import logging
import math
import os
import re
import time
import unicodedata
from collections import Counter
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


NOTES = Path(__file__).with_suffix(".json")
CLOCK = re.compile(r"^\s*(?:[▶▷•\-]\s*)?[\[(]?((?:\d{1,2}:)?\d{1,3}:\d{2})[\])]?[\s–:.-]+(.+)$")
FILLER = re.compile(
    r"https?://|^#|@|구독|좋아요|알림\s*설정|방문해|응원|공유\s*부탁|채널명|카카오톡|"
    r"시리즈|인터뷰\s*\d+부|\d+\s*부\s*(?:영상|:)|이전\s*영상|지난\s*영상|관련\s*영상|"
    r"유익한 의학정보|말할 수 없었던|이 영상은 일반적인|진단.{0,3}치료를 대신|저서|"
    r"추천\s*영양제|쇼핑|구매|구입|판매|할인|상담문의|광고|오프닝|클로징|인사말|^인트로$"
)
DECISION = re.compile(r"관찰|분비|작용|측정|비교|감소|증가|영향|연구|근거|정리|흡수|"
                      r"때문|차이|원인|결과|대사|증상|관련|위험|경우|살펴|함께|차지|신호|"
                      r"가정|절대치|역할|운반|요구량|저장|거르|다르|높아|낮아|연결")
ENDING = re.compile(r"(?:다|요|죠|니다)[.!…]?$")
VAGUE_SPEECH = re.compile(r"^어[, ]|뭐만|뭐냐|뭐가|우리 병원|저희 병원|여기 보면|보시다시피|그림을|"
                          r"^(?:(?:그래서|근데|자|실제로)\s*)?(?:이렇게|여기|그게|그거|그 연구|이 비율|"
                          r"이런 분|이러면서|이것도|그다음에 그|그러면서|그 상황|그니까|그냥)|"
                          r"말씀드릴 (?:겁니다|거예요)|말씀드릴까|이야기를 해\s*볼|뭐 여러 가지|"
                          r"앞포 B비|콜레스테스트롤|[?？]")
# An isolated instruction about medication or dosing needs review in its full clinical context.
DIRECT_ADVICE = re.compile(r"(?:약|복용|투약|처방).{0,22}(?:끊|중단|줄이세요|줄여|안\s*먹|먹지\s*마)|"
                           r"(?:\d+\s*(?:mg|mcg|IU|정|알|그램)|고용량).{0,25}(?:드세|드셔|먹어|복용해|복용하)|"
                           r"(?:드세요|드셔야|끊으세요|중단하세요|복용하세요|복용해야)|"
                           r"(?:전혀|절대).{0,5}(?:문제|위험|걱정).{0,10}없|걱정할 필요가 (?:전혀 )?없|"
                           r"부작용의 위험만|약.{0,4}필요가 없|(?:하|먹어|드셔|줄여)야(?:죠|지|\s*합니다|\s*돼요)")
TERM = re.compile(r"스트레스|아미노산|글루타민|영양소|콜레스테롤|혈압|혈당|혈관|위험|검사|단백질|"
                  r"식사|수면|운동|약물|환자|식단|비타민|대사|흡수|결석|장내|에너지|혈액|염증|면역|"
                  r"연구|기능|수치|용량|질환|방광|요도|신호|괄약근|배뇨|결핍|콩팥|간장|신장|"
                  r"근감소|근력|근육|골밀도|인슐린|식이섬유|호르몬|LDL|HDL")
GENERIC = {"위험", "기능", "검사", "수치", "환자", "연구", "질환", "용량"}
PROVIDER_LIMIT = 20
CHANNEL_ONLINE_SECONDS = 240
_provider_remaining = PROVIDER_LIMIT
_provider_lock = Lock()


def load_reviewed_notes():
    return json.loads(NOTES.read_text(encoding="utf-8")) if NOTES.exists() else {}


def _pick(candidates, url, basis, timed=False):
    """Select whole sentences/headings only. Keep source order and a short quotation budget."""
    selected = []
    word_count = 0
    for score, index, point, seconds in sorted(candidates, key=lambda c: (-c[0], c[1])):
        words = re.findall(r"\S+", point)
        if word_count + len(words) > 25 or any(point == row[1] for row in selected):
            continue
        selected.append((index, point, seconds))
        word_count += len(words)
        if len(selected) == 3:
            break
    if not selected:
        return None
    selected.sort()
    result = {"basis": basis, "points": [r[1] for r in selected], "source_url": url}
    if timed:
        result["start_seconds"] = [r[2] for r in selected]
    return result


def _sentences(text):
    return [part.strip() for part in re.split(r"(?<=[.!?…])\s+", text.strip()) if part.strip()]


def _substantive(text):
    return (14 <= len(text) <= 180 and re.search("[가-힣]", text) and ENDING.search(text)
            and not FILLER.search(text) and not DIRECT_ADVICE.search(text)
            and not text.startswith(("[", "(", "▶", "•", "※", "#")))


def description_note(description, title, url):
    chapters, prose = [], []
    for i, line in enumerate(description.splitlines()):
        line = line.strip()
        chapter = CLOCK.match(line)
        if chapter:
            name = chapter[2].strip(" –-")
            if (4 <= len(name) <= 95 and re.search("[가-힣]", name)
                    and not FILLER.search(name) and not DIRECT_ADVICE.search(name)):
                seconds = 0
                for part in chapter[1].split(":"):
                    seconds = seconds * 60 + int(part)
                if name.rstrip("?! .") != title.rstrip("?! ."):
                    chapters.append((len(DECISION.findall(name)), i, name, seconds))
            continue
        if FILLER.search(line) or re.match(r"^[\d*▶▪•#(\[]", line):
            continue
        for text in _sentences(line):
            if _substantive(text) and text.rstrip("?! .") != title.rstrip("?! ."):
                # A bare headline or a question cannot supply the speaker's answer.
                priority = len(DECISION.findall(text))
                if priority:
                    prose.append((priority, len(prose), text, 0))
    if len(chapters) >= 2 and all(a[3] < b[3] for a, b in zip(chapters, chapters[1:])):
        return _pick(chapters, url, "제작자 챕터 발췌", timed=True)
    return _pick(prose, url, "제작자 설명 발췌")


def visible_cues(rows):
    cues = []
    for row in rows:
        lines = [line.strip() for line in row.splitlines() if line.strip()]
        if len(lines) < 2 or not re.fullmatch(r"(?:\d+:)?\d+:\d{2}", lines[0]):
            continue
        seconds = 0
        for part in lines[0].split(":"):
            seconds = seconds * 60 + int(part)
        body = [line for line in lines[1:] if not re.fullmatch(r"(?:\d+\s*(?:시간|분|초)\s*)+", line)]
        if body:
            cues.append((seconds, " ".join(body)))
    return cues


def public_panel_note(page, url, title):
    """Use the same Show transcript control available to a signed-out viewer."""
    response = page.goto(url + "&hl=ko", wait_until="domcontentloaded", timeout=14000)
    if response and response.status in (403, 429):
        raise PermissionError("YouTube restricted transcript access")
    expand = page.locator("#description-inline-expander #expand").first
    expand.click(timeout=5500)
    button = page.get_by_text(re.compile(r"^(?:스크립트 표시|Show transcript)$")).first
    button.click(timeout=3500)
    rows = page.locator("transcript-segment-view-model,ytd-transcript-segment-renderer")
    rows.first.wait_for(state="visible", timeout=6500)
    current = urlsplit(page.url)
    if (current.hostname != "www.youtube.com" or current.path != "/watch"
            or parse_qs(current.query).get("v") != parse_qs(urlsplit(url).query).get("v")):
        return None
    return note_from_cues(visible_cues(rows.all_inner_texts()), url, title)


def _caption_excerpts(cues, url, title=""):
    # Collect complete statements before ranking repeated content words and explanatory detail.
    sentences = []
    parts = []
    start = 0
    oversize = False
    for second, line in cues:
        if not parts:
            start = second
        for piece in _sentences(line):
            parts.append(piece)
            if ENDING.search(piece) or piece.endswith(("?", "!", ".")):
                text = " ".join(parts)
                if not oversize and _substantive(text) and not VAGUE_SPEECH.search(text):
                    sentences.append((start, text))
                parts.clear()
                oversize = False
                start = second
            elif len(" ".join(parts)) > 180:
                parts.clear()
                oversize = True
    # Use distinctive words shared with the published title as an additional relevance signal.
    # The points themselves always come from the transcript.
    focus = set(TERM.findall(title))
    for word in re.findall(r"[가-힣]{3,}|[A-Z]{2,}", title):
        stem = re.sub(r"(?:에서|으로|이란|하면|에는|은|는|이|가|을|를|과|와|의)$", "", word)
        if len(stem) >= 3 and stem not in {"이렇게", "무엇인지", "말씀드릴", "있습니다", "될까요", "다를까"}:
            focus.add(stem)
    terms = [set(TERM.findall(text)) | {t for t in focus if t in text} for _, text in sentences]
    frequency = Counter(term for group in terms for term in group)
    candidates = []
    for index, (second, text) in enumerate(sentences):
        detail = len(DECISION.findall(text))
        if detail and terms[index] - GENERIC and len(text.split()) >= 5:
            repeated = sum(min(2, frequency[t] - 1) for t in terms[index])
            # Prefer concise explanations to long spoken digressions rich in repeated terms.
            words = len(text.split())
            priority = (2 * min(detail, 4) + repeated + 2 * len(focus & terms[index])
                        - max(0, words - 12) * 0.5)
            candidates.append((priority, index, text, second))
    return _pick(candidates, url, "공개 자막 발췌", timed=True)


def _normalized_title(title):
    return " ".join(unicodedata.normalize("NFKC", title).split()).casefold()


def note_from_cues(cues, url, title, source="공개 자막"):
    if not cues:
        return None
    if os.getenv("ONUL_VIDEO_MODEL") == "1":
        try:
            if __package__:
                from .video_summary_model import summarize
            else:
                from video_summary_model import summarize
            note = summarize(cues, title, url, source_label=source)
            if note and note.get("points") and note.get("source_url") == url:
                return note
        except Exception as exc:
            logging.warning("Video summary model unavailable (%s); using source excerpts", type(exc).__name__)
    note = _caption_excerpts(cues, url, title)
    if note and "FreeTranscriptAPI" in source:
        note["basis"] += " · FreeTranscriptAPI"
    return note


def provider_note(video_id, url, title):
    """Fetch only through the documented anonymous tier and share the budget across all channels."""
    global _provider_remaining
    request_url = "https://api.freetranscriptapi.com/v1/transcript?" + urlencode({"video_url": video_id, "lang": "ko"})
    with _provider_lock:
        if _provider_remaining <= 0:
            return None
        _provider_remaining -= 1
        try:
            request = Request(request_url, headers={"User-Agent": "OnulClinic/1.0", "Accept": "application/json"})
            with urlopen(request, timeout=7) as response:
                remaining = response.headers.get("X-RateLimit-Remaining", "")
                if remaining.isdigit():
                    _provider_remaining = min(_provider_remaining, int(remaining))
                data = response.read(2_000_001)
        except HTTPError as error:
            if error.code in (401, 402, 403, 429):
                _provider_remaining = 0
            return None
        except (OSError, HTTPException):
            return None
    if len(data) > 2_000_000:
        return None
    try:
        result = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(result, dict) or result.get("language") != "ko":
        return None
    if not isinstance(result.get("title"), str) or _normalized_title(result["title"]) != _normalized_title(title):
        return None
    if not isinstance(result.get("transcript"), list):
        return None
    cues = []
    for line in result["transcript"]:
        if not isinstance(line, dict) or not isinstance(line.get("text"), str):
            continue
        start = line.get("start")
        if isinstance(start, (float, int)) and math.isfinite(start) and start >= 0:
            cues.append((int(start), " ".join(line["text"].split())))
    return note_from_cues(cues, url, title, "공개 자막 · FreeTranscriptAPI")


def add_notes(rows, reviewed, previous=(), *, fresh=True):
    previous_by_id = {r["id"]: r for r in previous}
    deadline = time.monotonic() + CHANNEL_ONLINE_SECONDS
    today = datetime.now(timezone.utc).date()
    model_enabled = os.getenv("ONUL_VIDEO_MODEL") == "1"
    try:
        from playwright.sync_api import Error as BrowserError, sync_playwright
    except ImportError:
        sync_playwright = None
    read_captions = fresh and bool(sync_playwright)
    page = None
    with ExitStack() as stack:
        for row in rows:
            video_id, url = row["id"], row["url"]
            desc = row.pop("_description", "")
            note = reviewed.get(video_id)
            old_row = previous_by_id.get(video_id, {})
            old = old_row.get("summary") or {}
            last_attempt = old_row.get("model_checked_on")
            if last_attempt:
                row["model_checked_on"] = last_attempt
            try:
                retry_due = today >= date.fromisoformat(last_attempt) + timedelta(days=7)
            except (ValueError, TypeError):
                retry_due = True
            cached_excerpt = old.get("basis", "").startswith("공개 자막 발췌")
            cached_semantic = "자동 요약" in old.get("basis", "")
            if (not note and old.get("points") and (not fresh or cached_semantic
                    or (cached_excerpt and (not model_enabled or not retry_due)))):
                note = old
            online = fresh and time.monotonic() < deadline
            if not note and online and model_enabled:
                row["model_checked_on"] = today.isoformat()
            if not note and read_captions and online:
                try:
                    if page is None:
                        runtime = stack.enter_context(sync_playwright())
                        browser = stack.enter_context(runtime.chromium.launch(channel="chrome", headless=True, timeout=12000))
                        page = browser.new_page(locale="ko-KR")
                    note = public_panel_note(page, url, row["title"])
                except PermissionError:
                    read_captions = False
                except BrowserError:
                    if page is None:
                        logging.warning("Chrome transcript reader is unavailable")
                        read_captions = False
            if not note and online and time.monotonic() < deadline:
                note = provider_note(video_id, url, row["title"])
            if not note and cached_excerpt and old.get("points"):
                note = old
            if not note:
                note = description_note(desc, row["title"], url)
            row["summary"] = note or {"basis": "요약 자료 미확보", "points": [], "source_url": url}
    return rows


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Check automatic notes for one public video without writing files.")
    parser.add_argument("video_id")
    parser.add_argument("title", help="Exact title published by the channel")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w-]{11}", args.video_id, re.ASCII):
        parser.error("expected an 11-character YouTube ID")
    row = {"id": args.video_id, "title": args.title, "url": "https://www.youtube.com/watch?v=" + args.video_id}
    note = add_notes([row], {})[0]["summary"]
    print(json.dumps(note, ensure_ascii=False, indent=2))
    raise SystemExit(0 if note["points"] else 1)
