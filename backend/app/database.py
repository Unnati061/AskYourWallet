from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.engine import make_url
import certifi

from app.config import settings


def _engine_kwargs(url: str) -> dict:
    """Dialect-specific engine options (sqlite needs no pool pre-ping/size)."""
    if url.startswith("sqlite"):
        return {}
    # Postgres on a free tier (Supabase/Neon) drops idle connections, so verify
    # a connection is still alive before handing it out, and recycle hourly.
    options = {"pool_pre_ping": True, "pool_recycle": 300,
               "pool_size": 3, "max_overflow": 2, "pool_timeout": 10}
    parsed = make_url(url)
    if parsed.drivername == "postgresql+psycopg":
        options["connect_args"] = {"connect_timeout": 10}
        if (parsed.host or "").endswith(".neon.tech"):
            options["connect_args"].update(sslmode="verify-full", sslrootcert=certifi.where(), channel_binding="require")
    return options


engine = create_async_engine(settings.DATABASE_URL, echo=False, **_engine_kwargs(settings.DATABASE_URL))
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    """Base class for all ORM models."""
    pass


async def get_db():
    """Yield an async DB session, auto-closing on exit."""
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()
