from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ...core.auth import get_current_user
from ...db.preferences_db import get_preferences, save_preferences
from ...schemas.request import Tags

router = APIRouter()


class PreferencesUpdate(BaseModel):
    # The traveller's usual spending style: a hint for the kind of places we
    # suggest, never an amount of money (services/party). Left out, the
    # stored value is kept ("medium" for a first save), so a client that only
    # syncs the Search form cannot reset a style chosen in Preferences.
    budget_category: str | None = Field(None, pattern="^(low|medium|high)$")
    nationality: str = Field("", max_length=200)
    current_residence: str = Field("", max_length=200)
    residence_permits: Tags = Field(default_factory=list)
    existing_visas: Tags = Field(default_factory=list)
    interests: Tags = Field(default_factory=list)
    num_travelers: int = Field(1, ge=1, le=20)
    adults: int = Field(1, ge=0, le=20)
    children: int = Field(0, ge=0, le=20)
    seniors: int = Field(0, ge=0, le=20)
    infants: int = Field(0, ge=0, le=20)
    accessibility_needs: Tags = Field(default_factory=list)
    # Optional: an older client that leaves them out keeps the stored values
    trip_type: Literal["round_trip", "one_way"] | None = None
    carbon_appetite: float | None = Field(None, ge=0, le=1, allow_inf_nan=False)


@router.get("/preferences")
def get_user_preferences(user: dict = Depends(get_current_user)):
    """Get the current user's travel preferences."""
    return get_preferences(user["username"])


@router.put("/preferences")
def update_user_preferences(
    prefs: PreferencesUpdate,
    user: dict = Depends(get_current_user),
):
    """Update the current user's travel preferences."""
    return save_preferences(user["username"], prefs.model_dump())
