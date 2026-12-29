"""Authenticated live weather endpoint."""

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.models.user import User
from app.services.weather_service import WeatherInfo, get_weather_for_profile

router = APIRouter(prefix="/api/weather", tags=["weather"])


@router.get("", response_model=WeatherInfo)
def read_current_weather(current_user: User = Depends(get_current_user)) -> WeatherInfo:
    """Return live weather conditions and food ideas for the user's city."""
    return get_weather_for_profile(current_user.profile)
