"""Validated task API request, query, and response schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from app.models import TaskPriority, TaskRecurrence, TaskStatus


class TaskSortBy(StrEnum):
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    DUE_AT = "due_at"
    TITLE = "title"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


def task_entity_tag(task_id: UUID, version: int) -> str:
    """Return the opaque strong validator for one task representation."""

    return f'"task:{task_id}:v{version}"'


def _strip_required_text(value: object) -> object:
    if isinstance(value, str):
        return value.strip()
    return value


def _strip_optional_description(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


def _strip_optional_email(value: object) -> object:
    """Trim assignment emails and map blank input to "no assignee" (None)."""

    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


def _aware_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime values must include a timezone offset")
    return value.astimezone(UTC)


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    status: TaskStatus = TaskStatus.TODO
    priority: TaskPriority = TaskPriority.MEDIUM
    recurrence: TaskRecurrence = TaskRecurrence.NONE
    due_at: datetime | None = None
    remind_me: bool = False
    assignee_email: str | None = Field(default=None, max_length=320)

    _trim_title = field_validator("title", mode="before")(_strip_required_text)
    _trim_description = field_validator("description", mode="before")(_strip_optional_description)
    _validate_due_at = field_validator("due_at")(_aware_utc)
    _trim_assignee_email = field_validator("assignee_email", mode="before")(_strip_optional_email)


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    recurrence: TaskRecurrence | None = None
    due_at: datetime | None = None
    remind_me: bool | None = None
    assignee_email: str | None = Field(default=None, max_length=320)

    _trim_title = field_validator("title", mode="before")(_strip_required_text)
    _trim_description = field_validator("description", mode="before")(_strip_optional_description)
    _validate_due_at = field_validator("due_at")(_aware_utc)
    _trim_assignee_email = field_validator("assignee_email", mode="before")(_strip_optional_email)

    @model_validator(mode="after")
    def validate_partial_update(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one task field must be provided")

        for field_name in ("title", "status", "priority", "recurrence"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class TaskQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    due_from: datetime | None = None
    due_to: datetime | None = None
    search: str | None = Field(default=None, min_length=1, max_length=100)
    tag_id: UUID | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    sort_by: TaskSortBy = TaskSortBy.UPDATED_AT
    sort_order: SortOrder = SortOrder.DESC

    _trim_search = field_validator("search", mode="before")(_strip_required_text)
    _validate_due_dates = field_validator("due_from", "due_to")(_aware_utc)

    @model_validator(mode="after")
    def validate_due_range(self) -> Self:
        if self.due_from is not None and self.due_to is not None and self.due_from > self.due_to:
            raise ValueError("due_from must be earlier than or equal to due_to")
        return self


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    assignee_id: UUID | None = None
    assignee_email: str | None = None
    title: str
    description: str | None
    status: TaskStatus
    priority: TaskPriority
    recurrence: TaskRecurrence
    due_at: datetime | None
    deleted_at: datetime | None
    remind_me: bool
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def etag(self) -> str:
        """Expose the item's validator so list results can be mutated safely."""

        return task_entity_tag(self.id, self.version)


class TaskUpdateResponse(TaskResponse):
    """Task representation returned by PATCH, including regeneration info."""

    next_task_id: UUID | None = None


class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    pages: int = Field(ge=0)


class DueTodayDigestResponse(BaseModel):
    """Summary of one cron-triggered due-today digest delivery."""

    task_count: int = Field(ge=0)
    emailed: bool
