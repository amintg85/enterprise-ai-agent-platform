"""Embedding column type: pgvector `vector(n)` on PostgreSQL, JSON array elsewhere (SQLite tests/dev)."""

from datetime import UTC

from sqlalchemy.types import JSON, TypeDecorator


class Embedding(TypeDecorator):
    impl = JSON
    cache_ok = True

    def __init__(self, dim: int):
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return [float(v) for v in value]

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return [float(v) for v in value]


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC timestamps on every backend (SQLite drops tzinfo; this restores it)."""

    from sqlalchemy.types import DateTime as _DateTime

    impl = _DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):

        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value

    def process_result_value(self, value, dialect):

        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value
