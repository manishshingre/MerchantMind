import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from merchantmind.database import database_url, engine
from merchantmind.seed import seed_demo


@pytest.fixture
def seeded_database():
    if os.getenv("MERCHANTMIND_TEST_POSTGRES") != "1":
        pytest.skip("Set MERCHANTMIND_TEST_POSTGRES=1 to run isolated PostgreSQL tests")

    schema = f"test_demo_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    db = create_engine(database_url, connect_args={"options": f"-c search_path={schema}"})
    try:
        with db.begin() as connection:
            alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            alembic_config.attributes["connection"] = connection
            command.upgrade(alembic_config, "head")
        seed_demo(db)
        yield db
    finally:
        db.dispose()
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
