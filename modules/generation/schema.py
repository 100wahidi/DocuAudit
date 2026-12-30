from pydantic import BaseModel, Field, field_validator


class Citation(BaseModel):
    document_name: str
    page_num: int
    idx: str
    quote: str = ""
    score: float | None = None


class GroundedAnswer(BaseModel):
    abstained: bool = False
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    unverified_citations_dropped: int = 0
    model_used: str | None = None

    @field_validator("citations")
    @classmethod
    def deduplicate_citations(cls, value: list[Citation]) -> list[Citation]:
        seen: set[tuple[str, int, int]] = set()
        unique: list[Citation] = []
        for item in value:
            key = (item.document_name, item.page_num, item.idx)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique
    
    
class Question(BaseModel):
    query:str