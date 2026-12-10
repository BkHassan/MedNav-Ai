"""From QUEUED to COMPLETED, FAILED or INTERRUPTED, one mission at a time.

run_once() does one small action and never waits, so the worker can be stopped
and restarted at any moment: the state is in MySQL.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from ..extensions import db
from ..integrations.base import InvalidPayload, ServiceError
from ..integrations.navigation import NavigationGoal
from ..integrations.semantic import Pose
from ..models import Mission, MissionEvent, MissionStatus, MissionStep, StepStatus, utc_now
from ..services.lifecycle import (
    OPERATOR,
    ROS_BRIDGE,
    WORKER,
    add_event,
    record_navigation,
    record_service_error,
    set_step_status,
    transition,
)

logger = logging.getLogger(__name__)

S = MissionStatus
ROBOT_RESET = "ROBOT_RESET"

# Mission status: (step to carry out, next status, status if navigation fails)
PHASES = {
    S.TO_PICKUP: ("NAVIGATE_PICKUP", S.PICKING_UP, S.FAILED),
    S.PICKING_UP: ("LOAD", S.TO_DESTINATION, None),
    S.TO_DESTINATION: ("NAVIGATE_DROPOFF", S.DELIVERING, S.INTERRUPTED),
    S.DELIVERING: ("UNLOAD", S.RETURNING, None),
    S.RETURNING: ("NAVIGATE_HOME", S.COMPLETED, S.INTERRUPTED),
}


@dataclass
class Executor:
    # send_goal(goal) and get_goal(goal_id) -> GoalState. Neither waits for the
    # robot: get_goal is polled. PROVISIONAL: polling or callback is still to be
    # agreed with Mohammed.
    bridge: Any
    navigation_timeout: timedelta  # for one step
    now: Callable[[], datetime] = utc_now

    def run_once(self) -> bool:
        """Advance the current mission, or start the next. False if idle."""
        mission = _first(Mission.status.in_(list(PHASES)), Mission.id)
        if mission is None:
            return self._start_next()

        step_type, next_status, failure_status = PHASES[mission.status]
        step = next(step for step in mission.steps if step.type == step_type)
        if failure_status is None:
            self._virtual_step(mission, step, next_status)
        else:
            self._navigate(mission, step, next_status, failure_status)
        db.session.commit()
        return True

    def _start_next(self) -> bool:
        mission = _first(Mission.status == S.QUEUED, Mission.queued_at, Mission.id)
        if mission is None or blocking_missions():
            return False
        transition(mission, S.TO_PICKUP, WORKER)
        db.session.commit()
        return True

    def _virtual_step(self, mission: Mission, step: MissionStep, next_status: S) -> None:
        """The robot has arrived: record the virtual load or unload."""
        set_step_status(mission, step, StepStatus.SUCCEEDED, WORKER, self.now())
        if step.type == "UNLOAD":
            mission.delivered = True
        transition(mission, next_status, WORKER)

    def _navigate(self, mission: Mission, step: MissionStep, next_status: S, failure: S) -> None:
        if step.status is None:
            set_step_status(mission, step, StepStatus.RUNNING, WORKER, self.now())
            db.session.commit()  # the time limit survives a crash
        try:
            self._update_goal(mission, step)
        except ServiceError as error:
            record_service_error(mission, ROS_BRIDGE, error, step.step_id)
            logger.warning(
                "%s step %s: navigation call failed, will retry: %r",
                mission.public_id, step.step_id, error,
            )
        if step.status == StepStatus.SUCCEEDED:
            transition(mission, next_status, ROS_BRIDGE)
        elif step.status in (StepStatus.FAILED, StepStatus.CANCELED):
            transition(mission, failure, ROS_BRIDGE, f"NAVIGATION_{step.status}", step_id=step.step_id)
        elif self.now() - step.started_at >= self.navigation_timeout:
            # navigation_status keeps the last state the bridge really gave.
            set_step_status(mission, step, StepStatus.FAILED, WORKER, self.now())
            transition(mission, failure, WORKER, "NAVIGATION_TIMEOUT", step_id=step.step_id)

    def _update_goal(self, mission: Mission, step: MissionStep) -> None:
        if step.goal_id is None:
            # Also reached when the first answer was lost: same mission_id and step_id.
            pose = Pose(frame="map", x=step.x, y=step.y, yaw=step.yaw)
            goal = NavigationGoal(mission_id=mission.public_id, step_id=step.step_id, target=pose)
            state = self.bridge.send_goal(goal)
            if db.session.scalar(select(MissionStep.id).filter_by(goal_id=state.goal_id).limit(1)):
                raise InvalidPayload("GoalState: this goal belongs to another step")
            step.goal_id = state.goal_id
        else:
            state = self.bridge.get_goal(step.goal_id)
            if state.goal_id != step.goal_id:
                raise InvalidPayload("GoalState: answer about another goal")
        record_navigation(mission, step, state.status, self.now())


def blocking_missions() -> list[Mission]:
    """Missions that failed on the way and whose robot nobody has checked yet."""
    return db.session.scalars(
        select(Mission).where(
            Mission.started_at.is_not(None),
            Mission.status.in_((S.FAILED, S.INTERRUPTED)),
            ~Mission.events.any(MissionEvent.type == ROBOT_RESET),
        )
    ).all()


def reset_robot() -> list[str]:
    """Reopen the queue once someone has checked the robot and its base."""
    missions = blocking_missions()
    for mission in missions:
        message = "Robot vérifié, file de missions rouverte."
        add_event(mission, ROBOT_RESET, OPERATOR, message=message)
    db.session.commit()
    return [mission.public_id for mission in missions]


def _first(condition, *order) -> Mission | None:
    return db.session.scalar(select(Mission).where(condition).order_by(*order).limit(1))
