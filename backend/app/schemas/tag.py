"""Validated tag API request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DEFAULT_TAG_COLOR = "#64748b"

_HEXADECIMAL_DIGITS = frozenset("0123456789abcdef")


def _strip_required_text(value: object) -> object:
    if isinstance(value, str):
        return value.strip()
    return value


def _normalize_color(value: object) -> object:
    if isinstance(value, str):
        return value.strip().casefold()
    return value


class TagCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=50)
    color: str | None = Field(default=None, max_length=7, validate_default=True)

    _trim_name = field_validator("name", mode="before")(_strip_required_text)
    _normalize_color = field_validator("color", mode="before")(_normalize_color)

    @field_validator("color")
    @classmethod
    def validate_color(cls, value: str | None) -> str:
        if value is None:
            return DEFAULT_TAG_COLOR
        if (
            len(value) != 7
            or not value.startswith("#")
            or any(character not in _HEXADECIMAL_DIGITS for character in value[1:])
        ):
            raise ValueError("color must be a lowercase hexadecimal color such as #64748b")
        return value


class TagUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=50)
    color: str | None = Field(default=None, max_length=7)

    _trim_name = field_validator("name", mode="before")(_strip_required_text)
    _normalize_color = field_validator("color", mode="before")(_normalize_color)

    @field_validator("color")
    @classmethod
    def validate_color(cls, value: str | None) -> str | None:
        if value is not None:
            return TagCreate.validate_color(value)
        return value

    @model_validator(mode="after")
    def validate_partial_update(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one tag field must be provided")

        for field_name in ("name", "color"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class TagResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    color: str
    created_at: datetime
    updated_at: datetime


class TagListResponse(BaseModel):
    items: list[TagResponse]
