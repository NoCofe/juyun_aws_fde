"""Verified public knowledge and labelled synthetic examples."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer


class KnowledgeSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1)
    reference: str = Field(min_length=1)
    url: str | None = None

    @model_serializer(mode="wrap")
    def _omit_missing_url(self, handler: SerializerFunctionWrapHandler) -> dict[str, str]:
        # Preserve Phase 2 response shape for existing internal policy citations.
        return {key: value for key, value in handler(self).items() if value is not None}


class KnowledgeAnswer(BaseModel):
    reply: str
    sources: list[KnowledgeSource]


class KnowledgeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=1)
    aliases: list[str] = Field(min_length=1)
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    source: KnowledgeSource
    related: list[str] = Field(default_factory=list)
    data: dict[str, Any] | None = None
