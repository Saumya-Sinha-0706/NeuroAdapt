from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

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
    kind: Literal["claim", "definition", "date", "formula", "exception", "quotation", "figure", "example", "visual_source"]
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


class FlowArrow(Schema):
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    fact_ids: FactIds


class Flowchart(Schema):
    kind: Literal["flowchart"] = "flowchart"
    steps: Annotated[list[CitedText], Field(min_length=2, max_length=8)]
    arrows: Annotated[list[FlowArrow], Field(min_length=1, max_length=7)]

    @model_validator(mode="after")
    def ordered_steps(self):
        if [(arrow.start, arrow.end) for arrow in self.arrows] != [
            (index, index + 1) for index in range(len(self.steps) - 1)
        ] or any(set(arrow.fact_ids) != set(self.steps[arrow.start].fact_ids + self.steps[arrow.end].fact_ids)
                 for arrow in self.arrows):
            raise ValueError("Each arrow must cite the adjacent steps it connects.")
        return self


class Event(CitedText):
    date: ShortText


class Timeline(Schema):
    kind: Literal["timeline"] = "timeline"
    events: Annotated[list[Event], Field(min_length=2, max_length=8)]


class Comparison(Schema):
    kind: Literal["table"] = "table"
    columns: Annotated[list[CitedText], Field(min_length=2, max_length=6)]
    rows: Annotated[list[list[CitedText]], Field(min_length=2, max_length=16)]

    @model_validator(mode="after")
    def rectangular(self):
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("Each comparison row must have a cell for every column.")
        return self


class Formula(Schema):
    kind: Literal["formula"] = "formula"
    tex: Prose
    fact_ids: FactIds


Graphic = Annotated[Flowchart | Timeline | Comparison | Formula, Field(discriminator="kind")]


class Visual(Schema):
    title: ShortText
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50000)]
    fact_ids: FactIds
    graphic: Graphic | None = None

    @field_validator("graphic", mode="wrap")
    @classmethod
    def keep_description(cls, value, validate):
        try:
            return validate(value)
        except ValidationError:
            return None


class Chunk(WrittenChunk):
    block_ids: BlockIds
    exact_items: list[Fact]
    visuals: list[Visual] = Field(default_factory=list)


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
