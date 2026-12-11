"""Public PubMed metadata for a daily cosmetic dermatology reading list."""

import json
import os
import re
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from scripts.clinical_translation import translate_item


EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
LASER = "레이저 치료"
AESTHETIC = "미용 시술"
LOOKBACK_DAYS = 548
LASER_GROUP = "레이저·IPL"
FILLER_GROUP = "필러·콜라겐 자극제"
TOXIN_GROUP = "보툴리눔 톡신"
ENERGY_GROUP = "고주파·집속초음파"
PEEL_GROUP = "박피·마이크로니들링"
GROUP_LIMITS = {LASER_GROUP: 12, FILLER_GROUP: 9, TOXIN_GROUP: 9, ENERGY_GROUP: 10, PEEL_GROUP: 10}
SYNTHESIS_TYPES = {"Systematic Review", "Meta-Analysis", "Practice Guideline", "Guideline", "Consensus Development Conference"}
TRIAL_TYPES = {"Clinical Trial", "Randomized Controlled Trial", "Controlled Clinical Trial"}
NONCLINICAL = re.compile(
    r"\bin vitro\b|\bex vivo\b|\bpreclinical\b|\bcadaver(?:ic|s)?\b|\bmurine\b|\bmice\b|"
    r"\b(?:rat|mouse|porcine) (?:skin|model)\b|\bsimulated.use\b|\bfibroadenoma\b|"
    r"\b(?:uterine|submucosal) fibroid|\bscar pregnancy\b|chorionic gonadotropin|"
    r"\b(?:tachycardia|arrhythmia)\b", re.I,
)
SKIN_TERMS = (
    "melasma", "rosacea", "scar*", "photoaging", "photoageing", "rejuvenation",
    "hyperpigmentation", "lentigin*", "port-wine", "facial erythema", "wrinkl*",
    "rhytid*", "cutaneous aging", "aesthetic dermatology", "skin tightening",
    "striae", "tattoo removal", "hair removal", "enlarged facial pores", "keloid*",
    "acne vulgaris", "skin of color", "skin of colour", "facial photodamage", "skin laxity",
)
PROCEDURES = {
    LASER_GROUP: ("laser*", "intense pulsed light", "intense pulse light", "IPL"),
    FILLER_GROUP: ("dermal filler*", "hyaluronic acid filler*", "injectable filler*", "soft tissue filler*",
                   "soft-tissue filler*", "poly-L-lactic acid", "poly-D,L-lactic acid", "calcium hydroxylapatite"),
    TOXIN_GROUP: ("botulinum toxin*", "onabotulinumtoxinA", "abobotulinumtoxinA", "incobotulinumtoxinA",
                  "prabotulinumtoxinA", "daxibotulinumtoxinA", "letibotulinumtoxinA"),
    ENERGY_GROUP: ("radiofrequency", "radio-frequency", "microfocused ultrasound", "micro-focused ultrasound",
                   "focused ultrasound", "HIFU", "MFU-V"),
    PEEL_GROUP: ("microneedling", "micro-needling", "percutaneous collagen induction", "chemical peel*",
                 "trichloroacetic acid", "glycolic acid peel*", "salicylic acid peel*"),
}
FACE_TERMS = ("aesthetic*", "cosmetic*", "midface augmentation", "facial contour*", "facial volum*",
              "facial aging", "facial ageing", "nasolabial fold*", "periorbital wrinkle*", "glabellar*",
              "crow's feet", "lateral canthal line*", "forehead line*", "upper facial line*", "lip augmentation",
              "temple hollow*", "tear trough*", "masseter hypertrophy", "jawline", "infraorbital hollow*")
EXCLUSIONS = (
    'NOT ("Retracted Publication"[pt] OR "Retraction of Publication"[pt] OR '
    '"Expression of Concern"[pt] OR "Published Erratum"[pt] OR "Editorial"[pt] OR '
    '"Comment"[pt] OR (animals[mh] NOT humans[mh]))'
)
INDICATIONS = (
    (r"acne scar|acne.{0,18}scarr|post[- ]?acne", "여드름 흉터"),
    (r"atrophic scar", "위축성 흉터"),
    (r"hypertrophic scar", "비후성 흉터"),
    (r"scar|keloid", "흉터"),
    (r"melasma", "기미"),
    (r"rosacea", "주사"),
    (r"(?:facial|enlarged) pores", "모공"),
    (r"port.wine", "화염상모반"),
    (r"lentig", "흑자"),
    (r"hyperpigment", "과색소침착"),
    (r"skin laxity|skin tightening|facial laxity", "피부 탄력"),
    (r"wrinkl|rhytid|glabellar line", "주름"),
    (r"photoag|rejuvenat", "피부 노화"),
    (r"striae", "튼살"),
    (r"hair removal", "제모"),
    (r"tattoo removal", "문신 제거"),
    (r"nasolabial", "팔자주름 부위"),
    (r"periorbital|periocular", "눈 주위"),
)
MODALITIES = (
    (r"picosecond", "피코초 레이저"),
    (r"pulsed.dye", "펄스색소레이저"),
    (r"carbon dioxide|co\s*[₂2]", "이산화탄소 레이저"),
    (r"thulium", "툴륨 레이저"),
    (r"erbium|er:yag", "어븀 레이저"),
    (r"fractional laser", "프랙셔널 레이저"),
    (r"intense pulsed light", "광선 치료(IPL)"),
    (r"botulinum", "보툴리눔 톡신"),
    (r"radiofrequency", "고주파 시술"),
    (r"microneedl|micro.needl", "마이크로니들링"),
    (r"ultrasound", "초음파"),
    (r"filler", "필러"),
    (r"chemical peel", "화학 박피"),
    (r"poly.l.lactic", "폴리엘락틱산"),
    (r"calcium hydroxylapatite", "칼슘 하이드록실아파타이트"),
    (r"laser", "레이저"),
)
STUDY_TYPES = (
    ("Clinical Trial Protocol", r"\b(?:study|trial|review) protocol\b|\bprotocol for (?:a|an|the)\b", "연구계획서"),
    ("Meta-Analysis", r"meta.analys", "메타분석"),
    ("Systematic Review", r"systematic review", "체계적 문헌고찰"),
    ("Practice Guideline", r"practice guideline", "진료지침"),
    ("Guideline", r"\bguidelines?\b", "가이드라인"),
    ("Randomized Controlled Trial", r"\brandomi[sz]ed\b", "무작위 연구"),
    ("Clinical Trial", r"clinical trial", "임상시험"),
    ("Observational Study", r"observational study|cohort study|retrospective (?:study|analysis)", "관찰연구"),
    ("Case Reports", r"\bcase report\b|\bcase series\b", "증례 보고"),
    ("Review", r"\breview\b", "문헌고찰"),
)
READING_NOTES = {
    "연구계획서": "연구팀이 계획한 대상과 평가 지표, 향후 결과를 확인할 수 있는 연구 등록 정보를 살펴보세요.",
    "메타분석": "포함된 연구의 수와 대상, 연구 간 차이, 효과 추정치의 신뢰구간을 확인해 보세요.",
    "체계적 문헌고찰": "연구를 고른 기준과 근거의 질, 저자가 밝힌 한계를 함께 읽어 보세요.",
    "진료지침": "권고 대상, 근거의 확실성, 권고 강도를 원문에서 확인해 보세요.",
    "가이드라인": "권고가 적용되는 대상과 상황, 권고를 뒷받침하는 자료를 확인해 보세요.",
    "무작위 연구": "비교군과 평가 시점, 이상반응을 어떻게 기록했는지 살펴보세요.",
    "임상시험": "참여자 선정 기준과 주요 평가 지표, 추적 기간을 살펴보세요.",
    "관찰연구": "대상자 선정 과정과 비교군의 특성, 교란 요인에 대한 보정을 살펴보세요.",
    "증례 보고": "환자의 배경과 경과, 다른 환자에게 적용할 때의 한계를 살펴보세요.",
    "문헌고찰": "검토한 연구의 범위와 각 결론의 근거가 되는 원 연구를 확인해 보세요.",
}
ENROLLMENT = re.compile(
    r"(?:(?:a total of|overall,|in total,)\s+)?"
    r"([1-9]\d{0,5}|[1-9]\d{0,2}(?:,\d{3}){1,2})\s+(?:patients|participants)\s+were\s+"
    r"(enrolled|enroled|recruited|randomized|randomised)"
    r"(?:\s+(?:in|into|for)\s+(?:this|the|our)\s+(?:study|trial)|"
    r"\s+(?:to|into)\s+(?:two|three|four|2|3|4)\s+(?:arms|groups))?[.]?",
    re.IGNORECASE,
)


def _enrollment(article: ET.Element, study_type: str) -> str:
    if study_type in {"메타분석", "체계적 문헌고찰", "문헌고찰", "가이드라인", "진료지침", "연구계획서", "증례 보고"}:
        return ""
    counts: set[tuple[int, str]] = set()
    for part in article.findall("Abstract/AbstractText"):
        if part.get("NlmCategory") in {"BACKGROUND", "CONCLUSIONS", "OBJECTIVE"}:
            continue
        sentences = re.split(r"(?<=[.!?])\s+", " ".join("".join(part.itertext()).split()))
        for i, sentence in enumerate(sentences):
            match = ENROLLMENT.fullmatch(sentence)
            if not match:
                continue
            # A count following a description of a subgroup can be local to it.
            if i and re.search(r"\b(?:subgroups?|arms?|controls?|subsets?|cohorts?)\b", sentences[i-1], re.I):
                continue
            verb = "무작위 배정" if match[2].casefold().startswith("random") else "등록"
            counts.add((int(match[1].replace(",", "")), verb))
    if len(counts) != 1:
        return ""
    number, verb = counts.pop()
    return f"초록에 보고된 {verb} 인원은 {number:,}명입니다. "


def _request(endpoint: str, **params: str) -> bytes:
    params.update(db="pubmed", tool="onul_clinic_reading")
    request = Request(EUTILS + endpoint + "?" + urlencode(params),
                      headers={"User-Agent": "OnulClinicReading/1.0"})
    # NCBI permits three unkeyed requests per second.
    time.sleep(0.36)
    for attempt in range(3):
        try:
            with urlopen(request, timeout=20) as response:
                return response.read()
        except (URLError, TimeoutError) as exc:
            if isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 2:
                raise
            retry_after = exc.headers.get("Retry-After", "") if isinstance(exc, HTTPError) else ""
            time.sleep(min(60, int(retry_after)) if retry_after.isdigit() else 2 ** (attempt + 1))
    raise RuntimeError("PubMed request failed")


def _title_terms(terms: tuple[str, ...]) -> str:
    return "(" + " OR ".join(f'"{term}"[ti]' for term in terms) + ")"


def _search_ids(group: str, as_of: date) -> list[str]:
    targets = SKIN_TERMS + FACE_TERMS
    # Restrict both the intervention and the indication to titles to avoid papers
    # that mention a cosmetic procedure only in their background or references.
    query = f"{_title_terms(PROCEDURES[group])} AND {_title_terms(targets)} AND hasabstract {EXCLUSIONS}"
    filtered = " OR ".join(f'"{kind}"[pt]' for kind in sorted(SYNTHESIS_TYPES))
    evidence_query = f'{query} AND ({filtered} OR "systematic review"[ti] OR "meta-analysis"[ti] OR "consensus"[ti])'
    ids = {}
    for search, limit in ((query, 36), (evidence_query, 12)):
        result = json.loads(_request(
            "esearch.fcgi", term=search, sort="pub date", retmode="json", retmax=str(limit),
            datetype="pdat", mindate=(as_of - timedelta(days=LOOKBACK_DAYS)).strftime("%Y/%m/%d"),
            maxdate=as_of.strftime("%Y/%m/%d"),
        ))["esearchresult"]
        if result.get("errorlist", {}).get("fieldsnotfound"):
            raise ValueError("PubMed rejected a search field")
        ids.update(dict.fromkeys(result["idlist"]))
    return list(ids)


def _date_field(node: ET.Element | None) -> str:
    if node is None:
        return ""
    year = node.findtext("Year") or ""
    if not re.fullmatch(r"\d{4}", year):
        match = re.match(r"\d{4}", node.findtext("MedlineDate") or "")
        return match.group() if match else ""
    month = node.findtext("Month", "")
    if not month.isdigit():
        months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
        key = month[:3].lower()
        if key not in months:
            return year
        month = str(months.index(key) + 1)
    if not 1 <= int(month) <= 12:
        return year
    prefix = f"{year}-{int(month):02d}"
    day = node.findtext("Day", "")
    if day.isdigit():
        try:
            return date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass
    return prefix


def _article(xml: ET.Element, topic: str, as_of: date) -> dict[str, str] | None:
    citation = xml.find("MedlineCitation")
    if citation is None:
        return None
    pmid = citation.findtext("PMID", "")
    article = citation.find("Article")
    if article is None or not pmid.isdigit():
        return None
    heading = article.find("ArticleTitle")
    if heading is None:
        return None
    title = " ".join("".join(heading.itertext()).split())
    lowered = title.casefold()
    if not title or NONCLINICAL.search(title):
        return None
    abstract = " ".join("".join(part.itertext()) for part in article.findall("Abstract/AbstractText")).strip()
    if not abstract or re.search(r"\[(?:\.{3}|…)\][.\s]*$", abstract):
        return None
    pubtypes = {node.text for node in article.findall("PublicationTypeList/PublicationType")}
    if pubtypes.intersection({"Retracted Publication", "Retraction of Publication", "Expression of Concern",
                              "Published Erratum", "Editorial", "Comment"}):
        return None
    if any(link.get("RefType") in {"RetractionIn", "ExpressionOfConcernIn"}
           for link in citation.findall("CommentsCorrectionsList/CommentsCorrections")):
        return None
    # Prefer the first online publication over the potentially later print issue.
    published = _date_field(article.find("ArticleDate[@DateType='Electronic']"))
    if not published:
        published = _date_field(xml.find("PubmedData/History/PubMedPubDate[@PubStatus='epublish']"))
    if not published:
        published = _date_field(article.find("Journal/JournalIssue/PubDate"))
    if not published or published > as_of.isoformat():
        return None
    cutoff = (as_of - timedelta(days=LOOKBACK_DAYS)).isoformat()
    if published < cutoff[:len(published)]:
        return None
    indication = next((label for pattern, label in INDICATIONS if re.search(pattern, lowered)), "")
    modality = next((label for pattern, label in MODALITIES if re.search(pattern, lowered)), topic)
    label = " · ".join(filter(None, (indication, modality)))
    study_type = next((label for pubtype, pattern, label in STUDY_TYPES
                       if pubtype in pubtypes or re.search(pattern, lowered)), "학술논문")
    prompt = READING_NOTES.get(study_type, "원문에서 연구 설계와 대상, 평가 지표와 한계를 살펴보세요.")
    return {
        "id": pmid,
        "title": title,
        "title_ko": label,
        "topic": topic,
        "study_type": study_type,
        "journal": article.findtext("Journal/ISOAbbreviation") or article.findtext("Journal/Title", ""),
        "published": published,
        "url": f"{EUTILS}efetch.fcgi?db=pubmed&id={pmid}&rettype=abstract&retmode=text",
        "reading_note": _enrollment(article, study_type) + prompt,
    }


def _strength(xml, title):
    types = {node.text for node in xml.findall("MedlineCitation/Article/PublicationTypeList/PublicationType")}
    if re.search(r"\b(?:study|trial|review) protocol\b|\bprotocol for (?:a|an|the)\b", title, re.I):
        return "other"
    if types & SYNTHESIS_TYPES or re.search(r"systematic review|meta.analysis|consensus|practice guideline", title, re.I):
        return "synthesis"
    if types & TRIAL_TYPES or re.search(r"randomi[sz]ed|split.face|controlled trial", title, re.I):
        return "trial"
    return "other"


def _selected(papers, strengths):
    # Within each procedure, include recent syntheses and comparative trials before
    # filling with the latest eligible studies. An empty group never creates duplicates.
    ordered = sorted(papers, key=lambda p: (p["published"], int(p["id"])), reverse=True)
    picked = set()
    for group, limit in GROUP_LIMITS.items():
        related = [p for p in ordered if p["procedure_group"] == group]
        if group == TOXIN_GROUP:
            # Prefer outcome studies over equipment comparisons and technique overviews.
            related.sort(key=lambda p: bool(re.search(
                r"\bsyringes?\b|\binjection (?:techn[iq]\w*|protocols?|strategies)\b|standardized injections",
                p["title"], re.I)))
        preferred = []
        trial_slots = 3 if group in (ENERGY_GROUP, PEEL_GROUP) else 2
        for kind, count in (("synthesis", 2), ("trial", trial_slots)):
            preferred.extend([p for p in related if strengths[p["id"]] == kind][:count])
        # Scar papers and needling studies are more numerous than vascular-laser
        # studies and peels. Keep these complementary indications represented.
        if group == LASER_GROUP:
            for pattern in (r"rosacea|port.wine|facial erythema", r"melasma|lentigi|hyperpigment", r"intense pulsed light|\bIPL\b"):
                preferred.extend([p for p in related if re.search(pattern, p["title"], re.I)][:1])
        if group == PEEL_GROUP:
            preferred.extend([p for p in related if re.search(r"peel|trichloroacetic", p["title"], re.I)][:2])
        for paper in (preferred + related):
            if paper["id"] not in picked:
                picked.add(paper["id"])
                limit -= 1
                if limit == 0:
                    break
    return [p for p in ordered if p["id"] in picked]


def fetch_articles(as_of: date, previous_articles=()) -> list[dict]:
    """Build a balanced clinical reference shelf from independently searched procedures."""
    groups = {}
    for group in PROCEDURES:
        for pmid in _search_ids(group, as_of):
            groups.setdefault(pmid, group)
    if not groups:
        raise ValueError("PubMed returned no matching records")
    records = []
    ids = list(groups)
    for start in range(0, len(ids), 80):
        root = ET.fromstring(_request("efetch.fcgi", id=",".join(ids[start:start + 80]), retmode="xml"))
        records.extend(root.findall("PubmedArticle"))
    notes_file = Path(__file__).with_name("clinical_notes.json")
    notes = json.loads(notes_file.read_text(encoding="utf-8"))
    papers = []
    abstracts = {}
    strengths = {}
    for xml in records:
        group = groups.get(xml.findtext("MedlineCitation/PMID", ""))
        if group:
            topic = LASER if group == LASER_GROUP else AESTHETIC
            item = _article(xml, topic, as_of)
            if item:
                item["procedure_group"] = group
                strengths[item["id"]] = _strength(xml, item["title"])
                note = notes.get(item["id"])
                if note:
                    item.update(note)
                    item["title_type"] = "편집 제목"
                else:
                    item["title_type"] = "주제어"
                    abstracts[item["id"]] = xml
                item["note_type"] = "초록 요약" if note else "읽을 때 확인할 점"
                papers.append(item)
    if not papers:
        raise ValueError("No eligible dated PubMed records")
    edition = _selected(papers, strengths)
    previous = {p["id"]: p for p in previous_articles}
    # Resolve cached translations first. Bound work on previously unseen papers so
    # one large batch cannot consume the whole daily publication job.
    enabled = os.getenv("ONUL_TRANSLATE") == "1"
    remaining = 6
    deadline = time.monotonic() + 300
    for item in edition:
        pmid = item["id"]
        if pmid in abstracts:
            translate_item(item, abstracts[pmid], previous.get(pmid), enabled=False)
            if enabled and not item.get("translation_checked") and remaining and time.monotonic() < deadline:
                translate_item(item, abstracts[pmid], previous.get(pmid), enabled=True)
                remaining -= 1
    return edition
