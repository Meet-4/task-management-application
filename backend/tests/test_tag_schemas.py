import pytest
from pydantic import ValidationError

from app.schemas.tag import DEFAULT_TAG_COLOR, TagCreate, TagUpdate


def test_create_trims_names_and_defaults_the_color() -> None:
    payload = TagCreate.model_validate({"name": "  Urgent  "})

    assert payload.name == "Urgent"
    assert payload.color == DEFAULT_TAG_COLOR

    colored = TagCreate.model_validate({"name": "Urgent", "color": "#AB12CD"})
    assert colored.color == "#ab12cd"


@pytest.mark.parametrize(
    ("payload", "match"),
    (
        ({"name": "   "}, "String should have at least 1 character"),
        ({"name": "x" * 51}, "String should have at most 50 character"),
        ({"name": "Valid", "color": "#12CD"}, "color must be a lowercase"),
        ({"name": "Valid", "color": "#12CDE"}, "color must be a lowercase"),
        ({"name": "Valid", "color": "#12CDG"}, "color must be a lowercase"),
        ({"name": "Valid", "color": "12abcd"}, "color must be a lowercase"),
        ({"name": "Valid", "unexpected": True}, "Extra inputs are not permitted"),
    ),
)
def test_create_rejects_invalid_values(payload: dict[str, object], match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        TagCreate.model_validate(payload)


def test_update_requires_at_least_one_field_and_rejects_nulls() -> None:
    with pytest.raises(ValidationError, match="at least one tag field"):
        TagUpdate.model_validate({})

    with pytest.raises(ValidationError, match="name cannot be null"):
        TagUpdate.model_validate({"name": None})

    with pytest.raises(ValidationError, match="color cannot be null"):
        TagUpdate.model_validate({"color": None})


def test_update_accepts_partial_changes() -> None:
    renamed = TagUpdate.model_validate({"name": "  Focus  "})
    recolored = TagUpdate.model_validate({"color": "#1E9FFF"})

    assert renamed.name == "Focus"
    assert renamed.color is None
    assert recolored.color == "#1e9fff"
    assert recolored.name is None


def test_update_rejects_invalid_values() -> None:
    with pytest.raises(ValidationError, match="color must be a lowercase"):
        TagUpdate.model_validate({"color": "#GGGGGG"})

    with pytest.raises(ValidationError):
        TagUpdate.model_validate({"name": "x" * 51})
