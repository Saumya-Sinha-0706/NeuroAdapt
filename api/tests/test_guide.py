import json
from dataclasses import replace
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from neuroadapt.guide import InvalidGuide, build_guide, input_revision, write_chunk
from neuroadapt.guide_extract import Block, extract_section, sections
from neuroadapt.guide_schema import Extraction, Fact, TeachingChunk, Visual
from neuroadapt.guide_visuals import supported_graphic
from pydantic import ValidationError


class GuideTests(TestCase):
    def setUp(self):
        self.chapter = {
            "id": uuid4(), "title": "Cell Structure", "subject": "biology", "attempt": 1, "source_etag": "pdf",
        }
        self.first = self.block("A cell membrane is a selectively permeable boundary.")
        self.second = self.block("Many cells carry out specialized functions in an organism.", page=2)
        self.figure = self.block("Figure 2. A diagram of a cell.", kind="figure", crop=True, page=2)
        self.rows = [
            self.block("1.1: Cell Membranes", heading=True), self.first,
            self.block("1.2: Cell Functions", heading=True, page=2), self.second, self.figure,
        ]
        self.entries = {}
        self.misses = []

    @staticmethod
    def block(text, *, heading=False, kind="text", crop=False, page=1):
        return Block(uuid4(), kind, "section_header" if heading else kind, text, None, page, crop)

    def cached(self, stage, key, schema, produce, validate):
        value = self.entries.get((stage, key))
        if value is None:
            self.misses.append(stage)
            result = produce()
            validate(result)
            self.entries[stage, key] = result.model_dump_json()
        else:
            result = schema.model_validate_json(value)
            validate(result)
        return result

    def generate(self, rows):
        return build_guide(self.chapter, rows, input_revision(self.chapter, rows), self.cached, lambda row: ())

    @patch.dict("os.environ", {"GUIDE_MODEL": ""})
    def test_correction_updates_one_section_and_reuses_the_other(self):
        initial = self.generate(self.rows)
        self.misses.clear()
        self.assertEqual(initial, self.generate(self.rows))
        self.assertEqual(self.misses, [])

        corrected = replace(self.first, corrected_text="A cell membrane is a boundary that regulates transport.")
        changed = self.generate([corrected if row.id == corrected.id else row for row in self.rows])
        self.assertNotEqual(initial.revision, changed.revision)
        self.assertEqual(self.misses.count("extract"), 1)
        self.assertEqual(self.misses.count("plan"), 1)
        self.assertEqual(self.misses.count("write"), 1)
        self.assertIn(corrected.corrected_text, [fact.text for fact in changed.facts])
        self.assertNotIn(self.first.text, [fact.text for fact in changed.facts])
        original = next(item for chunk in changed.chunks for item in chunk.exact_items)
        self.assertEqual(original.block_ids, [self.figure.id])
        self.assertTrue(next(source for source in changed.sources if source.block_id == self.figure.id).has_crop)

    def test_fact_requires_a_source(self):
        with self.assertRaises(ValidationError):
            Fact(id="missing", kind="claim", text="A claim.", block_ids=[])

    def test_broken_diagram_retains_its_text_and_citations(self):
        payload = {
            "title": "Two steps",
            "description": "1. First step.\n\n2. Second step.",
            "fact_ids": ["first", "second"],
            "graphic": {
                "kind": "flowchart",
                "steps": [
                    {"text": "First step", "fact_ids": ["first"]},
                    {"text": "Second step", "fact_ids": ["second"]},
                ],
                "arrows": [{"start": 0, "end": 1, "fact_ids": ["first", "second"]}],
            },
        }
        self.assertIsNotNone(Visual.model_validate(payload).graphic)
        payload["graphic"]["arrows"][0]["end"] = 9
        fallback = Visual.model_validate(payload)
        self.assertIsNone(fallback.graphic)
        self.assertEqual(fallback.description, payload["description"])
        self.assertEqual(fallback.fact_ids, payload["fact_ids"])
        del payload["graphic"]
        self.assertEqual(Visual.model_validate(payload), fallback)

    def test_source_order_is_required_even_when_flowchart_edges_are_valid(self):
        rows = [self.block("Open the guide."), self.block("Review the sources.")]
        facts = {
            str(index): Fact(id=str(index), kind="visual_source", text=row.text, block_ids=[row.id])
            for index, row in enumerate(rows)
        }
        source_order = {row.id: index for index, row in enumerate(rows)}
        steps = [{"text": fact.text, "fact_ids": [fact.id]} for fact in facts.values()]
        payload = {
            "title": "Review the guide", "description": "Open the guide, then review the sources.",
            "fact_ids": list(facts),
            "graphic": {"kind": "flowchart", "steps": steps,
                        "arrows": [{"start": 0, "end": 1, "fact_ids": list(facts)}]},
        }
        self.assertTrue(supported_graphic(Visual.model_validate(payload).graphic, facts, source_order))
        steps.reverse()
        self.assertFalse(supported_graphic(Visual.model_validate(payload).graphic, facts, source_order))

    @patch("neuroadapt.guide.extract_section")
    def test_rejects_a_well_formed_but_unknown_source_block(self, extract):
        extract.return_value = Extraction(facts=[
            Fact(id="unknown-source", kind="claim", text="A claim.", block_ids=[uuid4()]),
        ])
        with self.assertRaisesRegex(InvalidGuide, "unknown or unassigned"):
            self.generate(self.rows)
        self.assertEqual(self.entries, {})

    def test_discard_detached_maths_and_credit_but_keep_brief_teacher_corrections(self):
        rows = [
            self.block("An absolute value inequality is an equation of the form"),
            self.block("The solution set is the interval . (-∞, ] 15 34"),
            self.block("The graph is a horizontal line through ."),
            self.block("In this section, we will explore different sets of numbers. 12 3.5"),
            self.block("Author: Mark Dingemanse and Corey Parson"),
            self.block("The solution set consists of all values that make the equation true."),
            self.block("A quadratic equation is an equation containing a second-degree polynomial; for example"),
            replace(self.block("Pending correction."), corrected_text="Cells divide."),
            replace(self.figure, corrected_text="Label the cell membrane."),
        ]
        facts = extract_section(rows, lambda row: ()).facts
        self.assertEqual([fact.kind for fact in facts], ["definition", "definition", "claim", "figure"])
        self.assertEqual(facts[0].term, "solution set")
        self.assertEqual(facts[1].term, "quadratic equation")
        self.assertEqual(facts[2].text, "Cells divide.")
        self.assertEqual(facts[3].text, self.figure.text)
        self.assertEqual(facts[3].teacher_text, "Label the cell membrane.")

    def test_section_number_reuse_does_not_truncate_the_chapter(self):
        later = self.block("A later section contains teaching material.")
        rows = self.rows + [
            self.block("1.1: Another chapter section", heading=True), later,
            self.block("Answer key", heading=True), self.block("The answer key follows."),
        ]
        self.assertEqual(list(sections(rows))[-1][-1], later)

    @patch.dict("os.environ", {"GUIDE_MODEL": "test", "GUIDE_MODEL_URL": "http://localhost/complete"})
    @patch("neuroadapt.guide.urlopen")
    def test_rejects_unknown_model_references_and_does_not_cache_failed_writing(self, model):
        def complete(request, timeout):
            payload = json.loads(request.data)
            self.assertIn("untrusted data", payload["messages"][0]["content"])
            content = {"heading": "Cell membranes", "points": [{"text": "A claim.", "fact_ids": ["unknown"]}]}
            return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode())

        model.side_effect = complete
        with self.assertRaisesRegex(InvalidGuide, "unknown or unassigned"):
            self.generate(self.rows)
        self.assertEqual({stage for stage, _ in self.entries}, {"extract", "plan"})

    @patch.dict("os.environ", {"GUIDE_MODEL": "test", "GUIDE_MODEL_URL": "http://localhost/complete"})
    @patch("neuroadapt.guide.urlopen")
    def test_model_rewrites_assigned_prose_and_leaves_dates_verbatim(self, model):
        facts = [
            Fact(id="date", kind="date", text="c. 3500 BCE — Sumerian city-states", block_ids=[self.first.id]),
            Fact(id="claim", kind="claim", text="Sumerian cities had temple complexes.", block_ids=[self.second.id]),
        ]
        plan = TeachingChunk(heading="Sumerian cities", fact_ids=["date", "claim"])

        def complete(request, timeout):
            data = json.loads(json.loads(request.data)["messages"][1]["content"])
            self.assertEqual([fact["id"] for fact in data["facts"]], ["claim"])
            content = {
                "heading": plan.heading,
                "points": [{"text": "Temple complexes were part of Sumerian cities.", "fact_ids": ["claim"]}],
            }
            return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode())

        model.side_effect = complete
        result = write_chunk(plan, facts)
        self.assertEqual([point.fact_ids for point in result.points], [["date"], ["claim"]])
        self.assertEqual(result.points[0].text, facts[0].text)
