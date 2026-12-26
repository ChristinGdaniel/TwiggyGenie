"""Official evaluation token endpoint for automated competition testing."""

import secrets
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.database.session import get_db
from app.models.cart import Cart
from app.models.user import User, UserProfile
from app.schemas.auth import _normalize_allergens
from app.schemas.domain import DietType

router = APIRouter(prefix="/api/eval", tags=["eval"])

# City center coordinates so evaluation users have valid ETA & delivery defaults
_CITY_COORDS = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru", min_length=1, max_length=100)
    budget: Optional[float] = Field(default=None, gt=0)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, v: List[str]) -> List[str]:
        return _normalize_allergens(v)


class EvalTokenResponse(BaseModel):
    token: str


@router.post("/token", response_model=EvalTokenResponse)
def create_eval_token(
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh evaluation user + profile and return a Bearer JWT token."""
    unique_id = uuid.uuid4().hex
    user = User(
        email=f"eval-{unique_id}@eval.twiggy.local",
        hashed_password=hash_password(secrets.token_urlsafe(24)),
    )
    db.add(user)
    db.flush()

    city_clean = payload.city.strip()
    lat, lng = _CITY_COORDS.get(city_clean.lower(), (12.9716, 77.5946))

    profile = UserProfile(
        user_id=user.id,
        full_name=f"Eval User {unique_id[:8]}",
        address=f"Evaluation Address, {city_clean}",
        city=city_clean,
        latitude=lat,
        longitude=lng,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.budget,
    )
    cart = Cart(user_id=user.id)
    db.add_all([profile, cart])
    db.commit()

    token = create_access_token(subject=user.id)
    return EvalTokenResponse(token=token)
