import unittest
from datetime import date, timedelta
from unittest.mock import patch
from xml.etree import ElementTree as ET

from scripts import clinical
from scripts.health import get_tips


def record(pmid="123", title="Fractional laser for acne scars"):
    root = ET.fromstring("""
        <PubmedArticle><MedlineCitation><PMID/><Article>
          <ArticleTitle/><Journal><ISOAbbreviation>Test J</ISOAbbreviation>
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
        with patch.object(clinical, "_search_ids", side_effect=[["51", "52"], ["52", "53"]]), \
             patch.object(clinical, "_request", return_value=ET.tostring(bundle)):
            items = clinical.fetch_articles(date(2026, 12, 11))
        self.assertEqual([i["id"] for i in items], ["53", "52", "51"])
        self.assertTrue(all(i["note_type"] == "읽을 때 확인할 점" for i in items))
        with patch.object(clinical, "_search_ids", return_value=[]), self.assertRaises(ValueError):
            clinical.fetch_articles(date(2026, 12, 11))

    def test_health_tips_rotate_and_link_to_public_sources(self):
        today = date(2026, 12, 11)
        tips = get_tips(today)
        self.assertEqual(tips[1:], get_tips(today + timedelta(days=1))[:-1])
        self.assertEqual(tips, get_tips(today + timedelta(days=len(tips))))
        self.assertEqual(len(tips), len({t["id"] for t in tips}))
        self.assertTrue(all(t["url"].startswith("https://") for t in tips))


if __name__ == "__main__":
    unittest.main()
