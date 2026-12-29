"""Special offers and personalized dashboard discovery endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.services.offer_service import (
    DashboardRecommendations,
    OfferDetail,
    get_dashboard_recommendations,
    list_active_offers,
)

router = APIRouter(prefix="/api/offers", tags=["offers"])


@router.get("", response_model=List[OfferDetail])
def read_active_offers(
    city: Optional[str] = Query(default=None),
    limit: int = Query(default=12, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[OfferDetail]:
    """List active, unexpired, safe special offers."""
    target_city = city if city is not None else (current_user.profile.city if current_user.profile else None)
    return list_active_offers(db, profile=current_user.profile, city=target_city, limit=limit)


@router.get("/recommendations", response_model=DashboardRecommendations)
def read_dashboard_recommendations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardRecommendations:
    """Return weather-aware and preference-filtered dishes for the dashboard."""
    return get_dashboard_recommendations(db, current_user.profile)
