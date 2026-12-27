import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database.db import get_db
from database.models import Cart, CartItem, Dish, Restaurant
from backend.auth import get_current_user

router = APIRouter(prefix="/api/cart", tags=["Shopping Cart"])


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


def check_diet(dish, profile):
    diet = profile["diet"]
    allergens = json.loads(dish.allergens or "[]")

    if diet == "veg" and dish.veg_type != "veg":
        return False

    if diet == "jain" and (
        dish.veg_type != "veg" or not dish.jain_friendly
    ):
        return False

    if diet == "eggetarian" and dish.veg_type == "nonveg":
        return False

    restricted = {a.lower() for a in profile.get("allergens", [])}
    dish_allergens = {a.lower() for a in allergens}

    if restricted.intersection(dish_allergens):
        return False

    return True


def get_or_create_cart(db, user_id):
    cart = (
        db.query(Cart)
        .filter(Cart.user_id == user_id, Cart.status == "active")
        .first()
    )

    if not cart:
        cart = Cart(user_id=user_id, status="active")
        db.add(cart)
        db.commit()
        db.refresh(cart)

    return cart


@router.post("/items")
def add_to_cart(
    request: AddToCartRequest,
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dish = db.query(Dish).filter(Dish.id == request.dish_id).first()

    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found")

    restaurant = (
        db.query(Restaurant)
        .filter(Restaurant.id == dish.restaurant_id)
        .first()
    )

    if not restaurant or not restaurant.is_open:
        raise HTTPException(
            status_code=400,
            detail="Restaurant is closed and cannot accept orders"
        )

    if not check_diet(dish, user):
        raise HTTPException(
            status_code=400,
            detail="Dish violates your dietary or allergen restrictions"
        )

    cart = get_or_create_cart(db, user["user_id"])

    existing_restaurant_ids = (
        db.query(Dish.restaurant_id)
        .join(CartItem, CartItem.dish_id == Dish.id)
        .filter(CartItem.cart_id == cart.id)
        .distinct()
        .all()
    )

    if any(
        restaurant_id != dish.restaurant_id
        for (restaurant_id,) in existing_restaurant_ids
    ):
        raise HTTPException(
            status_code=400,
            detail="Your cart already contains items from another restaurant. Please clear your cart before switching restaurants."
        )

    existing_item = (
        db.query(CartItem)
        .filter(
            CartItem.cart_id == cart.id,
            CartItem.dish_id == dish.id
        )
        .first()
    )

    if existing_item:
        existing_item.quantity += request.quantity
    else:
        db.add(CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=request.quantity
        ))

    db.commit()

    return {
        "message": "Item added to cart",
        "dish_id": dish.id,
        "quantity_added": request.quantity
    }


@router.get("")
def view_cart(
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    cart = (
        db.query(Cart)
        .filter(Cart.user_id == user["user_id"], Cart.status == "active")
        .first()
    )

    if not cart:
        return {
            "items": [],
            "total": 0,
            "message": "Your cart is empty"
        }

    items = (
        db.query(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .filter(CartItem.cart_id == cart.id)
        .all()
    )

    result = []
    total = 0

    for cart_item, dish in items:
        subtotal = dish.price * cart_item.quantity
        total += subtotal

        result.append({
            "dish_id": dish.id,
            "name": dish.name,
            "quantity": cart_item.quantity,
            "unit_price": dish.price,
            "subtotal": round(subtotal, 2)
        })

    return {
        "cart_id": cart.id,
        "items": result,
        "total": round(total, 2)
    }
