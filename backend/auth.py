import secrets
import hashlib
from typing import Optional

from fastapi import Header, HTTPException
from pydantic import BaseModel, Field

TOKENS = {}


class UserProfile(BaseModel):
    diet: str = Field(
        default="veg",
        pattern="^(veg|jain|eggetarian|nonveg)$"
    )
    allergens: list[str] = Field(default_factory=list)
    city: str
    address: Optional[str] = None
    delivery_lat: Optional[float] = Field(default=None, ge=-90, le=90)
    delivery_lng: Optional[float] = Field(default=None, ge=-180, le=180)
    budget: float = Field(default=500, gt=0)


def create_token(profile: UserProfile):
    token = secrets.token_urlsafe(32)

    TOKENS[token] = {
        **profile.model_dump(),
        "user_id": hashlib.sha256(token.encode()).hexdigest()[:24]
    }

    return token


def get_current_user(
    authorization: Optional[str] = Header(default=None)
):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid bearer token"
        )

    token = authorization.split(" ", 1)[1].strip()
    profile = TOKENS.get(token)

    if not profile:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    return profile
