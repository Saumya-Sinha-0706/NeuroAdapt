"""Conservative source comparisons for the teacher's draft review."""

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
import re
from typing import Literal
from uuid import UUID

from neuroadapt.guide_extract import Block, QUOTE_MARKS, clean, quote_key
from neuroadapt.guide_schema import Schema, StudyGuide

VERSION = "verify-2"
Check = Literal[
    "fact_missing", "fact_coverage_uncertain", "citation_missing", "qualifier_missing",
    "date_mismatch", "number_mismatch", "formula_mismatch", "formula_unreadable",
    "quotation_mismatch", "quotation_unconfirmed", "sentence_unconfirmed", "context_unconfirmed",
]
QUALIFIER = re.compile(
    r"\b(?:exceptions?|except|unless|only|cannot|never|must|undefined|extraneous|provided that|"
    r"at least|at most|usually|sometimes|generally|may|might|likely|most|few|some)\b", re.I,
)
ERA = re.compile(r"\b(?:B\.?C\.?E?|C\.?E|A\.?D)\b\.?", re.I)
NUMBER = re.compile(r"(?<![\w.])[+\-−±]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*%?|(?<!\w)\.\d+\s*%?")
DATE = re.compile(r"\b(?:[12]\d{3}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*)\b", re.I)
APPROX = re.compile(r"\b(?:c\.|ca\.|circa|about|approximately)(?=\s*\d)", re.I)
REVIEW_QUOTE = re.compile(r"""“[^”]+”|"[^"]+"|(?<!\w)‘.+?’(?!\w)|(?<!\w)'.+?'(?!\w)""", re.S)
BREAK = re.compile(r"""(?<=[.!?])\s+(?=\w|[“"‘])|(?<=[.!?]["'”’])\s+(?=\w|[“"‘])""")
ABBREVIATION = re.compile(r"\b(?:c|ca|e\.g|i\.e|Fig|Dr|Mr|Mrs|vs|[A-Z])\.$")
DEPENDENT_START = re.compile(r"^(?:They|Them|Their|It|Its|Those|These|This|That|Such)\b", re.I)
RELATION = re.compile(r"<=|>=|!=|[=<>≤≥≠]|\\(?:leq?|geq?|neq?)\b")
WORD_FORM = re.compile(r"\(\s*(?:singular|plural)\s*=\s*[\w -]+\)", re.I)
MATH_GLYPH = re.compile(r"[\d²³+±*/^√×÷∑∫]|\\[a-zA-Z]+")
HEADING_PREDICATE = re.compile(r"\s(?:is|are|was|were|has|have|contains?|causes?|equals?)\s", re.I)
DELIMITED_MATH = re.compile(r"\\\((.+?)\\\)|\\\[(.+?)\\\]|(?<!\$)\$([^$\n]+)\$(?![\w$])")
TERM = r"(?:\d+(?:\.\d+)?[a-z]?|\.\d+|[a-z])(?:[²³]|\^(?:\d+|\(-?\d+\)))?"
OPERAND = rf"(?:{TERM}|\(\s*{TERM}(?:\s*[+−±*/-]\s*{TERM})*\s*\))"
EXPRESSION = rf"[+−±-]?\s*{OPERAND}(?:\s*[+−±*/-]\s*[+−-]?\s*{OPERAND})*"
INLINE = re.compile(rf"(?<![\w.^]){EXPRESSION}\s*(?:{RELATION.pattern})\s*{EXPRESSION}(?!\w|[²³^]|\.\d)", re.I)
MATH_BEFORE = re.compile(r"[+−±*/^√\\-]\s*$")
MATH_AFTER = re.compile(r"^\s*(?:[+−±*/^√\\-]|\(\s*\w|\d)")


class Passage(Schema):
    block_id: UUID
    page_number: int
    text: str
    teacher_corrected: bool
    has_crop: bool


class ReviewFlag(Schema):
    id: str
    check: Check
    location: str
    label: str
    text: str
    reason: str
    passages: list[Passage]
    resolved: bool = False


class Review(Schema):
    version: str
    extracted_facts: int
    represented_facts: int
    text_items_checked: int
    sentences_checked: int
    sentences_matched: int
    numeric_segments_checked: int
    numeric_segments_matched: int
    formulas_checked: int
    formulas_matched: int
    quotations_checked: int
    quotations_matched: int
    flags: list[ReviewFlag]


class ReviewedGuide(StudyGuide):
    review: Review


@dataclass(frozen=True)
class Item:
    location: str
    label: str
    text: str
    block_ids: list[UUID]
    hints: tuple[str, ...] = ()
    mode: str = "prose"
    missing_fact: bool = False


def normalized(text):
    text = clean(text.translate(QUOTE_MARKS).replace("−", "-"))
    # Docling sometimes puts a space before punctuation, leaving the words intact.
    return re.sub(r"\s+([,.;:!?])(?=\s|$)", r"\1", text)


def sentence_parts(text):
    text = clean(text)
    quoted = [match.span() for match in REVIEW_QUOTE.finditer(text)]
    start = 0
    for match in BREAK.finditer(text):
        if not ABBREVIATION.search(text[:match.start()]) and not any(
            left <= match.start() < right for left, right in quoted
        ):
            yield text[start:match.start()]
            start = match.end()
    if text[start:]:
        yield text[start:]


def passage_units(row):
    if row.kind == "table":
        return tuple(normalized(" — ".join(cell.strip() for cell in line.strip("|").split("|")))
                     for line in row.effective.splitlines() if line.strip())
    text = row.effective
    lines = text.splitlines()
    if len(lines) > 1 and sum(bool(ERA.search(line)) for line in lines) > 1:
        return tuple(normalized(line) for line in lines if line.strip())
    units = dict.fromkeys([normalized(text), *sentence_parts(text)])
    # The extractive writer drops this trailing transition when it has no example attached.
    for unit in tuple(units):
        if re.search(r"; for example$", unit, re.I):
            units[re.sub(r"; for example$", ".", unit, flags=re.I)] = None
    return tuple(units)


def text_key(text):
    return normalized(text).rstrip(".!?")


def formula_key(text):
    return re.sub(r"\s*([=<>≤≥≠+±*/^(){}-])\s*", r"\1", normalized(text))


def inline_formulas(text):
    # Quoted content and dictionary labels have separate wording checks.
    masked = WORD_FORM.sub(" ", REVIEW_QUOTE.sub(lambda match: " " * len(match[0]), text))
    delimited = tuple(formula_key(next(group for group in match.groups() if group is not None))
                      for match in DELIMITED_MATH.finditer(masked))
    masked = DELIMITED_MATH.sub(" ", masked)
    spans = [
        match for match in INLINE.finditer(masked)
        if not MATH_BEFORE.search(masked[:match.start()])
        and not MATH_AFTER.match(masked[match.end():])
    ]
    unreadable = sum(not any(span.start() <= match.start() < span.end() for span in spans)
                     for match in RELATION.finditer(masked))
    return delimited + tuple(formula_key(match[0]) for match in spans), unreadable


def numeric_signature(text):
    text = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", " to ", text)
    numbers = tuple(match[0].strip().replace(",", "").replace("−", "-").replace(" ", "")
                    for match in NUMBER.finditer(text))
    eras = tuple("BCE" if match[0].upper().startswith("B") else "CE" for match in ERA.finditer(text))
    return numbers, eras, bool(APPROX.search(text))


def literal_skeleton(text):
    return text_key(NUMBER.sub("#", ERA.sub("@", APPROX.sub("~", text)))).casefold()


def draft_items(guide: StudyGuide) -> Iterator[Item]:
    facts = {fact.id: fact for fact in guide.facts}

    def cited(point, location, label):
        assigned = [facts[id_] for id_ in point.fact_ids if id_ in facts]
        return Item(location, label, point.text,
                    [block_id for fact in assigned for block_id in fact.block_ids],
                    tuple(fact.text for fact in assigned),
                    missing_fact=len(assigned) != len(point.fact_ids))

    for index, point in enumerate(guide.preview, 1):
        yield cited(point, f"preview/{index}", f"Big idea · point {index}")
    for index, entry in enumerate(guide.glossary, 1):
        label = f"Key terms · {entry.term}"
        yield Item(f"glossary/{index}", label, entry.text, entry.block_ids)
        if entry.example:
            yield cited(entry.example, f"glossary/{index}/example", f"{label} · in context")
    for index, chunk in enumerate(guide.chunks, 1):
        if RELATION.search(chunk.heading) or (
            not chunk.heading.endswith("?") and (
                chunk.heading.endswith((".", "!")) or HEADING_PREDICATE.search(chunk.heading)
            )
        ):
            yield Item(f"chunk/{index}/heading", "Teaching chunk heading", chunk.heading, chunk.block_ids)
        for offset, point in enumerate(chunk.points, 1):
            yield cited(point, f"chunk/{index}/point/{offset}", f"{chunk.heading} · point {offset}")
        for offset, fact in enumerate(chunk.exact_items, 1):
            location = f"chunk/{index}/source/{offset}"
            label = f"{chunk.heading} · {fact.kind} {offset}"
            if fact.kind != "figure" or fact.text:
                yield Item(location, label, fact.text, fact.block_ids, mode=fact.kind)
            if fact.teacher_text:
                mode = "corrected_formula" if fact.kind == "formula" else "prose"
                yield Item(f"{location}/correction", f"{label} · teacher correction",
                           fact.teacher_text, fact.block_ids, mode=mode)


def quote_source_ids(guide):
    return {
        block_id for item in draft_items(guide)
        if item.mode == "quotation" or REVIEW_QUOTE.search(item.text)
        for block_id in item.block_ids
    }


def covers_fact(fact_segments, point_segments):
    return bool(fact_segments) and any(
        point_segments[start:start + len(fact_segments)] == fact_segments
        for start in range(len(point_segments) - len(fact_segments) + 1)
    )


def verify_guide(
    guide: StudyGuide, rows: list[Block], original_quotes: Callable[[Block], tuple[str, ...]],
) -> Review:
    blocks = {row.id: row for row in rows}
    units = {row.id: passage_units(row) for row in rows}
    flags = []
    counts = Counter()

    def flag(item, check, reason, text=None, *, original=False):
        text = item.text if text is None else text
        passages = [
            Passage(block_id=row.id, page_number=row.page_number, has_crop=row.has_crop,
                    text=row.text if original else row.effective,
                    teacher_corrected=not original and row.corrected_text is not None)
            for id_ in dict.fromkeys(item.block_ids) if (row := blocks.get(id_))
        ]
        key = sha256(f"{item.location}\n{check}\n{text}".encode()).hexdigest()
        flags.append(ReviewFlag(id=key, check=check, location=item.location, label=item.label,
                                text=text, reason=reason, passages=passages))

    cited = {}
    exact = {}
    for chunk in guide.chunks:
        for point in chunk.points:
            for id_ in point.fact_ids:
                cited.setdefault(id_, []).append(tuple(map(text_key, sentence_parts(point.text))))
        for fact in chunk.exact_items:
            exact.setdefault(fact.id, []).append(fact)
    represented = 0
    teaching_facts = [fact for fact in guide.facts if fact.kind != "visual_source"]
    for fact in teaching_facts:
        texts = cited.get(fact.id, [])
        fact_segments = tuple(map(text_key, sentence_parts(fact.text)))
        if fact in exact.get(fact.id, []) or any(covers_fact(fact_segments, point) for point in texts):
            represented += 1
            continue
        item = Item(f"fact/{fact.id}", f"Extracted {fact.kind}", fact.text, fact.block_ids)
        if texts or fact.id in exact:
            flag(item, "fact_coverage_uncertain", "A chunk references this fact, but its wording or source item changed.")
        else:
            flag(item, "fact_missing", "No teaching chunk references this extracted fact.")

    def check_quotes(item, text, quotes, sources):
        if not quotes:
            return True
        native = {quote_key(quote) for row in sources for quote in original_quotes(row)}
        counts["quotations_checked"] += len(quotes)
        counts["quotations_matched"] += sum(quote in native for quote in quotes)
        if all(quote in native for quote in quotes):
            return True
        if native:
            flag(item, "quotation_mismatch", "The quoted wording differs from the quotations found in these PDF regions.",
                 text, original=True)
        else:
            flag(item, "quotation_unconfirmed", "Exact quoted wording could not be confirmed in the original PDF text.",
                 text, original=True)
        return False

    for item in draft_items(guide):
        counts["text_items_checked"] += 1
        sources = [blocks[id_] for id_ in dict.fromkeys(item.block_ids) if id_ in blocks]
        if item.missing_fact or not sources or len(sources) != len(set(item.block_ids)):
            flag(item, "citation_missing", "One or more cited source passages could not be located.")
            continue
        if item.mode in {"formula", "corrected_formula"}:
            counts["formulas_checked"] += 1
            original = item.mode == "formula"
            values = [row.text if original else row.corrected_text for row in sources if row.kind == "formula"]
            comparable = {formula_key(value) for value in values if value and (
                RELATION.search(value.strip("<>")) or MATH_GLYPH.search(value) or re.fullmatch("[a-zA-Z]", value.strip())
            )}
            if not comparable:
                location = "source crop" if any(row.has_crop for row in sources) else "original PDF passage"
                flag(item, "formula_unreadable", f"The equation has no comparable text. Inspect the {location}.",
                     original=original)
            elif formula_key(item.text) not in comparable:
                flag(item, "formula_mismatch", "Equation notation differs from the cited formula text.", original=original)
            else:
                counts["formulas_matched"] += 1
            continue
        if item.mode == "quotation":
            check_quotes(item, item.text, [quote_key(item.text) if REVIEW_QUOTE.fullmatch(item.text)
                                           else normalized(item.text)], sources)
            continue

        evidence = {}
        for row in sources:
            for unit in units[row.id]:
                evidence.setdefault(text_key(unit), set()).add(row.id)
        hints = {text_key(hint) for hint in item.hints} & evidence.keys()
        comparable = sorted(hints or evidence)
        previous_sources = set()
        for sentence in sentence_parts(item.text):
            counts["sentences_checked"] += 1
            quotes_ok = check_quotes(item, sentence, [quote_key(match[0]) for match in REVIEW_QUOTE.finditer(sentence)],
                                    sources)
            # Keep context tied to the passages that actually match each consecutive sentence.
            key = text_key(sentence)
            matching_sources = evidence.get(key, set())
            context_risk = (previous_sources and matching_sources and previous_sources.isdisjoint(matching_sources)
                            and DEPENDENT_START.match(sentence))
            previous_sources = matching_sources
            if context_risk:
                flag(item, "context_unconfirmed", "This sentence refers back to wording supported by a different passage. Check what it refers to.", sentence)
            inline, unreadable = inline_formulas(sentence)
            signature = numeric_signature(sentence)
            has_values = bool(signature[0])
            counts["numeric_segments_checked"] += has_values
            counts["formulas_checked"] += len(inline) + unreadable
            if unreadable:
                flag(item, "formula_unreadable", "Some inline notation could not be compared reliably. Inspect the original PDF passage.", sentence)
            if matching_sources:
                counts["formulas_matched"] += len(inline)
                counts["sentences_matched"] += quotes_ok
                counts["numeric_segments_matched"] += has_values
                continue

            # Prefer the same event or statement before comparing values elsewhere in a block.
            peers = [unit for unit in comparable if literal_skeleton(unit) == literal_skeleton(key)]
            values_match = has_values and any(numeric_signature(unit) == signature for unit in peers)
            counts["numeric_segments_matched"] += values_match
            if inline:
                formulas = set().union(*(inline_formulas(unit)[0] for unit in comparable))
                matches = sum(formula in formulas for formula in inline)
                counts["formulas_matched"] += matches
                if matches != len(inline):
                    flag(item, "formula_mismatch" if formulas else "formula_unreadable",
                         "Inline notation differs from the cited equation text." if formulas else
                         "The cited passage offers no comparable inline equation text.", sentence)
                    continue
            if has_values and (peers or comparable) and all(
                numeric_signature(unit) != signature for unit in peers or comparable
            ):
                is_date = ERA.search(key) or (DATE.search(key) and any(
                    ERA.search(unit) or DATE.search(unit) for unit in comparable
                ))
                flag(item, "date_mismatch" if is_date else "number_mismatch",
                     "The values, order, or date qualifiers differ from the comparable cited text.", sentence)
                continue
            nearby = max(comparable, key=lambda unit: SequenceMatcher(None, key, unit).ratio(), default="")
            qualifiers = Counter(word.lower() for word in QUALIFIER.findall(nearby))
            present = Counter(word.lower() for word in QUALIFIER.findall(key))
            if qualifiers - present and SequenceMatcher(None, key, nearby).ratio() >= 0.65:
                flag(item, "qualifier_missing", "A nearby cited statement has an exception or qualifier missing here.", sentence)
            elif quotes_ok:
                flag(item, "sentence_unconfirmed",
                     "No direct match in the cited passages. Review paraphrasing, context, and unsupported claims.", sentence)

    # A repeated sentence can produce the same flag for the same item.
    priority = {"fact_missing": 2, "fact_coverage_uncertain": 1}
    ordered = sorted({item.id: item for item in flags}.values(), key=lambda item: priority.get(item.check, 0))
    return Review(version=VERSION, extracted_facts=len(teaching_facts), represented_facts=represented,
                  flags=ordered, **{field: counts[field] for field in (
                      "text_items_checked", "sentences_checked", "sentences_matched",
                      "numeric_segments_checked", "numeric_segments_matched",
                      "formulas_checked", "formulas_matched", "quotations_checked", "quotations_matched",
                  )})
