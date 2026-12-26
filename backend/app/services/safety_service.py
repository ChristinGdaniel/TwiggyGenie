"""Server-side dietary and allergen safety guardrails."""

from typing import Optional, Tuple

from app.models.catalog import Dish
from app.models.user import UserProfile


def check_dish_safety(
    dish: Dish,
    profile: Optional[UserProfile],
) -> Tuple[bool, Optional[str]]:
    """
    Verify that a dish complies with the user's diet
    and allergen restrictions.

    Returns:
        (True, None) if the dish is safe.
        (False, reason) if the dish violates restrictions.
    """

    if profile is None:
        return True, None

    diet = (profile.diet or "veg").lower()
    veg_type = (dish.veg_type or "").lower()

    # Jain users: only Jain-friendly vegetarian dishes.
    if diet == "jain":
        if not dish.jain_friendly or veg_type != "veg":
            return False, (
                f"Dish '{dish.name}' is not Jain-friendly."
            )

    # Vegetarian users: vegetarian dishes only.
    elif diet == "veg":
        if veg_type != "veg":
            return False, (
                f"Dish '{dish.name}' ({veg_type}) "
                "violates vegetarian diet."
            )

    # Eggetarian users: vegetarian and egg dishes.
    elif diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            return False, (
                f"Dish '{dish.name}' ({veg_type}) "
                "violates eggetarian diet."
            )

    # Non-vegetarian and Everything users:
    # veg, egg and non-veg dishes are permitted.

    # Allergen restrictions apply to EVERY diet,
    # including nonveg and everything.
    user_allergens = {
        a.strip().lower()
        for a in (profile.allergens or [])
        if a.strip()
    }

    dish_allergens = {
        a.strip().lower()
        for a in (dish.allergens or [])
        if a.strip()
    }

    conflicts = sorted(user_allergens & dish_allergens)

    if conflicts:
        return (
            False,
            f"Dish '{dish.name}' contains restricted "
            f"allergen(s): {', '.join(conflicts)}.",
        )

    return True, None