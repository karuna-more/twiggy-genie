from fastapi.staticfiles import StaticFiles
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import text

from database.db import get_db
from database.models import Restaurant, Dish
from backend.auth import UserProfile, create_token

app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food ordering backend",
    version="1.0.0"
)


from fastapi.responses import FileResponse

@app.get("/")
def home():
    frontend_file = Path(__file__).resolve().parent.parent / "frontend" / "index.html"
    return FileResponse(frontend_file)


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "healthy", "database": "connected"}


@app.post("/api/eval/token")
def generate_eval_token(profile: UserProfile):
    token = create_token(profile)
    return {"token": token}


@app.get("/api/restaurants")
def search_restaurants(
    city: str = Query(..., min_length=1),
    db: Session = Depends(get_db)
):
    restaurants = (
        db.query(Restaurant)
        .filter(Restaurant.city.ilike(city))
        .all()
    )

    return {
        "count": len(restaurants),
        "restaurants": [
            {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "rating": r.rating,
                "is_open": r.is_open,
                "price_band": r.price_band
            }
            for r in restaurants
        ]
    }


@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    db: Session = Depends(get_db)
):
    restaurant = (
        db.query(Restaurant)
        .filter(Restaurant.id == restaurant_id)
        .first()
    )

    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")

    dishes = (
        db.query(Dish)
        .filter(Dish.restaurant_id == restaurant_id)
        .all()
    )

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city
        },
        "count": len(dishes),
        "menu": [
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "rating": d.rating
            }
            for d in dishes
        ]
    }

from backend.auth import get_current_user


@app.get("/api/eval/profile")
def get_profile(user: dict = Depends(get_current_user)):
    return {
        "authenticated": True,
        "profile": user
    }

from backend.cart import router as cart_router

app.include_router(cart_router)

from backend.orders import router as orders_router

app.include_router(orders_router)

from contextlib import asynccontextmanager
from mcp_server.server import mcp


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        yield


app.router.lifespan_context = lifespan

mcp_app = mcp.streamable_http_app(
    streamable_http_path="/"
)

app.mount("/mcp", mcp_app)

from backend.chat import router as chat_router

app.include_router(chat_router)

frontend_path = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=str(frontend_path), html=True), name="frontend")