from unittest import TestCase
from uuid import uuid4

from neuroadapt.guide_extract import Block
from neuroadapt.guide_schema import Chunk, CitedText, Fact, StudyGuide
from neuroadapt.guide_verify import inline_formulas, quote_source_ids, verify_guide


class GuideVerificationTests(TestCase):
    def review(self, text, *sources, heading="Teaching chunk", extra_ids=(), native_quotes=()):
        rows = [Block(uuid4(), "text", "text", source, None, index, False)
                for index, source in enumerate(sources, 1)]
        facts = [Fact(id=f"fact/{index}", kind="claim", text=row.text, block_ids=[row.id])
                 for index, row in enumerate(rows)]
        point = CitedText(text=text, fact_ids=[fact.id for fact in facts] + list(extra_ids))
        guide = StudyGuide(
            revision="test", generation_version="test", preview=[point], glossary=[], facts=facts,
            chunks=[Chunk(heading=heading, points=[point], block_ids=[row.id for row in rows], exact_items=[])],
            sources=[row.reference() for row in rows],
        )
        return guide, verify_guide(guide, rows, lambda _: native_quotes)

    def test_negated_text_does_not_confirm_fact_coverage(self):
        _, report = self.review("It is false that all triangles have three sides.", "All triangles have three sides.")
        self.assertEqual(report.represented_facts, 0)
        self.assertIn("fact_coverage_uncertain", {flag.check for flag in report.flags})

    def test_whole_cited_sentences_confirm_separate_facts(self):
        _, report = self.review("Copper conducts electricity. Iron conducts electricity.",
                                "Copper conducts electricity.", "Iron conducts electricity.")
        self.assertEqual(report.represented_facts, 2)
        self.assertEqual(report.flags, [])

    def test_missing_fact_id_is_flagged_even_with_a_valid_citation(self):
        _, report = self.review("Copper conducts electricity.", "Copper conducts electricity.",
                                extra_ids=["missing"])
        flag = next(flag for flag in report.flags if flag.location == "chunk/1/point/1")
        self.assertEqual(flag.check, "citation_missing")
        self.assertEqual(flag.passages[0].text, "Copper conducts electricity.")

    def test_sentence_like_heading_is_checked(self):
        _, report = self.review("Copper conducts electricity.", "Copper conducts electricity.",
                                heading="Copper is an electrical insulator")
        flag = next(flag for flag in report.flags if flag.location == "chunk/1/heading")
        self.assertEqual(flag.check, "sentence_unconfirmed")

    def test_short_quote_can_be_checked_from_original_pdf(self):
        text = "The response was “no”."
        guide, report = self.review(text, "The response was no.", native_quotes=["“no”"])
        self.assertEqual(quote_source_ids(guide), {guide.sources[0].block_id})
        self.assertEqual((report.quotations_matched, report.quotations_checked), (2, 2))

    def test_inline_formula_comparison_preserves_leading_terms_sign_and_decimal(self):
        _, report = self.review("Consider 2x + 3 = 1.5.", "Consider 2x - 3 = 1.5.")
        self.assertEqual(report.formulas_matched, 0)
        self.assertEqual(inline_formulas("Consider 2x - 3 = 1.5."), (("2x-3=1.5",), 0))
        self.assertIn("formula_mismatch", {flag.check for flag in report.flags})

    def test_detached_notation_is_flagged_even_if_prose_matches(self):
        _, report = self.review("The expression is + = a 2 b 2.", "The expression is + = a 2 b 2.")
        self.assertEqual(report.formulas_checked, 2)
        self.assertEqual(report.formulas_matched, 0)
        self.assertIn("formula_unreadable", {flag.check for flag in report.flags})

    def test_glossary_word_forms_and_currency_are_not_equations(self):
        self.assertEqual(inline_formulas("Cilium (plural = cilia)"), ((), 0))
        self.assertEqual(inline_formulas("It costs $10 or $20."), ((), 0))
        self.assertEqual(inline_formulas(r"Compare \(x + 1\) to \(x - 1\)."), (("x+1", "x-1"), 0))
