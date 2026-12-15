"""Egységtesztek az üzleti logikára (Flask nélkül)."""
import pytest

from app.inventory import ValidationError, apply_movement, summarize, validate_product


def test_validate_product_ok():
    data = validate_product({"name": "  Anya M6 ", "quantity": "5", "unit_price": 3})
    assert data == {"name": "Anya M6", "quantity": 5, "unit_price": 3.0, "min_stock": 0}


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"name": "", "quantity": 1, "unit_price": 1},
        {"name": "x", "quantity": -1, "unit_price": 1},
        {"name": "x", "quantity": "abc", "unit_price": 1},
        {"name": "x", "quantity": True, "unit_price": 1},
        {"name": "x" * 101, "quantity": 1, "unit_price": 1},
        {"name": "x", "quantity": 1},
    ],
)
def test_validate_product_rejects_bad_input(payload):
    with pytest.raises(ValidationError):
        validate_product(payload)


def test_validate_partial_only_returns_given_fields():
    assert validate_product({"unit_price": 9}, partial=True) == {"unit_price": 9.0}


def test_apply_movement():
    assert apply_movement(10, 5) == 15
    assert apply_movement(10, -10) == 0


@pytest.mark.parametrize("delta", [0, -11, None, 1.5, True])
def test_apply_movement_rejects(delta):
    with pytest.raises(ValidationError):
        apply_movement(10, delta)


def test_summarize():
    products = [
        {"name": "A", "quantity": 10, "unit_price": 2.5, "min_stock": 5},
        {"name": "B", "quantity": 1, "unit_price": 100, "min_stock": 2},
    ]
    assert summarize(products) == {
        "product_count": 2,
        "total_quantity": 11,
        "total_value": 125.0,
        "low_stock": ["B"],
    }


def test_summarize_empty():
    assert summarize([])["total_value"] == 0
