from contextlib import nullcontext

from alembic import context

from merchantmind.database import database_url, engine, metadata
from merchantmind import models  # noqa: F401  (register tables with metadata)


if context.is_offline_mode():
    context.configure(
        url=database_url.render_as_string(hide_password=False),
        target_metadata=metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    supplied_connection = context.config.attributes.get("connection")
    connection_context = (
        nullcontext(supplied_connection) if supplied_connection is not None else engine.connect()
    )
    with connection_context as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
