import pytest
from pydantic import ValidationError
from types import SimpleNamespace

from backend.cart import check_diet, AddToCartRequest
from backend.orders import PlaceOrderRequest


def make_dish(veg_type="veg", jain_friendly=True, allergens=None):
    import json
    return SimpleNamespace(
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        allergens=json.dumps(allergens or [])
    )


def make_profile(diet="veg", allergens=None):
    return {
        "diet": diet,
        "allergens": allergens or [],
        "user_id": "test-user"
    }


def test_vegetarian_accepts_vegetarian_dish():
    assert check_diet(
        make_dish("veg"),
        make_profile("veg")
    ) is True


def test_vegetarian_rejects_nonvegetarian_dish():
    assert check_diet(
        make_dish("nonveg"),
        make_profile("veg")
    ) is False


def test_jain_accepts_jain_friendly_dish():
    assert check_diet(
        make_dish("veg", True),
        make_profile("jain")
    ) is True


def test_jain_rejects_non_jain_dish():
    assert check_diet(
        make_dish("veg", False),
        make_profile("jain")
    ) is False


def test_eggetarian_rejects_nonvegetarian_dish():
    assert check_diet(
        make_dish("nonveg"),
        make_profile("eggetarian")
    ) is False


def test_allergen_restriction_is_case_insensitive():
    assert check_diet(
        make_dish("veg", allergens=["Milk"]),
        make_profile("veg", ["milk"])
    ) is False


def test_dish_without_restricted_allergen_is_accepted():
    assert check_diet(
        make_dish("veg", allergens=["Wheat"]),
        make_profile("veg", ["milk"])
    ) is True


def test_cart_quantity_accepts_valid_value():
    request = AddToCartRequest(dish_id="D0101", quantity=2)
    assert request.quantity == 2


@pytest.mark.parametrize("quantity", [0, -1, 21, 100])
def test_cart_rejects_invalid_quantity(quantity):
    with pytest.raises(ValidationError):
        AddToCartRequest(dish_id="D0101", quantity=quantity)


def test_order_requires_confirmation_by_default():
    request = PlaceOrderRequest()
    assert request.confirmed is False
    assert request.high_value_confirmed is False


def test_order_accepts_explicit_confirmation():
    request = PlaceOrderRequest(
        confirmed=True,
        high_value_confirmed=True
    )
    assert request.confirmed is True
