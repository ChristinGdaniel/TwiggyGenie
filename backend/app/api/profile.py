"""User profile endpoints scoped strictly to the authenticated user."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import ProfileUpdateRequest
from app.schemas.domain import UserProfileSchema
from app.services.auth_service import get_user_profile, update_user_profile

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=UserProfileSchema)
def read_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileSchema:
    """Retrieve the authenticated user's profile."""
    profile = get_user_profile(db, current_user.id)
    return UserProfileSchema.model_validate(profile)


@router.put("", response_model=UserProfileSchema)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileSchema:
    """Update the authenticated user's profile."""
    profile = update_user_profile(db, current_user.id, payload)
    return UserProfileSchema.model_validate(profile)
