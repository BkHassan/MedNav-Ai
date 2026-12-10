"""Mission worker, to run next to Flask:

    python backend/worker.py                start the worker
    python backend/worker.py reset-robot    reopen the queue after a failure
"""

import sys
import threading
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from app import create_app
from app.extensions import db
from app.integrations.services import build_home, build_service
from app.orchestration.executor import Executor, reset_robot
from app.orchestration.intake import Intake
from app.orchestration.stock import settle_stock

POLL_SECONDS = 1


class WorkerLock:
    """A MySQL lock tied to one connection: a second worker cannot start."""

    def __init__(self):
        self._connection = db.engine.connect()

    def acquire(self) -> bool:
        return self._scalar("SELECT GET_LOCK(CONCAT(DATABASE(), '.worker'), 0)") == 1

    def is_held(self) -> bool:
        """Also keeps the connection, hence the lock, from expiring."""
        return bool(
            self._scalar("SELECT IS_USED_LOCK(CONCAT(DATABASE(), '.worker')) = CONNECTION_ID()")
        )

    def close(self) -> None:
        self._connection.invalidate()  # really closes it, which frees the lock
        self._connection.close()

    def _scalar(self, query: str):
        value = self._connection.scalar(text(query))
        self._connection.commit()
        return value


def main() -> None:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    app = create_app()
    if sys.argv[1:] == ["reset-robot"]:
        with app.app_context():
            print("Missions checked:", ", ".join(reset_robot()) or "none was blocking the queue")
        return
    if sys.argv[1:]:
        sys.exit(__doc__)

    backends = app.config["BACKENDS"]
    stock = build_service("stock", backends, required=True)
    intake = Intake(
        parser=build_service("llm", backends, required=True),
        semantic=build_service("semantic", backends, required=True),
        planner=build_service("planner", backends, required=True),
        stock=stock,
        home=build_home(backends),
    )
    bridge = build_service("navigation", backends, required=True)
    executor = Executor(bridge, app.config["NAVIGATION_TIMEOUT"])

    with app.app_context():
        lock = WorkerLock()
        if not lock.acquire():
            sys.exit("Another worker is already running.")

    def execute():
        if not lock.is_held():
            raise LostLock
        executor.run_once()
        settle_stock(stock)

    stop = threading.Event()
    # Interpreting a command can take long: it must not delay robot tracking.
    threading.Thread(target=_loop, args=(app, intake.run_once, stop), daemon=True).start()
    app.logger.info("worker started with %s", backends, required=True)
    try:
        _loop(app, execute, stop)
    except KeyboardInterrupt:
        app.logger.info("worker stopped")
    finally:
        stop.set()


class LostLock(Exception):
    """Another worker may have started: this one must stop."""


def _loop(app, action, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            with app.app_context():  # a fresh database session each time
                action()
        except LostLock:
            app.logger.error("worker lock lost, stopping")
            return
        except Exception:
            app.logger.exception("worker error, will retry")
        stop.wait(POLL_SECONDS)


if __name__ == "__main__":
    main()
