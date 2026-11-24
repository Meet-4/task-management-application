from enum import Enum as PythonEnum
from enum import StrEnum


class TaskStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class TaskPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskRecurrence(StrEnum):
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


def enum_values(enum_class: type[PythonEnum]) -> list[str]:
    """Persist enum values rather than Python member names."""

    return [str(member.value) for member in enum_class]
