
import uuid
from datetime import datetime
import time
import math

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.db import get_db, SessionLocal
from database.models import Cart, CartItem, Dish, Restaurant, Order, OrderItem
from backend.auth import get_current_user

router = APIRouter(prefix="/api/orders", tags=["Orders"])


class PlaceOrderRequest(BaseModel):
    confirmed: bool = False
    high_value_confirmed: bool = False



def calculate_order_eta(db, order, user):
    order_items = db.query(OrderItem, Dish).join(
        Dish, OrderItem.dish_id == Dish.id
    ).filter(OrderItem.order_id == order.id).all()

    restaurant = db.query(Restaurant).filter(
        Restaurant.id == order.restaurant_id
    ).first()

    prep_minutes = max(
        (dish.prep_minutes or 0 for item, dish in order_items),
        default=0
    )

    result = {
        "prep_minutes": prep_minutes,
        "travel_minutes": None,
        "total_eta_minutes": None,
        "eta_type": "unavailable"
    }

    if (
        restaurant
        and restaurant.lat is not None
        and restaurant.lng is not None
        and user.get("delivery_lat") is not None
        and user.get("delivery_lng") is not None
    ):
        lat1 = math.radians(restaurant.lat)
        lon1 = math.radians(restaurant.lng)
        lat2 = math.radians(user["delivery_lat"])
        lon2 = math.radians(user["delivery_lng"])

        dlat = lat2 - lat1
        dlon = lon2 - lon1

        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(lat1) * math.cos(lat2)
            * math.sin(dlon / 2) ** 2
        )

        distance_km = 6371 * 2 * math.atan2(
            math.sqrt(a), math.sqrt(1 - a)
        )

        travel_minutes = math.ceil((distance_km / 20) * 60)

        result.update({
            "distance_km": round(distance_km, 2),
            "travel_minutes": travel_minutes,
            "total_eta_minutes": prep_minutes + travel_minutes,
            "eta_type": "estimated"
        })

    return result


def get_user_cart(db, user_id):
    cart = db.query(Cart).filter(
        Cart.user_id == user_id,
        Cart.status == "active"
    ).first()

    if not cart:
        raise HTTPException(status_code=400, detail="Cart is empty")

    items = db.query(CartItem, Dish).join(
        Dish, CartItem.dish_id == Dish.id
    ).filter(CartItem.cart_id == cart.id).all()

    if not items:
        raise HTTPException(status_code=400, detail="Cart is empty")

    return cart, items


@router.get("/preview")
def preview_order(
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    cart, items = get_user_cart(db, user["user_id"])

    result = []
    total = 0

    for cart_item, dish in items:
        restaurant = db.query(Restaurant).filter(
            Restaurant.id == dish.restaurant_id
        ).first()

        if not restaurant or not restaurant.is_open:
            raise HTTPException(
                status_code=400,
                detail=f"Restaurant for {dish.name} is closed"
            )

        subtotal = dish.price * cart_item.quantity
        total += subtotal

        result.append({
            "dish_id": dish.id,
            "name": dish.name,
            "quantity": cart_item.quantity,
            "price": dish.price,
            "subtotal": round(subtotal, 2)
        })

    return {
        "items": result,
        "total": round(total, 2),
        "requires_confirmation": True,
        "requires_extra_confirmation": total > 2000,
        "message": "Review your order before placing it."
    }


@router.post("/place")

def place_order(
    request: PlaceOrderRequest,
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit order confirmation is required"
        )

    cart, items = get_user_cart(db, user["user_id"])

    total = sum(dish.price * item.quantity for item, dish in items)

    if total > 2000 and not request.high_value_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Additional confirmation required for orders above ₹2000"
        )

    # Get all restaurant IDs in the cart.
    restaurant_ids = {dish.restaurant_id for cart_item, dish in items}

    # A single order can contain items from only one restaurant.
    if len(restaurant_ids) != 1:
        raise HTTPException(
            status_code=400,
            detail="All items in the cart must belong to the same restaurant"
        )

    restaurant_id = next(iter(restaurant_ids))

    # Verify that the restaurant exists and is open.
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == restaurant_id
    ).first()

    if not restaurant or not restaurant.is_open:
        raise HTTPException(
            status_code=400,
            detail="This restaurant is closed and cannot accept orders"
        )

    try:
        order = Order(
    user_id=user["user_id"],
    restaurant_id=restaurant_id,
    status="placed",
    total=total,
    delivery_address=user.get("address") or "Address not provided",
    created_at=datetime.utcnow().isoformat()
)

        db.add(order)
        db.flush()

        # Add all cart items to the order.
        for cart_item, dish in items:
            db.add(OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                quantity=cart_item.quantity,
                unit_price=dish.price
            ))

        # Mark cart as ordered.
        cart.status = "ordered"

        db.commit()
        db.refresh(order)

        return {
            "message": "Order placed successfully",
            "order_id": order.id,
            "status": order.status,
            "total": round(order.total, 2)
        }

    except Exception:
        db.rollback()
        raise


@router.get("/{order_id}")
def track_order(
    order_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        numeric_id = int(order_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid order ID")

    order = db.query(Order).filter(
        Order.id == numeric_id,
        Order.user_id == user["user_id"]
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    items = db.query(OrderItem, Dish).join(
        Dish, OrderItem.dish_id == Dish.id
    ).filter(OrderItem.order_id == order.id).all()

    return {
        "order_id": order.id,
        "status": order.status,
        "total": order.total,
        "eta": calculate_order_eta(db, order, user),
        "items": [
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": item.quantity,
                "price": item.unit_price
            }
            for item, dish in items
        ]
    }


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        numeric_id = int(order_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid order ID")

    order = db.query(Order).filter(
        Order.id == numeric_id,
        Order.user_id == user["user_id"]
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != "placed":
        raise HTTPException(
            status_code=400,
            detail="This order cannot be cancelled"
        )

    order.status = "cancelled"
    db.commit()

    return {
        "message": "Order cancelled successfully",
        "order_id": order.id,
        "status": order.status
    }



# Automatic order lifecycle simulator
def run_order_lifecycle(order_id: int):
    stages = [
        "confirmed",
        "preparing",
        "ready",
        "out_for_delivery",
        "delivered"
    ]

    for stage in stages:
        time.sleep(3)

        db = SessionLocal()
        try:
            order = db.query(Order).filter(Order.id == order_id).first()

            if not order or order.status in ("cancelled", "delivered"):
                return

            order.status = stage
            db.commit()
        finally:
            db.close()


@router.post("/{order_id}/simulate")
def simulate_order(
    order_id: str,
    background_tasks: BackgroundTasks,
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        numeric_id = int(order_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid order ID")

    order = db.query(Order).filter(
        Order.id == numeric_id,
        Order.user_id == user["user_id"]
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != "placed":
        raise HTTPException(
            status_code=400,
            detail="Only newly placed orders can be simulated"
        )

    background_tasks.add_task(run_order_lifecycle, numeric_id)

    return {
        "message": "Order lifecycle simulation started",
        "order_id": numeric_id,
        "status": order.status,
        "next_status": "confirmed",
        "update_interval_seconds": 3
    }
