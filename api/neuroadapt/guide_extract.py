import re
from dataclasses import dataclass
from uuid import UUID

from neuroadapt.guide_schema import Extraction, Fact, SourceReference

SECTION = re.compile(r"^\d+\.\d+[:\s]+[A-Za-z]")
DATE = re.compile(r"\b(?:B\.?C\.?E?\.?|C\.?E\.?|A\.?D\.?)\b|\b(?:1[0-9]{3}|20[0-9]{2})\b")
QUOTE = re.compile(r'''“[^”]{4,}”|"[^"]{4,}"|(?<!\w)‘.+?’(?!\w)|(?<!\w)'.+?'(?!\w)''', re.S)
QUOTE_MARKS = str.maketrans("‘’“”", "''\"\"")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z“])")
TERM = re.compile(
    r"^(?:An? |The )?([\w][\w ()’'/-]{1,55}?) (?:is defined as|refers to|consists of)\b"
    r"|^An? ([\w][\w ()’'/-]{1,55}?) is (?:a|an|the)\b"
)
EXCEPTION = re.compile(r"\b(?:except|unless|extraneous|undefined|cannot|only if)\b", re.I)
FRONT = re.compile(r"chapter overview|contributors|prelude to|sources and attributions", re.I)
BACK = re.compile(
    r"^\d+\.\d+[:\s]+(?:works consulted|links to primary sources)|^answer key$|^\d+\.E:.*\(Exercises\)$",
    re.I,
)
REVIEW = re.compile(r"^(?:.*section exercises|review questions|critical thinking questions|practice test)$", re.I)


@dataclass(frozen=True)
class Block:
    id: UUID
    kind: str
    label: str
    text: str
    corrected_text: str | None
    page_number: int
    has_crop: bool
    regions: list[dict] | None = None

    @property
    def effective(self):
        return self.text if self.corrected_text is None else self.corrected_text

    @property
    def heading(self):
        return self.label == "section_header"

    def reference(self):
        return SourceReference(block_id=self.id, page_number=self.page_number, has_crop=self.has_crop)


def clean(text):
    return " ".join(re.sub(r"[\ue000-\uf8ff]", "", text).split())


def heading_text(text, limit=100):
    text = re.sub(r"^\d+\.\d+[:\s]+", "", clean(text))
    if text.isupper():
        text = text.title()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0]


def sections(rows):
    current = []
    for row in rows:
        text = clean(row.effective)
        if row.heading and BACK.search(text):
            break
        if row.heading and SECTION.match(text):
            if current:
                yield current
            current = []
        current.append(row)
    if current:
        yield current


def sentences(text, *, corrected=False):
    cleaned = re.sub(r"(?<=[.!?])\s+[a-z](?:\s+[a-z])*\s*$", "", clean(text))
    quotes = [match.span() for match in QUOTE.finditer(cleaned)]
    start = 0
    ends = [match for match in SENTENCE_END.finditer(cleaned)
            if not any(left < match.start() < right for left, right in quotes)]
    for end in [*ends, None]:
        part = cleaned[start:end.start() if end else len(cleaned)]
        part = re.sub(r";\s+for example\s*$", ".", part, flags=re.I)
        if (6 if corrected else 25) <= len(part) <= 500 and len(part.split()) >= (2 if corrected else 4) and not part.endswith("?"):
            yield part
        if end:
            start = end.end()


def usable_sentence(sentence):
    return not re.search(
        r"(?:^\d+(?:\.\d+)+:|^(?:This page titled|Thumbnail:|Download for free|See Example|Access these online"
        r"|The OpenStax College name|Please see|Have you ever|In this section)\b|^(?:Author|Source|License|Credit):"
        r"|\b(?:Figure|Example)\s*[.)]|(?:\s|^)[-−](?:\w|\s+and)"
        r"|\b(?:for|of|is|as|by|value|at|solve|interval|through)\s+[,.;]"
        r"|,\s*,|\b(?:of|in|are|is|such that)\s+(?:over|between|where|is|and|or)\b"
        r"|\b(?:at least|at most)\s+(?:credit hours|years|units)\b|\bof the type [a-z]$"
        r"|\b(?:in|of) the form(?:\s+(?:where|using)\b|\s*$)|\bleading coefficient (?:of|other than)\s+(?:or|and|can)\b"
        r"|(?:,|\bfor example|\btherefore|\bwhere)\s*$|[a-z]\s[=≥≤]\s[-\d])", sentence, re.I,
    )


def quote_key(text):
    return clean(text[1:-1].translate(QUOTE_MARKS))


def quote_candidates(row):
    if row.heading or row.kind != "text" or row.label in {"caption", "footnote"}:
        return set()
    return {quote_key(match[0]) for match in QUOTE.finditer(row.effective) if len(match[0]) <= 500}


def extract_section(rows, original_quotes):
    facts = []

    def add(kind, text, source, *, term=None, other=None, teacher_text=None):
        facts.append(Fact(
            id=f"{source.id}:{len(facts_by_block.get(source.id, []))}",
            kind=kind, text=text, term=term, block_ids=[source.id, other.id] if other else [source.id],
            teacher_text=teacher_text,
        ))
        facts_by_block.setdefault(source.id, []).append(facts[-1])

    facts_by_block = {}
    glossary = exercises = worked = objectives = False
    for index, row in enumerate(rows):
        text = row.effective.strip()
        if row.heading:
            label = clean(text).lower()
            objectives = label in {"skills to develop", "learning objectives"}
            if label == "glossary":
                glossary = True
            elif REVIEW.fullmatch(label):
                exercises = True
            elif re.match(r"^(?:example|solution|analysis)(?:\W|$)", label):
                worked = True
            else:
                worked = False
                if glossary and label in {"references", "footnotes", "contributors", "attribution"}:
                    glossary = False
            if glossary and index + 1 < len(rows):
                definition = rows[index + 1]
                term = clean(text)
                body = clean(definition.effective)
                if definition.label == "text" and 1 <= len(term) <= 110 and 10 <= len(body) <= 500:
                    add("definition", body, definition, term=term, other=row)
            continue
        if exercises:
            continue
        if row.kind in {"formula", "figure"}:
            if not row.has_crop and not (row.text.strip() or text):
                continue
            add(row.kind, row.text.strip(), row, teacher_text=row.corrected_text)
            continue
        if glossary or row.label in {"caption", "footnote"} or not text or (objectives and row.label == "list_item"):
            continue
        if re.match(r"^(?:This page titled|Thumbnail:|License:|Download for free)", clean(text), re.I):
            continue
        for quote in original_quotes(row):
            if usable_sentence(quote_key(quote)):
                add("quotation", quote, row)
        if row.kind == "table":
            for line in text.splitlines():
                if DATE.search(line):
                    # Date tables are stored as Markdown. Keep the row values and their order.
                    add("date", " — ".join(cell.strip() for cell in line.strip("|").split("|")), row)
            continue
        lines = text.splitlines()
        if len(lines) > 1 and sum(bool(DATE.search(line)) for line in lines) >= 2:
            for line in lines:
                if DATE.search(line):
                    add("date", line.strip(), row)
            continue
        for sentence in sentences(text, corrected=row.corrected_text is not None):
            if not usable_sentence(sentence):
                # Inline maths can be detached from the text layer. The original page remains available.
                continue
            match = TERM.match(sentence)
            term = (match[1] or match[2]) if match else None
            if term and (len(term.split()) > 5 or re.match(r"^(?:this|that|these|those|it|there)\b", term, re.I)):
                term = None
            kind = ("definition" if term else "exception" if EXCEPTION.search(sentence)
                    else "date" if DATE.search(sentence) else "example" if worked else "claim")
            add(kind, sentence, row, term=term)
    return Extraction(facts=facts)
