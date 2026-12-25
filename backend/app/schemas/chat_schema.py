from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    question: str = Field(examples=["What is the UPI daily limit?"])
    conversation_id: str | None = Field(default=None, max_length=64, pattern=r"^[\w-]+$")

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Type a question first.")
        return value


class Source(BaseModel):
    number: int = Field(description="Matches [n] in the answer")
    document: str
    title: str
    section: str
    clause: str | None
    page: int
    page_end: int
    effective: str | None = Field(description="Date the policy took effect")
    repeats: int = Field(description="How many other clauses in the document say the same")
    excerpt: str
    kind: Literal["text", "table", "faq"]
    url: str = Field(description="Opens the PDF at the cited page")
    relevance: float | None = Field(description="Cosine similarity, 0 to 1")


class ChatResponse(BaseModel):
    answer: str
    status: Literal["answered", "not_found", "unverified", "passages_only"]
    grounded: bool = Field(description="True when the answer passed the source checks")
    sources: list[Source]
    conversation_id: str


class Health(BaseModel):
    status: Literal["ok", "no_documents"]
    chunks: int
    documents: dict[str, str]
    written_answers: bool
