"""The worker's work: intake, execution and stock, all state in MySQL.

Intake goes from CREATED to QUEUED, REJECTED or FAILED and never talks to the
robot. A mission left in INTERPRETING or VALIDATING by a crash is simply
resumed: nothing there has a side effect except the reservation, which is
idempotent.

Execution goes from QUEUED to COMPLETED, FAILED or INTERRUPTED, one mission at
a time. run_once() does one small action and never waits, so the worker can be
stopped and restarted at any moment.

Stock reservations are closed from the event journal, so a lost answer is retried:
delivered                  -> commit
FAILED or REJECTED         -> release (both happen only before loading)
INTERRUPTED, not delivered -> nothing: the load is still on the robot (CdC 3.2)
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from .contracts import InvalidPayload, Location, NavigationGoal, Plan, Pose, ServiceError, verify_plan
from .lifecycle import (
    LLM,
    OPERATOR,
    PLANNER,
    ROS_BRIDGE,
    SEMANTIC,
    STOCK,
    WORKER,
    InvalidTransition,
    add_event,
    calling,
    record_navigation,
    record_service_error,
    service_reason,
    set_step_status,
    transition,
)
from .models import Mission, MissionEvent, MissionStatus, MissionStep, StepStatus, db, utc_now

logger = logging.getLogger(__name__)

S = MissionStatus


STOCK_REQUESTED = "STOCK_REQUESTED"
STOCK_RESERVED = "STOCK_RESERVED"
STOCK_REFUSED = "STOCK_REFUSED"
STOCK_RELEASED = "STOCK_RELEASED"
STOCK_COMMITTED = "STOCK_COMMITTED"


def settle_stock(stock) -> None:
    """Commit or release what is due. Failures are retried at the next call."""
    requested = Mission.events.any(MissionEvent.type == STOCK_REQUESTED)
    settled = Mission.events.any(
        MissionEvent.type.in_((STOCK_REFUSED, STOCK_RELEASED, STOCK_COMMITTED))
    )
    due = or_(
        Mission.delivered.is_(True),
        Mission.status.in_((MissionStatus.FAILED, MissionStatus.REJECTED)),
    )
    missions = db.session.scalars(
        select(Mission).where(requested, ~settled, due).order_by(Mission.id)
    ).all()
    for mission in missions:
        try:
            if mission.delivered:
                stock.commit(mission.public_id)
                add_event(mission, STOCK_COMMITTED, STOCK)
            else:
                stock.release(mission.public_id)
                add_event(mission, STOCK_RELEASED, STOCK)
            db.session.commit()
        except ServiceError as error:
            logger.warning("%s: stock not settled, will retry: %r", mission.public_id, error)
            record_service_error(mission, STOCK, error)
            db.session.commit()


# --- Intake

PENDING = (MissionStatus.CREATED, MissionStatus.INTERPRETING, MissionStatus.VALIDATING)


@dataclass
class Intake:
    """Each service raises ServiceError when it gives no usable answer."""

    parser: Any  # parse(command) -> ParsedCommand
    # check(role, item_query, destination_query, user_id) -> SemanticResponse.
    # The role and user_id come from the session, never from React.
    semantic: Any
    planner: Any  # build_plan(mission_id, verified, home) -> Plan
    stock: Any  # reserve, release, commit: idempotent by mission_id, one unit each
    home: Location

    def run_once(self) -> bool:
        """Process the oldest pending mission. False if there is none."""
        mission = db.session.scalar(
            select(Mission).where(Mission.status.in_(PENDING)).order_by(Mission.id).limit(1)
        )
        if mission is None:
            return False
        try:
            self._process(mission)
        except ServiceError as error:
            self._fail(mission, service_reason(error), error)
        except (SQLAlchemyError, InvalidTransition):
            raise
        except Exception as error:  # a bug must not block the missions behind
            self._fail(mission, "INTERNAL_ERROR", error)
        return True

    def _process(self, mission: Mission) -> None:
        if mission.status == MissionStatus.CREATED:
            transition(mission, MissionStatus.INTERPRETING, WORKER)
            db.session.commit()
        if mission.status == MissionStatus.INTERPRETING:
            self._interpret(mission)
        if mission.status == MissionStatus.VALIDATING:
            self._validate(mission)

    def _interpret(self, mission: Mission) -> None:
        with calling(LLM):
            parsed = self.parser.parse(mission.command_text)
        mission.item_query = parsed.item_query
        mission.destination_query = parsed.destination_query
        if parsed.needs_clarification:
            message = "Demande ambiguë : précisez l'article et la destination."
            _reject(mission, LLM, "NEEDS_CLARIFICATION", message)
        else:
            transition(mission, MissionStatus.VALIDATING, WORKER)
            db.session.commit()

    def _validate(self, mission: Mission) -> None:
        with calling(SEMANTIC):
            verified = self.semantic.check(
                mission.author.role,
                mission.item_query,
                mission.destination_query,
                user_id=mission.author.public_id,
            )
        mission.item_id = verified.item_id
        if not verified.allowed:
            return _reject(mission, SEMANTIC, verified.reason_code or "NOT_ALLOWED")
        if not verified.available:
            return _reject(mission, SEMANTIC, verified.reason_code or "OUT_OF_STOCK")
        if verified.reason_code:  # place not resolved: no pose to plan with
            return _reject(mission, SEMANTIC, verified.reason_code)

        with calling(PLANNER):
            plan = self.planner.build_plan(mission.public_id, verified, self.home)
            verify_plan(plan, mission.public_id, verified, self.home)
        if plan.status == "REJECTED":
            return _reject(mission, PLANNER, plan.reason_code or "PLAN_REJECTED")
        mission.pickup_zone_id = verified.pickup.zone_id
        mission.dropoff_zone_id = verified.dropoff.zone_id

        # Saved before the call: if the answer is lost, settle_stock() cleans up.
        add_event(mission, STOCK_REQUESTED, WORKER)
        db.session.commit()
        with calling(STOCK):
            reserved = self.stock.reserve(mission.public_id, verified.item_id)
        if not reserved:
            add_event(mission, STOCK_REFUSED, STOCK)
            return _reject(mission, STOCK, "OUT_OF_STOCK")

        add_event(mission, STOCK_RESERVED, STOCK)
        _save_steps(mission, plan)
        transition(mission, MissionStatus.QUEUED, WORKER)
        db.session.commit()

    def _fail(self, mission: Mission, reason: str, error: Exception) -> None:
        db.session.rollback()
        logger.error("%s: intake failed (%s)", mission.public_id, reason, exc_info=error)
        source = getattr(error, "source", WORKER)
        if isinstance(error, ServiceError):
            record_service_error(mission, source, error)
        transition(mission, MissionStatus.FAILED, source, reason)
        db.session.commit()


def _reject(mission: Mission, source: str, reason: str, message: str | None = None) -> None:
    transition(mission, MissionStatus.REJECTED, source, reason, message)
    db.session.commit()


def _save_steps(mission: Mission, plan: Plan) -> None:
    for step in plan.steps:
        pose = {"x": step.target.x, "y": step.target.y, "yaw": step.target.yaw} if step.target else {}
        db.session.add(
            MissionStep(
                mission_id=mission.id,
                step_id=step.step_id,
                step_order=step.order,
                type=step.type,
                zone_id=step.zone_id,
                **pose,
            )
        )


# --- Execution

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
