"""Validated subtask API request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _strip_required_text(value: object) -> object:
    if isinstance(value, str):
        return value.strip()
    return value


class SubtaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    position: int | None = Field(default=None, ge=0)

    _trim_title = field_validator("title", mode="before")(_strip_required_text)


class SubtaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    position: int | None = Field(default=None, ge=0)
    is_done: bool | None = None

    _trim_title = field_validator("title", mode="before")(_strip_required_text)

    @model_validator(mode="after")
    def validate_partial_update(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one subtask field must be provided")

        for field_name in ("title", "position", "is_done"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class SubtaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID
    title: str
    position: int = Field(ge=0)
    is_done: bool
    created_at: datetime
    updated_at: datetime


class SubtaskListResponse(BaseModel):
    items: list[SubtaskResponse]
