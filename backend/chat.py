
import re
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Header

from backend.auth import get_current_user
from backend.cart import check_diet
from database.db import SessionLocal
from database.models import Restaurant, Dish

from mcp_server.server import (
    search_restaurants,
    get_menu,
    add_to_cart,
    view_cart,
    preview_order,
    place_order,
    track_order,
    cancel_order,
)

router = APIRouter()
CHAT_STATE = {}

SPECIFIC_FOODS = {
    "egg", "chicken", "paneer", "prawn", "shrimp",
    "mutton", "fish", "beef", "pork", "crab"
}

CUISINES = {
    "chinese": "chinese",
    "indian": "indian",
    "italian": "italian",
    "south indian": "south indian",
    "north indian": "north indian",
    "mexican": "mexican",
    "thai": "thai",
}


def is_yes(message):
    return message.strip().lower() in {
        "yes", "yes please", "confirm", "confirm order"
    }


def is_no(message):
    return message.strip().lower() in {
        "no", "no thanks", "cancel", "stop"
    }


def normalize(value):
    value = value.lower()
    value = re.sub(r"\bbiryanis\b", "biryani", value)
    value = re.sub(r"\bfries\b", "fry", value)
    value = re.sub(r"\bshrimp\b", "prawn", value)
    return value


def find_quantity(text):
    # Remove budget and delivery-time numbers before reading quantity.
    cleaned = re.sub(
        r"\b(?:under|below|within|budget of)\s*(?:rs\.?\s*)?\d+(?:\.\d+)?",
        " ",
        text.lower()
    )
    cleaned = re.sub(r"\b\d+\s*minutes?\b", " ", cleaned)

    match = re.search(
        r"\b(\d+)\s*(?:x|pieces?|plates?|orders?|portions?|biryanis?)?\b",
        cleaned
    )

    if match:
        return int(match.group(1))

    quantities = {
        "one": 1, "two": 2, "three": 3,
        "four": 4, "five": 5
    }

    for word, number in quantities.items():
        if re.search(rf"\bfor {word}\b", cleaned):
            return number

    return 1


def find_budget(text):
    match = re.search(
        r"(?:under|below|within|budget of)\s*(?:₹|rs\.?\s*)?(\d+(?:\.\d+)?)",
        text.lower()
    )
    return float(match.group(1)) if match else None


def find_dish_candidates(text, city, profile):
    ignored = {
        "order", "something", "please", "want", "get", "me",
        "for", "two", "three", "four", "five", "under",
        "below", "within", "spicy", "arrives", "arrive",
        "minutes", "minute", "that", "in", "a", "an", "the",
        "i", "am", "is", "my", "vegetarian", "food",
        "dinner", "lunch", "light", "nice", "make", "it",
        "to", "office", "no", "peanuts", "allergic",
        "allergy", "add", "added", "cart", "of", "and",
        "the", "please", "rs", "rupees", "budget",
        "biryanis", "portions", "plates", "under",
    }

    normalized = normalize(text)
    words = set(re.findall(r"[a-z]+", normalized))
    keywords = words - ignored

    if not keywords:
        return [], False

    requested_specific = keywords.intersection(SPECIFIC_FOODS)
    candidates = []
    blocked = False

    with SessionLocal() as db:
        restaurants = (
            db.query(Restaurant)
            .filter(
                Restaurant.city.ilike(city),
                Restaurant.is_open.is_(True)
            )
            .all()
        )

        for restaurant in restaurants:
            dishes = (
                db.query(Dish)
                .filter(Dish.restaurant_id == restaurant.id)
                .all()
            )

            for dish in dishes:
                dish_words = set(
                    re.findall(r"[a-z]+", normalize(dish.name))
                )

                # Never replace an explicitly requested food with
                # a different food just because some words overlap.
                if requested_specific and not requested_specific.issubset(dish_words):
                    continue

                overlap = keywords.intersection(dish_words)

                if not overlap:
                    continue

                if len(keywords) >= 2 and len(overlap) < 2:
                    continue

                # Always apply diet and allergen checks before selection.
                if not check_diet(dish, profile):
                    blocked = True
                    continue

                candidates.append({
                    "id": dish.id,
                    "name": dish.name,
                    "price": float(dish.price),
                    "prep_minutes": dish.prep_minutes or 0,
                    "spice_level": dish.spice_level or 0,
                    "restaurant_id": restaurant.id,
                    "restaurant": restaurant.name,
                    "rating": restaurant.rating or 0,
                    "cuisine": restaurant.cuisine,
                })

    candidates.sort(
        key=lambda item: (
            -len(
                keywords.intersection(
                    set(re.findall(r"[a-z]+", normalize(item["name"])))
                )
            ),
            -item["rating"],
            item["price"]
        )
    )

    return candidates, blocked


def find_cuisine_options(text, city, profile):
    requested_cuisine = None

    for cuisine in CUISINES:
        if cuisine in text.lower():
            requested_cuisine = cuisine
            break

    if not requested_cuisine:
        return None, False

    safe = []
    blocked = False

    with SessionLocal() as db:
        restaurants = (
            db.query(Restaurant)
            .filter(
                Restaurant.city.ilike(city),
                Restaurant.is_open.is_(True),
                Restaurant.cuisine.ilike(f"%{requested_cuisine}%")
            )
            .all()
        )

        for restaurant in restaurants:
            dishes = (
                db.query(Dish)
                .filter(Dish.restaurant_id == restaurant.id)
                .all()
            )

            for dish in dishes:
                if not check_diet(dish, profile):
                    blocked = True
                    continue

                safe.append({
                    "id": dish.id,
                    "name": dish.name,
                    "price": float(dish.price),
                    "prep_minutes": dish.prep_minutes or 0,
                    "spice_level": dish.spice_level or 0,
                    "restaurant_id": restaurant.id,
                    "restaurant": restaurant.name,
                    "rating": restaurant.rating or 0,
                    "cuisine": restaurant.cuisine,
                })

    safe.sort(key=lambda x: (-x["rating"], x["price"]))
    return safe, blocked


def find_jain_options(city, profile):
    options = []

    with SessionLocal() as db:
        restaurants = (
            db.query(Restaurant)
            .filter(
                Restaurant.city.ilike(city),
                Restaurant.is_open.is_(True)
            )
            .all()
        )

        for restaurant in restaurants:
            dishes = (
                db.query(Dish)
                .filter(
                    Dish.restaurant_id == restaurant.id,
                    Dish.jain_friendly.is_(True)
                )
                .all()
            )

            for dish in dishes:
                if not check_diet(dish, profile):
                    continue

                options.append({
                    "id": dish.id,
                    "name": dish.name,
                    "price": float(dish.price),
                    "prep_minutes": dish.prep_minutes or 0,
                    "spice_level": dish.spice_level or 0,
                    "restaurant_id": restaurant.id,
                    "restaurant": restaurant.name,
                    "rating": restaurant.rating or 0,
                    "cuisine": restaurant.cuisine,
                })

    options.sort(
        key=lambda x: (
            x["price"],
            -x["rating"],
            x["prep_minutes"]
        )
    )
    return options


def create_preview(ctx, state):
    result = preview_order(ctx)

    state["awaiting_confirmation"] = True
    state["awaiting_high_value_confirmation"] = bool(
        result["requires_extra_confirmation"]
    )

    reply = f"Your order preview from {result['restaurant']}:\n"

    for item in result["items"]:
        reply += (
            f"- {item['name']} x {item['quantity']}: "
            f"Rs. {item['subtotal']}\n"
        )

    reply += f"\nTotal: Rs. {result['total']}\n"

    if result["requires_extra_confirmation"]:
        reply += (
            "This order exceeds Rs. 2,000. "
            "You will need to confirm twice before it is placed.\n"
        )

    reply += "Reply YES to confirm or NO to cancel."

    return {"reply": reply, "preview": result}


def add_candidate_and_preview(candidate, quantity, ctx, state):
    add_to_cart(
        dish_id=candidate["id"],
        quantity=quantity,
        ctx=ctx
    )

    state["restaurant_id"] = candidate["restaurant_id"]

    # Every food-ordering request gets a preview and explicit confirmation.
    return create_preview(ctx, state)


@router.post("/api/chat")
def chat(
    payload: dict,
    authorization: str = Header(default=""),
    user: dict = Depends(get_current_user),
):
    message = str(payload.get("message", "")).strip()

    if not message:
        return {"reply": "Please tell me what you would like to eat."}

    text = normalize(message)
    user_id = user["user_id"]

    ctx = SimpleNamespace(
        headers={"authorization": authorization}
    )

    state = CHAT_STATE.setdefault(user_id, {
        "restaurant_id": None,
        "awaiting_confirmation": False,
        "awaiting_high_value_confirmation": False,
        "last_order_id": None,
    })

    try:
        # First confirmation.
        if state["awaiting_confirmation"]:
            if is_no(message):
                state["awaiting_confirmation"] = False
                state["awaiting_high_value_confirmation"] = False
                return {"reply": "Order cancelled. Nothing has been placed."}

            if is_yes(message):
                if state["awaiting_high_value_confirmation"]:
                    state["awaiting_confirmation"] = False
                    return {
                        "reply": (
                            "First confirmation received. "
                            "This order exceeds Rs. 2,000. "
                            "Reply YES again for the additional confirmation "
                            "or NO to cancel."
                        )
                    }

                result = place_order(
                    confirmed=True,
                    high_value_confirmed=False,
                    ctx=ctx
                )

                state["awaiting_confirmation"] = False
                state["last_order_id"] = result["order_id"]

                return {
                    "reply": (
                        f"Order #{result['order_id']} placed successfully! "
                        f"Total: Rs. {result['total']}."
                    )
                }

            return {"reply": "Please reply YES to confirm or NO to cancel."}

        # Additional confirmation for high-value orders.
        if state["awaiting_high_value_confirmation"]:
            if is_no(message):
                state["awaiting_high_value_confirmation"] = False
                return {"reply": "Order cancelled. Nothing was placed."}

            if is_yes(message):
                result = place_order(
                    confirmed=True,
                    high_value_confirmed=True,
                    ctx=ctx
                )

                state["awaiting_high_value_confirmation"] = False
                state["last_order_id"] = result["order_id"]

                return {
                    "reply": (
                        f"Order #{result['order_id']} placed successfully! "
                        f"Total: Rs. {result['total']}."
                    )
                }

            return {
                "reply": "Please reply YES for the additional confirmation or NO to cancel."
            }

        # General clarification.
        if text in {
            "i want to order food", "order food",
            "start ordering", "i want food",
            "something nice", "something",
            "anything", "surprise me",
        }:
            return {
                "reply": (
                    "What dish or cuisine would you prefer? "
                    "For example, paneer biryani, dosa, pizza or Chinese food."
                )
            }

        if text in {
            "make it two", "make it 2",
            "make it three", "make it 3"
        }:
            return {
                "reply": "Which dish would you like two or three portions of?"
            }

        # Explicit cart view.
        if any(phrase in text for phrase in [
            "show my cart", "view cart", "check my cart",
            "what is in my cart", "display cart",
        ]):
            result = view_cart(ctx)

            if not result["items"]:
                return {"reply": "Your cart is empty."}

            return {
                "reply": f"Your cart: {result['items']}\nTotal: Rs. {result['total']}"
            }

        # Checkout.
        if any(phrase in text for phrase in [
            "checkout", "preview order",
            "preview my order", "place order",
        ]):
            return create_preview(ctx, state)

        # Track order.
        if "track" in text or "order status" in text:
            match = re.search(r"\b\d+\b", message)
            order_id = int(match.group()) if match else state["last_order_id"]

            if not order_id:
                return {"reply": "Please provide your order ID."}

            result = track_order(order_id, ctx)

            return {
                "reply": (
                    f"Order #{order_id}: {result['status']}. "
                    f"Total: Rs. {result['total']}."
                )
            }

        # Cancel order.
        if "cancel order" in text:
            match = re.search(r"\b\d+\b", message)
            order_id = int(match.group()) if match else state["last_order_id"]

            if not order_id:
                return {"reply": "Please provide your order ID."}

            result = cancel_order(order_id, ctx)
            return {"reply": f"Order #{order_id}: {result['status']}."}

        # Restaurant discovery.
        if any(phrase in text for phrase in [
            "show restaurants", "list restaurants",
            "restaurant options", "show options",
        ]):
            result = search_restaurants(city=user["city"], ctx=ctx)
            options = [
                r for r in result["restaurants"]
                if r["is_open"]
            ]

            if not options:
                return {"reply": "No open restaurants found in your city."}

            return {
                "reply": "Open restaurants: " + ", ".join(
                    r["name"] for r in options[:10]
                )
            }

        # Selected restaurant.
        restaurants_result = search_restaurants(
            city=user["city"],
            ctx=ctx
        )

        matched = next(
            (
                r for r in restaurants_result["restaurants"]
                if r["name"].lower() in text and r["is_open"]
            ),
            None
        )

        if matched:
            state["restaurant_id"] = matched["id"]
            menu = get_menu(matched["id"], ctx)

            return {
                "reply": f"Menu for {matched['name']}. Choose a dish.",
                "menu": menu["dishes"][:20]
            }

        if "menu" in text or "show dishes" in text:
            if not state["restaurant_id"]:
                return {"reply": "Please choose a restaurant first."}

            menu = get_menu(state["restaurant_id"], ctx)
            return {
                "reply": f"Menu for {menu['restaurant_name']}.",
                "menu": menu["dishes"][:20]
            }

        quantity = find_quantity(text)

        if quantity < 1 or quantity > 20:
            return {"reply": "Quantity must be between 1 and 20."}

        budget = find_budget(text)

        # Cuisine-only requests need allergen-safe options.
        cuisine_options, cuisine_blocked = find_cuisine_options(
            text, user["city"], user
        )

        if cuisine_options is not None:
            if not cuisine_options:
                if cuisine_blocked:
                    return {
                        "reply": (
                            "I found dishes in that cuisine, but they contain "
                            "your declared allergens or violate your dietary "
                            "restrictions. I will not add them. "
                            "Would you like a safe alternative?"
                        )
                    }

                return {"reply": "No matching open restaurants were found for that cuisine."}

            if budget is not None:
                cuisine_options = [
                    x for x in cuisine_options
                    if x["price"] * quantity <= budget
                ]

            if not cuisine_options:
                return {"reply": "No safe dishes fit that budget. Would you like to increase it?"}

            choices = cuisine_options[:5]
            return {
                "reply": (
                    "I found these options that pass your dietary and allergen checks:\n"
                    + "\n".join(
                        f"- {x['name']} at {x['restaurant']} (Rs. {x['price']})"
                        for x in choices
                    )
                    + "\nPlease tell me which dish you would like."
                ),
                "options": choices
            }

        # Jain meal requests without a named dish.
        if "jain" in text and not any(
            food in text for food in SPECIFIC_FOODS
        ):
            options = find_jain_options(user["city"], user)

            if not options:
                return {
                    "reply": "I couldn't find a Jain-friendly dish in an open restaurant. Would you like another cuisine?"
                }

            if budget is not None:
                options = [
                    x for x in options
                    if x["price"] * quantity <= budget
                ]

            if not options:
                return {"reply": "No Jain-friendly dishes fit that budget. Would you like to increase it?"}

            best = options[0]
            return add_candidate_and_preview(best, quantity, ctx, state)

        # Exact dish matching and safety checks.
        candidates, blocked = find_dish_candidates(
            text, user["city"], user
        )

        if not candidates:
            if blocked:
                return {
                    "reply": (
                        "I found the requested dish, but it violates your "
                        "dietary or allergen restrictions. I will not add it "
                        "to your cart. Would you like a safe alternative?"
                    )
                }

            return {
                "reply": (
                    "I couldn't find a matching safe dish in the open "
                    "restaurants in your city. Please try another dish "
                    "or tell me a cuisine."
                )
            }

        if budget is not None:
            candidates = [
                x for x in candidates
                if x["price"] * quantity <= budget
            ]

            if not candidates:
                return {
                    "reply": (
                        f"No matching dish fits your Rs. {budget:.0f} "
                        "budget for that quantity. Would you like to "
                        "increase your budget?"
                    )
                }

        if "spicy" in text:
            spicy = [
                x for x in candidates
                if x["spice_level"] >= 3
            ]
            if spicy:
                candidates = spicy

        best = candidates[0]

        return add_candidate_and_preview(
            best, quantity, ctx, state
        )

    except Exception as exc:
        return {
            "reply": f"I couldn't complete that request: {str(exc)}"
        }
