"""Contract D: navigation goals sent to the internal ROS Bridge."""

from typing import Annotated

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

