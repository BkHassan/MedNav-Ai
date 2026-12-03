"""Checks on the SQL files and the models that need no MySQL server."""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import Enum
from sqlalchemy.orm import configure_mappers
from werkzeug.security import check_password_hash

from app.models import Mission, User, UtcDateTime, db

DATABASE = Path(__file__).resolve().parents[2] / "database"
SCHEMA = re.sub(r"--.*", "", (DATABASE / "schema.sql").read_text(encoding="utf-8"))
TABLES = dict(re.findall(r"CREATE TABLE (\w+) \((.*?)\n\) ENGINE", SCHEMA, re.S))


def test_mappers_are_valid():
    configure_mappers()


def test_models_and_schema_have_the_same_columns():
    assert TABLES.keys() == db.metadata.tables.keys()
    for name, table in db.metadata.tables.items():
        columns = re.findall(r"^  ([a-z_]+) +[A-Z]+.*?(NOT NULL|NULL)", TABLES[name], re.M | re.S)
        assert {c: null == "NULL" for c, null in columns} == {
            c.name: c.nullable for c in table.columns
        }


def test_models_and_schema_have_the_same_enum_values():
    for name, table in db.metadata.tables.items():
        for column in table.columns:
            if isinstance(column.type, Enum):
                values = re.search(rf"^  {column.name} +ENUM\((.*?)\)", TABLES[name], re.M | re.S)
                assert re.findall(r"'(\w+)'", values[1]) == column.type.enums


def test_mysql_holds_no_stock_quantity():
    assert not re.search(r"quantit|stock", " ".join(TABLES.values()), re.I)


def test_seed_passwords_are_hashed_and_documented():
    seed = (DATABASE / "seed.sql").read_text(encoding="utf-8")
    hashes = re.findall(r"'(scrypt:[^']+)'", seed)
    assert len(hashes) == len(set(hashes)) == 4
    assert all(check_password_hash(h, "MedNav-dev-2026") for h in hashes)


def test_password_is_stored_hashed():
    user = User()
    user.set_password("secret")
    assert "secret" not in user.password_hash
    assert user.check_password("secret")
    assert not user.check_password("Secret")


def test_public_identifiers_follow_contract_a():
    assert User(id=4).public_id == "USR-004"
    assert Mission(id=1).public_id == "MIS-0001"
    assert Mission(id=12345).public_id == "MIS-12345"


def test_timestamps_are_converted_to_utc():
    column = UtcDateTime()
    paris = datetime(2026, 12, 3, 15, 0, tzinfo=timezone(timedelta(hours=1)))
    stored = column.process_bind_param(paris, None)
    assert stored == datetime(2026, 12, 3, 14, 0)
    assert column.process_result_value(stored, None) == paris
    with pytest.raises(ValueError):
        column.process_bind_param(datetime(2026, 12, 3), None)
