from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=110)]
Prose = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=850)]
BlockIds = Annotated[list[UUID], Field(min_length=1)]
FactIds = Annotated[list[str], Field(min_length=1)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceReference(Schema):
    block_id: UUID
    page_number: int = Field(ge=1)
    has_crop: bool


class Fact(Schema):
    id: str
    kind: Literal["claim", "definition", "date", "formula", "exception", "quotation", "figure", "example"]
    text: str
    block_ids: BlockIds
    term: ShortText | None = None
    teacher_text: str | None = None


class Extraction(Schema):
    facts: list[Fact]


class TeachingChunk(Schema):
    heading: ShortText
    fact_ids: Annotated[FactIds, Field(max_length=6)]


class SectionPlan(Schema):
    chunks: list[TeachingChunk]


class CitedText(Schema):
    text: Prose
    fact_ids: FactIds


class WrittenChunk(Schema):
    heading: ShortText
    points: Annotated[list[CitedText], Field(max_length=6)]


class Chunk(WrittenChunk):
    block_ids: BlockIds
    exact_items: list[Fact]


class Definition(Schema):
    term: ShortText
    text: Prose
    block_ids: BlockIds
    example: CitedText | None = None


class Overview(Schema):
    preview: Annotated[list[CitedText], Field(min_length=1, max_length=4)]
    glossary: list[Definition]


class StudyGuide(Overview):
    revision: str
    generation_version: str
    chunks: list[Chunk]
    facts: list[Fact]
    sources: list[SourceReference]
