"""From CREATED to QUEUED, REJECTED or FAILED. Never talks to the robot.

A mission left in INTERPRETING or VALIDATING by a crash is simply resumed:
nothing here has a side effect except the reservation, which is idempotent.
"""

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..integrations.base import ServiceError
from ..integrations.planner import Plan, verify_plan
from ..integrations.semantic import Location
from ..models import Mission, MissionStatus, MissionStep
from ..services.lifecycle import (
    LLM,
    PLANNER,
    SEMANTIC,
    STOCK,
    WORKER,
    InvalidTransition,
    add_event,
    calling,
    record_service_error,
    service_reason,
    transition,
)
from .stock import STOCK_REFUSED, STOCK_REQUESTED, STOCK_RESERVED

logger = logging.getLogger(__name__)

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
