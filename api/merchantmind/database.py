import os

from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import Engine, URL, make_url


metadata = MetaData()
configured_url = os.getenv("DATABASE_URL")
database_url = make_url(configured_url) if configured_url else URL.create(
    "postgresql+psycopg",
    username="merchantmind",
    password=os.getenv("POSTGRES_PASSWORD", "merchantmind"),
    host=os.getenv("POSTGRES_HOST", "localhost"),
    port=5432,
    database="merchantmind",
)
engine = create_engine(
    database_url,
    pool_pre_ping=True,
    pool_timeout=2,
    connect_args={"connect_timeout": 2},
)


def get_engine() -> Engine:
    return engine
