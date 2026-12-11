from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock
from xml.etree import ElementTree as ET

from scripts import clinical_translation as mt


def fixture():
    item = {"id": "123", "title": "Laser treatment for scars", "title_ko": "흉터 · 레이저",
            "title_type": "주제어", "note_type": "읽을 때 확인할 점", "reading_note": "평가 지표를 확인해 보세요."}
    xml = ET.fromstring("""<PubmedArticle><MedlineCitation><Article><Abstract>
        <AbstractText Label="METHODS">A total of 60 patients were enrolled.</AbstractText>
        <AbstractText Label="RESULTS">No serious adverse events were reported.</AbstractText>
        </Abstract></Article></MedlineCitation></PubmedArticle>""")
    return item, xml


class ClinicalTranslationTest(TestCase):
    def test_validation_requires_hangul_and_preserves_values_negation_and_direction(self):
        self.assertTrue(mt.acceptable("No serious events in 2 patients.", "환자 2명에게 중대한 이상반응은 없었습니다."))
        self.assertFalse(mt.acceptable("No serious events in 2 patients.", "환자 2명에게 중대한 이상반응이 있었습니다."))
        self.assertFalse(mt.acceptable("18.6% decreased", "18.6% 증가했습니다."))
        self.assertFalse(mt.acceptable("18.6% compared with 16.8%.", "16.8%와 18.6%를 비교했습니다."))
        self.assertFalse(mt.acceptable("18.6% improved.", "18.6명이 개선되었습니다."))
        self.assertFalse(mt.acceptable("This improved.", "This improved."))

    def test_extracts_whole_sentences_without_fragmenting_comparisons(self):
        _, xml = fixture()
        node = xml.find(".//AbstractText[@Label='RESULTS']")
        node.text = "Pain was lower (3 vs. 5). No serious adverse events were reported."
        self.assertEqual(mt.excerpts(xml)[0], ("연구 결과", "Pain was lower (3 vs. 5)."))
        self.assertLessEqual(sum(len(s.split()) for _, s in mt.excerpts(xml)), 25)

    def test_annotates_source_translation_and_reuses_only_matching_cached_evidence(self):
        item, xml = fixture()
        engine = Mock()
        engine.translate.side_effect = ["흉터 레이저 치료", "중대한 이상반응은 없었습니다.", "환자 60명이 등록되었습니다."]
        mt.translate_item(item, xml, enabled=True, translator=engine)
        self.assertEqual(item["note_type"], mt.NOTE_TYPE)
        self.assertEqual(item["evidence"][0]["label"], "연구 결과")
        cached = deepcopy(item)
        fresh, _ = fixture()
        engine.reset_mock()
        mt.translate_item(fresh, xml, previous=cached, enabled=True, translator=engine)
        engine.translate.assert_not_called()
        self.assertEqual(fresh["reading_note"], cached["reading_note"])
        fresh, _ = fixture()
        fresh["title"] = "Different source paper"
        mt.translate_item(fresh, xml, previous=cached, enabled=False)
        self.assertNotIn("evidence", fresh)

    def test_rejected_translation_retains_korean_local_fallback(self):
        item, xml = fixture()
        engine = Mock()
        engine.translate.return_value = "English or changed number 9."
        mt.translate_item(item, xml, enabled=True, translator=engine)
        self.assertEqual(item["title_ko"], "흉터 · 레이저")
        self.assertEqual(item["note_type"], "읽을 때 확인할 점")
        self.assertNotIn("evidence", item)
