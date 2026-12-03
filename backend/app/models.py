"""ORM mapping of database/schema.sql, which remains the reference."""

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, Text, UniqueConstraint, event, false, true
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


class Role(StrEnum):
    STANDARD = "STANDARD"
    MAJEURE = "MAJEURE"


class MissionStatus(StrEnum):
    CREATED = "CREATED"
    INTERPRETING = "INTERPRETING"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    TO_PICKUP = "TO_PICKUP"
    PICKING_UP = "PICKING_UP"
    TO_DESTINATION = "TO_DESTINATION"
    DELIVERING = "DELIVERING"
    RETURNING = "RETURNING"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    INTERRUPTED = "INTERRUPTED"


class NavigationStatus(StrEnum):
    """States of a navigation goal in the ROS Bridge (contract D)."""

    ACCEPTED = "ACCEPTED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


class StepStatus(StrEnum):
    """Status of a mission step. A step that has not started has none.

    The CdC names StepStatus without its values: these reuse contract D's words.
    """

    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


class UtcDateTime(TypeDecorator):
    """Timezone-aware in Python, UTC without offset in MySQL."""

    impl = DATETIME(fsp=6)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("datetime must be timezone-aware")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return value and value.replace(tzinfo=timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str]
    full_name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[Role] = mapped_column(Enum(Role))
    active: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    missions: Mapped[list["Mission"]] = relationship(
        back_populates="author", order_by="Mission.id", passive_deletes="all"
    )

    @property
    def public_id(self) -> str:
        return f"USR-{self.id:03d}"

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class UserSession(db.Model):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)

    user: Mapped[User] = relationship()


class Mission(db.Model):
    __tablename__ = "missions"
    __table_args__ = (UniqueConstraint("requested_by", "idempotency_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    command_text: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str | None]
    status: Mapped[MissionStatus] = mapped_column(
        Enum(MissionStatus), default=MissionStatus.CREATED
    )
    reason_code: Mapped[str | None]
    item_query: Mapped[str | None]
    destination_query: Mapped[str | None]
    item_id: Mapped[str | None]
    pickup_zone_id: Mapped[str | None]
    dropoff_zone_id: Mapped[str | None]
    delivered: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    queued_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    author: Mapped[User] = relationship(back_populates="missions")
    steps: Mapped[list["MissionStep"]] = relationship(
        back_populates="mission", order_by="MissionStep.step_order", passive_deletes="all"
    )
    events: Mapped[list["MissionEvent"]] = relationship(
        back_populates="mission", order_by="MissionEvent.id", passive_deletes="all"
    )

    @property
    def public_id(self) -> str:
        return f"MIS-{self.id:04d}"


class MissionStep(db.Model):
    __tablename__ = "mission_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[int] = mapped_column(ForeignKey("missions.id"))
    step_id: Mapped[str]
    step_order: Mapped[int]
    type: Mapped[str]
    zone_id: Mapped[str]
    x: Mapped[float | None]
    y: Mapped[float | None]
    yaw: Mapped[float | None]
    status: Mapped[StepStatus | None] = mapped_column(Enum(StepStatus))
    navigation_status: Mapped[NavigationStatus | None] = mapped_column(Enum(NavigationStatus))
    goal_id: Mapped[str | None]
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    mission: Mapped[Mission] = relationship(back_populates="steps")


class MissionEvent(db.Model):
    __tablename__ = "mission_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[int] = mapped_column(ForeignKey("missions.id"))
    type: Mapped[str]
    source: Mapped[str]
    from_status: Mapped[MissionStatus | None] = mapped_column(Enum(MissionStatus))
    to_status: Mapped[MissionStatus | None] = mapped_column(Enum(MissionStatus))
    reason_code: Mapped[str | None]
    step_id: Mapped[str | None]
    message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    mission: Mapped[Mission] = relationship(back_populates="events")


@event.listens_for(MissionEvent, "before_update")
@event.listens_for(MissionEvent, "before_delete")
def _refuse_event_change(mapper, connection, target):
    raise RuntimeError("mission_events is append-only")
