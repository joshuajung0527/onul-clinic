import unittest
from datetime import date, timedelta
import os
from unittest.mock import patch
from xml.etree import ElementTree as ET

from scripts import clinical
from scripts.health import get_tips


def record(pmid="123", title="Fractional laser for acne scars"):
    root = ET.fromstring("""
        <PubmedArticle><MedlineCitation><PMID/><Article>
          <ArticleTitle/><Abstract><AbstractText>We compared patient outcomes.</AbstractText></Abstract>
          <Journal><ISOAbbreviation>Test J</ISOAbbreviation>
          <JournalIssue><PubDate><Year>2027</Year><Month>Jan</Month></PubDate></JournalIssue>
          </Journal><ArticleDate DateType="Electronic"><Year>2026</Year><Month>11</Month>
          <Day>23</Day></ArticleDate></Article></MedlineCitation></PubmedArticle>
    """)
    root.find("MedlineCitation/PMID").text = pmid
    root.find("MedlineCitation/Article/ArticleTitle").text = title
    return root


class ClinicalTest(unittest.TestCase):
    def test_publication_date_precision_and_eligibility(self):
        article = record()
        result = clinical._article(article, clinical.LASER, date(2026, 12, 11))
        self.assertEqual(result["published"], "2026-11-23")
        self.assertEqual(result["url"], "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
                                       "efetch.fcgi?db=pubmed&id=123&rettype=abstract&retmode=text")
        self.assertEqual(result["title_ko"], "여드름 흉터 · 프랙셔널 레이저")
        self.assertIsNone(clinical._article(article, clinical.LASER, date(2026, 11, 22)))
        parent = article.find("MedlineCitation/Article")
        parent.remove(parent.find("ArticleDate"))
        result = clinical._article(article, clinical.LASER, date(2027, 1, 11))
        self.assertEqual(result["published"], "2027-01")

    def test_original_paper_with_retraction_notice_is_omitted(self):
        article = record()
        citation = article.find("MedlineCitation")
        links = ET.SubElement(citation, "CommentsCorrectionsList")
        ET.SubElement(links, "CommentsCorrections", RefType="RetractionIn")
        self.assertIsNone(clinical._article(article, clinical.LASER, date(2026, 12, 11)))

    def test_protocol_is_distinguished_from_completed_evidence(self):
        article = record(title="Laser for scars: protocol for a systematic review and meta-analysis")
        self.assertEqual(clinical._article(article, clinical.LASER, date(2026, 12, 11))["study_type"], "연구계획서")

    def test_enrollment_keeps_only_clear_whole_study_counts(self):
        cases = {
            "A total of 25 patients were enrolled.": "등록 인원은 25명",
            "Overall, 1,240 participants were randomized into two groups.": "무작위 배정 인원은 1,240명",
            "40 patients were recruited for this study.": "등록 인원은 40명",
            "24 controls were enrolled.": "",
            "27 patients were enrolled in the control group.": "",
            "The subgroup was assessed separately. 18 patients were enrolled.": "",
            "Patients with acne were evaluated. Of these, 17 patients were enrolled.": "",
            "30 patients were enrolled. 28 patients were randomized.": "",
            "24 patients will be enrolled.": "",
        }
        for english, expected in cases.items():
            with self.subTest(english=english):
                article = ET.fromstring("<Article><Abstract><AbstractText/></Abstract></Article>")
                article.find("Abstract/AbstractText").text = english
                result = clinical._enrollment(article, "무작위 연구")
                if expected:
                    self.assertIn(expected, result)
                else:
                    self.assertEqual(result, "")
                self.assertEqual(clinical._enrollment(article, "메타분석"), "")

    def test_feed_order_deduplication_and_failure(self):
        bundle = ET.Element("PubmedArticleSet")
        for pmid in ["53", "52", "51"]:
            bundle.append(record(pmid=pmid))
        groups = {clinical.LASER_GROUP: ["51", "52"], clinical.FILLER_GROUP: ["52", "53"]}
        with patch.object(clinical, "_search_ids", side_effect=lambda group, day: groups.get(group, [])), \
             patch.object(clinical, "_request", return_value=ET.tostring(bundle)):
            items = clinical.fetch_articles(date(2026, 12, 11))
        self.assertEqual([i["id"] for i in items], ["53", "52", "51"])
        self.assertEqual([i["procedure_group"] for i in items], [clinical.FILLER_GROUP, clinical.LASER_GROUP, clinical.LASER_GROUP])
        self.assertTrue(all(i["note_type"] == "읽을 때 확인할 점" for i in items))
        with patch.object(clinical, "_search_ids", return_value=[]), self.assertRaises(ValueError):
            clinical.fetch_articles(date(2026, 12, 11))

    def test_reserves_references_across_procedures_and_designs(self):
        papers, strengths = [], {}
        for offset, group in enumerate(clinical.GROUP_LIMITS):
            for i in range(18):
                pmid = str(offset * 100 + i)
                papers.append({"id": pmid, "published": f"2026-10-{i + 1:02}", "procedure_group": group,
                               "title": "Clinical outcomes"})
                strengths[pmid] = "synthesis" if i < 2 else "trial" if i < 5 else "other"
        chosen = clinical._selected(papers, strengths)
        self.assertEqual(len(chosen), 50)
        for group, limit in clinical.GROUP_LIMITS.items():
            relevant = [p for p in chosen if p["procedure_group"] == group]
            self.assertEqual(len(relevant), limit)
            self.assertEqual(sum(strengths[p["id"]] == "synthesis" for p in relevant), 2)
            self.assertGreaterEqual(sum(strengths[p["id"]] == "trial" for p in relevant), 2)

    def test_skips_nonclinical_articles_and_truncated_records(self):
        for title in ("Ex Vivo Study of Lasers for Scars", "Focused Ultrasound for Breast Fibroadenoma with Scar Tissue"):
            self.assertIsNone(clinical._article(record(title=title), clinical.AESTHETIC, date(2026, 12, 11)))
        short = record()
        abstract = short.find("MedlineCitation/Article/Abstract/AbstractText")
        for unavailable in ("", "Dear Editor, laser procedures have been used for scars [...]."):
            abstract.text = unavailable
            self.assertIsNone(clinical._article(short, clinical.LASER, date(2026, 12, 11)))

    def test_new_translation_budget_keeps_cached_papers(self):
        ids = [str(50 + i) for i in range(10)]
        bundle = ET.Element("PubmedArticleSet")
        for pmid in ids:
            bundle.append(record(pmid=pmid))
        previous = [{"id": "50", "title_ko": "기존 번역", "translation_checked": True}]
        called = []
        def translate(item, xml, old, *, enabled):
            if old:
                item.update(old)
            if enabled:
                called.append(item["id"])
        with patch.dict(os.environ, {"ONUL_TRANSLATE": "1"}), \
             patch.object(clinical, "_search_ids", return_value=ids), \
             patch.object(clinical, "_request", return_value=ET.tostring(bundle)), \
             patch.object(clinical, "translate_item", side_effect=translate):
            selected = clinical.fetch_articles(date(2026, 12, 11), previous)
        self.assertEqual(len(called), 6)
        self.assertEqual(next(p["title_ko"] for p in selected if p["id"] == "50"), "기존 번역")

    def test_health_tips_rotate_and_link_to_public_sources(self):
        today = date(2026, 12, 11)
        tips = get_tips(today)
        self.assertEqual(tips[1:], get_tips(today + timedelta(days=1))[:-1])
        self.assertEqual(tips, get_tips(today + timedelta(days=len(tips))))
        self.assertEqual(len(tips), len({t["id"] for t in tips}))
        self.assertTrue(all(t["url"].startswith("https://") for t in tips))


if __name__ == "__main__":
    unittest.main()
