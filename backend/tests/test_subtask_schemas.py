import pytest
from pydantic import ValidationError

from app.schemas.subtask import SubtaskCreate, SubtaskUpdate


def test_create_trims_titles_and_allows_optional_position() -> None:
    payload = SubtaskCreate.model_validate({"title": "  Draft the summary  "})

    assert payload.title == "Draft the summary"
    assert payload.position is None

    positioned = SubtaskCreate.model_validate({"title": "Step", "position": 4})
    assert positioned.position == 4


@pytest.mark.parametrize(
    "payload",
    (
        {"title": "   "},
        {"title": "x" * 201},
        {"title": "Valid", "position": -1},
        {"title": "Valid", "position": "zero"},
        {"title": "Valid", "unexpected": 1},
        {},
    ),
)
def test_create_rejects_invalid_values(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SubtaskCreate.model_validate(payload)


def test_update_requires_at_least_one_field_and_rejects_nulls() -> None:
    with pytest.raises(ValidationError, match="at least one subtask field"):
        SubtaskUpdate.model_validate({})

    with pytest.raises(ValidationError, match="title cannot be null"):
        SubtaskUpdate.model_validate({"title": None})

    with pytest.raises(ValidationError, match="position cannot be null"):
        SubtaskUpdate.model_validate({"position": None})

    with pytest.raises(ValidationError, match="is_done cannot be null"):
        SubtaskUpdate.model_validate({"is_done": None})


def test_update_accepts_partial_changes() -> None:
    toggled = SubtaskUpdate.model_validate({"is_done": True})
    moved = SubtaskUpdate.model_validate({"position": 3})
    renamed = SubtaskUpdate.model_validate({"title": "  Rewrite  "})

    assert toggled.is_done is True
    assert moved.position == 3
    assert renamed.title == "Rewrite"


def test_update_rejects_invalid_values() -> None:
    with pytest.raises(ValidationError):
        SubtaskUpdate.model_validate({"title": "x" * 201})

    with pytest.raises(ValidationError):
        SubtaskUpdate.model_validate({"position": -2})

    with pytest.raises(ValidationError):
        SubtaskUpdate.model_validate({"is_done": "maybe"})
