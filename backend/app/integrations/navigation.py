"""Contract D: navigation goals sent to the internal ROS Bridge."""

from typing import Annotated, Protocol

from pydantic import Field

from ..models import NavigationStatus
from .base import Code, Contract, Name
from .semantic import Pose


class NavigationGoal(Contract):
    """Body of POST /internal/navigation/goals."""

    mission_id: Name
    step_id: Name
    target: Pose


class GoalState(Contract):
    """PROVISIONAL: the CdC gives the statuses, but not the field names."""

    goal_id: Code
    status: Annotated[NavigationStatus, Field(strict=False)]


class NavigationBridge(Protocol):
    """Neither method waits for the robot: the caller polls get_goal.

    PROVISIONAL: polling or callback is still to be agreed with Mohammed.
    """

    def send_goal(self, goal: NavigationGoal) -> GoalState:
        """Raises ServiceError."""

    def get_goal(self, goal_id: str) -> GoalState:
        """Raises ServiceError."""
