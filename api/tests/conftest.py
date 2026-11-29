import json
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from openai import OpenAI
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from merchantmind.database import database_url, engine
from merchantmind.openai_client import DEFAULT_MODEL
from merchantmind.seed import seed_demo


@pytest.fixture
def openai_client_for():
    def make_client(respond):
        return OpenAI(
            api_key="testing", max_retries=0, base_url="https://api.openai.com/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(respond)),
        )
    return make_client


@pytest.fixture
def openai_response():
    def make_response(*, data=None, content=None, tools=(), status="completed", incomplete_reason=None):
        if content is None:
            content = [{"type": "output_text", "text": json.dumps(data), "annotations": []}]
        return httpx.Response(200, json={
            "id": "resp_demo", "object": "response", "created_at": 0, "model": DEFAULT_MODEL,
            "status": status,
            "incomplete_details": {"reason": incomplete_reason} if incomplete_reason else None,
            "output": [*tools, {
                "id": "msg_demo", "type": "message", "status": status, "role": "assistant", "content": content,
            }],
        })
    return make_response


@pytest.fixture
def empty_database():
    if os.getenv("MERCHANTMIND_TEST_POSTGRES") != "1":
        pytest.skip("Set MERCHANTMIND_TEST_POSTGRES=1 to run isolated PostgreSQL tests")

    schema = f"test_demo_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    db = create_engine(database_url, connect_args={"options": f"-c search_path={schema}"})
    try:
        yield db
    finally:
        db.dispose()
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))


@pytest.fixture
def seeded_database(empty_database):
    with empty_database.begin() as connection:
        alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        alembic_config.attributes["connection"] = connection
        command.upgrade(alembic_config, "head")
    seed_demo(empty_database)
    return empty_database
