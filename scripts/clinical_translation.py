"""Local English→Korean translation for short, attributed clinical reading excerpts.

Tencent Hy-MT2-1.8B, official Q4_K_M release, Apache License 2.0.
https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF
"""

import hashlib
import json
import logging
import re
import tempfile
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


REVISION = "6c541cd9ceb0f6ae60efb2c29fb597a498203db1"
WEIGHT = "Hy-MT2-1.8B-Q4_K_M.gguf"
BASE = f"https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/resolve/{REVISION}/"
SHA256 = "dc5f44fcf1fa496ee7ad725982c0c8c553a4de00259b53af84c4b89fb0c06699"
MODEL_DIR = Path.home() / ".cache" / "onul-clinic" / REVISION
NOTE_TYPE = "초록 발췌 · 자동번역"
FIELDS = ("title_ko", "title_type", "reading_note", "note_type", "evidence", "translation_key", "translation_checked")
GLOSSARY = {
    "melasma": "기미", "photoaging": "광노화", "wrinkle": "주름", "rosacea": "주사",
    "nasolabial fold": "팔자주름", "skin laxity": "피부 이완", "midface": "중안면",
    "nasolabial fold augmentation": "팔자주름 부위 볼륨 보충", "midface augmentation": "중안면 볼륨 보충",
    "radiofrequency": "고주파", "microneedling": "마이크로니들링", "fractional": "프랙셔널",
    "atrophic": "위축성", "hypertrophic": "비후성", "keloid": "켈로이드",
    "intense pulsed light": "고강도 펄스광", "picosecond": "피코초",
    "split-face": "안면 좌우 비교", "diffractive": "회절", "flat optic": "평면 광학계",
    "post-inflammatory hyperpigmentation": "염증 후 과색소침착",
    "single-arm": "단일군", "prospective": "전향적", "retrospective": "후향적",
    "multicenter": "다기관", "postmarket": "시판 후", "randomized": "무작위 배정",
    "placebo": "위약", "adverse events": "이상반응", "significant": "통계적으로 유의한",
    "significantly": "통계적으로 유의하게", "noninferiority": "비열등성", "nonablative": "비박피성",
    "hyaluronic acid": "히알루론산", "poly-l-lactic acid": "폴리엘락틱산", "biostimulator": "생체 자극제",
}
CORE_TERMS = {"photoaging": "광노화", "melasma": "기미|멜라스마", "rosacea": "주사",
              "picosecond": "피코", "microneedling": "니들|침",
              "diffractive": "회절", "nasolabial fold": "팔자|비순", "randomized": "무작위",
              "noninferiority": "비열등", "placebo": "위약|플라세보"}


def prepare_model():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    path = MODEL_DIR / WEIGHT
    if path.exists():
        with path.open("rb") as cached:
            if hashlib.file_digest(cached, "sha256").hexdigest() == SHA256:
                return path
    request = Request(BASE + WEIGHT, headers={"User-Agent": "OnulClinicReading/1.0"})
    with tempfile.NamedTemporaryFile(dir=MODEL_DIR, delete=False) as temp:
        staged = Path(temp.name)
    try:
        with urlopen(request, timeout=45) as response, staged.open("wb") as output:
            while chunk := response.read(2 * 1024 * 1024):
                output.write(chunk)
        with staged.open("rb") as new:
            if hashlib.file_digest(new, "sha256").hexdigest() != SHA256:
                raise ValueError("Unexpected checksum for Hy-MT2 weights")
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)
    return path


class KoreanTranslator:
    def __init__(self):
        from llama_cpp import Llama

        self.model = Llama(model_path=str(prepare_model()), n_ctx=768, n_threads=3,
                           n_batch=128, n_gpu_layers=0, verbose=False)

    def translate(self, english):
        lowered = english.casefold()
        matched = [en for en in GLOSSARY if en in lowered]
        terms = [f"{en} translates to {GLOSSARY[en]}." for en in matched
                 if not any(en != other and en in other for other in matched)]
        glossary = ("Reference the following translations:\n" + "\n".join(terms) + "\n\n") if terms else ""
        prompt = glossary + "Translate the following medical research text into Korean. Output only the translation:\n\n" + english
        # Only program-supplied role markers are recognized as special tokens.
        tokens = self.model.tokenize("<｜hy_User｜>".encode(), add_bos=True, special=True)
        tokens += self.model.tokenize(prompt.encode(), add_bos=False, special=False)
        tokens += self.model.tokenize("<｜hy_Assistant｜>".encode(), add_bos=False, special=True)
        if len(tokens) > 550:
            return ""
        response = self.model(tokens, max_tokens=180, temperature=0, seed=27)
        choice = response["choices"][0]
        return choice["text"].strip() if choice["finish_reason"] == "stop" else ""


@lru_cache(maxsize=1)
def get_translator():
    try:
        return KoreanTranslator()
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        logging.warning("Korean model unavailable: %s", error)
        return None


def numbers(text):
    normalized = unicodedata.normalize("NFKC", text).replace("−", "-")
    normalized = re.sub(r"(?<=\d),(?=\d{3}\b)", "", normalized)
    normalized = re.sub(r"\s*(?:percent(?:age)?|퍼센트|%)", "%", normalized, flags=re.I)
    return re.findall(r"[+-]?\d+(?:\.\d+)?%?", normalized)


def acceptable(source, translated):
    if not translated or len(re.findall("[가-힣]", translated)) < 4:
        return False
    if numbers(source) != numbers(translated):
        return False
    if re.search(r"(?:주름|흉터|통증)\s*(?:증진|향상)을 위한", translated):
        return False
    for term, equivalents in CORE_TERMS.items():
        if term in source.casefold() and not re.search(equivalents, translated):
            return False
    # Preserve inequalities on measured values, such as P < .05 or a score ≥ 2.
    comparisons = r"(?:[<>]=?|[≤≥])\s*\.?\d+(?:\.\d+)?"
    def comparison_values(text):
        return [v.replace(" ", "").replace("≤", "<=").replace("≥", ">=")
                for v in re.findall(comparisons, " ".join(text.split()))]

    if comparison_values(source) != comparison_values(translated):
        return False
    if re.search(r"\b(?:no|not|without|neither|failed to|lack(?:ed|ing)?)\b", source, re.I):
        if not re.search(r"없|않|못|아닌|아니|실패|부재|없이", translated):
            return False
    elif re.search(r"지 않|전혀 없|보고되지 않", translated):
        return False
    if re.search(r"\b(?:might|may|possibly|potentially|preliminary)\b", source, re.I):
        if not re.search(r"수 있|가능|시사|경향|추정|잠재|예비|탐색|초기", translated):
            return False
    for english, korean in [(r"\b(?:decreas|reduc|lower)", "감소|줄|낮|떨어|완화|개선|적었|작았"),
                             (r"\b(?:increas|higher)", "증가|높|늘|상승|향상|커졌|많았")]:
        if re.search(english, source, re.I) and not re.search(korean, translated):
            return False
    return not re.search(r"(.{5,})\1\1|<unk>", translated, re.I)


STUDY = re.compile(r"\b(?:patients?|participants?|adults?|women|men|subjects?)\b", re.I)
RESULT = re.compile(r"\b(?:improved|decreased|reduced|increased|greater|lower|higher|difference|"
                    r"reduction|adverse events?|significant|similar|favou?red|response rate|associated)\b", re.I)
LIMIT = re.compile(r"\b(?:limitations?|larger|further|small sample|single.center|control group|"
                   r"limited by|short follow.up|uncontrolled|underpowered)\b", re.I)
PROCEDURAL = re.compile(r"\b(?:inject(?:ed|ion)|dose|dosage|administered|protocol involves|fluence|"
                        r"incubat|intravenous|intramuscular|apply|applied|μg|mg|cultured)\b", re.I)


def excerpts(xml):
    """Prioritize a measured result; add population or limitation when concise."""
    sections = []
    for node in xml.findall("MedlineCitation/Article/Abstract/AbstractText"):
        label = (node.get("Label") or node.get("NlmCategory") or "").upper()
        if label in {"INTRODUCTION", "BACKGROUND", "PURPOSE", "OBJECTIVE", "OBJECTIVES"}:
            continue
        text = " ".join("".join(node.itertext()).split())
        for sentence in re.split(r"(?<!\bvs\.)(?<!\bi\.e\.)(?<!\be\.g\.)(?<!\bal\.)(?<=[.!?])\s+(?=[A-Z0-9])", text):
            sentence = sentence.strip(" ;")
            size = len(sentence.split())
            if not 4 <= size <= 25 or PROCEDURAL.search(sentence) or len(sentence) > 220:
                continue
            if re.search(r"\b(?:this|our) study (?:aims?|sought)\b|clinicaltrials\.gov|©", sentence, re.I):
                continue
            if "LIMITATION" in label or LIMIT.search(sentence) and label in {"CONCLUSIONS", "CONCLUSION", ""}:
                kind = "한계"
            elif label in {"RESULTS", "FINDINGS", "MAIN RESULTS"} and (RESULT.search(sentence) or re.search(r"\d", sentence)):
                kind = "연구 결과"
            elif label in {"METHODS", "PARTICIPANTS", "MATERIALS AND METHODS", "", "METHOD"} and STUDY.search(sentence) and re.search(r"\d", sentence):
                kind = "연구 대상"
            elif label in {"CONCLUSION", "CONCLUSIONS", "", "RESULTS"} and RESULT.search(sentence):
                kind = "연구 결과"
            else:
                continue
            sections.append((kind, sentence))
    # Keep excerpts brief even when the source abstract is openly accessible.
    result = []
    remaining = 25
    for desired in ["연구 결과", "한계", "연구 대상"]:
        options = [s for k, s in sections if k == desired and len(s.split()) <= remaining]
        if options:
            # Prefer a measured finding to a demographic sentence in Results.
            # Concise statements also leave room for limitations or participation.
            pick = max(options, key=lambda s: (bool(RESULT.search(s)) if desired == "연구 결과" else True,
                                               bool(re.search(r"\d", s)), -len(s.split())))
            result.append((desired, pick))
            remaining -= len(pick.split())
    return result


def translate_item(item, xml, previous=None, *, enabled=False, translator=None):
    selected = excerpts(xml)
    source = json.dumps([REVISION, 3, item["title"], selected], ensure_ascii=False)
    key = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if previous and previous.get("translation_key") == key:
        item.update({f: previous[f] for f in FIELDS if f in previous})
        if item.get("translation_checked"):
            return
    if not enabled:
        return
    try:
        engine = translator if translator is not None else get_translator()
        if engine is None:
            return
        headline = engine.translate(item["title"])
        if acceptable(item["title"], headline):
            item.update(title_ko=headline, title_type="자동번역", translation_key=key)
        evidence = []
        for label, sentence in selected:
            translated = engine.translate(sentence)
            if acceptable(sentence, translated):
                evidence.append({"label": label, "text": translated})
        if evidence:
            item.update(evidence=evidence, reading_note=" ".join(e["text"] for e in evidence),
                        note_type=NOTE_TYPE, translation_key=key)
        # Rejected text stays withheld until the source or validation rules change.
        # Model loading or inference failures leave this flag unset for the next run.
        item.update(translation_key=key, translation_checked=True)
    except (OSError, ValueError, RuntimeError) as error:
        logging.warning("Korean translation unavailable for PMID %s: %s", item["id"], error)


def smoke_test():
    # Newly arriving papers use this same path. This sample is independent of
    # the launch set of manually summarized PMIDs and needs no NCBI connection.
    xml = ET.fromstring("""<PubmedArticle><MedlineCitation><Article><Abstract>
        <AbstractText Label="METHODS">A total of 62 patients were enrolled.</AbstractText>
        <AbstractText Label="RESULTS">No serious adverse events were reported.</AbstractText>
        </Abstract></Article></MedlineCitation></PubmedArticle>""")
    item = {"id": "smoke-test", "title": "Laser treatment for acne scars",
            "title_ko": "여드름 흉터 · 레이저", "reading_note": "", "note_type": ""}
    translate_item(item, xml, enabled=True)
    if item.get("title_type") != "자동번역" or len(item.get("evidence", [])) != 2:
        raise RuntimeError("English to Korean title and abstract smoke test failed")
    print(json.dumps({"title_ko": item["title_ko"], "evidence": item["evidence"]}, ensure_ascii=False))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--smoke-test", action="store_true", required=True)
    parser.parse_args()
    smoke_test()
