"""Access-control rules: which teams' content may a principal see?"""

from __future__ import annotations

from ska.config import PUBLIC_TEAM
from ska.models import Principal


def allowed_teams(principal: Principal) -> frozenset[str]:
    """A caller sees their own team's documents plus public ones."""
    return frozenset({principal.team, PUBLIC_TEAM})


def can_view(principal: Principal, team: str) -> bool:
    return team in allowed_teams(principal)
