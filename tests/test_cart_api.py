import json
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.db import Base, get_db
from database.models import Restaurant, Dish
from backend.main import app
from backend.auth import UserProfile, create_token, TOKENS


@pytest.fixture
def cart_api():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    TestingSession = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine
    )

    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    token = create_token(
        UserProfile(city="Pune", diet="veg", allergens=[])
    )

    with TestingSession() as db:
        db.add_all([
            Restaurant(
                id="R_TEST_1",
                name="Test Restaurant One",
                city="Pune",
                is_open=True
            ),
            Restaurant(
                id="R_TEST_2",
                name="Test Restaurant Two",
                city="Pune",
                is_open=True
            ),
            Restaurant(
                id="R_TEST_CLOSED",
                name="Closed Restaurant",
                city="Pune",
                is_open=False
            )
        ])

        db.flush()

        db.add_all([
            Dish(
                id="D_TEST_1",
                restaurant_id="R_TEST_1",
                name="Veg Meal",
                veg_type="veg",
                jain_friendly=True,
                allergens="[]",
                price=100
            ),
            Dish(
                id="D_TEST_2",
                restaurant_id="R_TEST_1",
                name="Chicken Meal",
                veg_type="nonveg",
                jain_friendly=False,
                allergens="[]",
                price=150
            ),
            Dish(
                id="D_TEST_3",
                restaurant_id="R_TEST_1",
                name="Milk Dessert",
                veg_type="veg",
                jain_friendly=True,
                allergens=json.dumps(["milk"]),
                price=80
            ),
            Dish(
                id="D_TEST_4",
                restaurant_id="R_TEST_2",
                name="Other Restaurant Meal",
                veg_type="veg",
                jain_friendly=True,
                allergens="[]",
                price=120
            ),
            Dish(
                id="D_TEST_5",
                restaurant_id="R_TEST_CLOSED",
                name="Closed Restaurant Meal",
                veg_type="veg",
                jain_friendly=True,
                allergens="[]",
                price=90
            )
        ])

        db.commit()

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    yield client, headers

    app.dependency_overrides.pop(get_db, None)
    TOKENS.pop(token, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_add_dish_to_cart(cart_api):
    client, headers = cart_api

    response = client.post(
        "/api/cart/items",
        json={"dish_id": "D_TEST_1", "quantity": 1},
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["dish_id"] == "D_TEST_1"


def test_same_dish_quantity_increases(cart_api):
    client, headers = cart_api

    for quantity in [2, 3]:
        response = client.post(
            "/api/cart/items",
            json={"dish_id": "D_TEST_1", "quantity": quantity},
            headers=headers
        )
        assert response.status_code == 200

    response = client.get("/api/cart", headers=headers)

    assert response.status_code == 200
    assert response.json()["items"][0]["quantity"] == 5
    assert response.json()["total"] == 500


def test_cart_rejects_different_restaurant(cart_api):
    client, headers = cart_api

    client.post(
        "/api/cart/items",
        json={"dish_id": "D_TEST_1"},
        headers=headers
    )

    response = client.post(
        "/api/cart/items",
        json={"dish_id": "D_TEST_4"},
        headers=headers
    )

    assert response.status_code == 400
    assert "another restaurant" in response.json()["detail"]


def test_cart_rejects_closed_restaurant(cart_api):
    client, headers = cart_api

    response = client.post(
        "/api/cart/items",
        json={"dish_id": "D_TEST_5"},
        headers=headers
    )

    assert response.status_code == 400
    assert "closed" in response.json()["detail"]


def test_cart_rejects_nonvegetarian_dish(cart_api):
    client, headers = cart_api

    response = client.post(
        "/api/cart/items",
        json={"dish_id": "D_TEST_2"},
        headers=headers
    )

    assert response.status_code == 400
    assert "dietary" in response.json()["detail"]


def test_cart_rejects_allergen(cart_api):
    client, headers = cart_api

    client.post(
        "/api/cart/items",
        json={"dish_id": "D_TEST_1"},
        headers=headers
    )

    response = client.post(
        "/api/cart/items",
        json={"dish_id": "D_TEST_3"},
        headers=headers
    )

    assert response.status_code == 400
    assert "allergen" in response.json()["detail"]
