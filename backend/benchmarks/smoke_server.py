"""Local UI smoke sandbox. Never points at an existing or production database."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
folder = Path(tempfile.mkdtemp(prefix="wallet-ui-sandbox-"))
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + (folder / "smoke.db").as_posix()
os.environ["GROQ_API_KEY"] = ""
os.environ["FRONTEND_URL"] = "http://127.0.0.1:5176"
from app.database import engine, Base
from app import models  # noqa: F401 -- register tables


async def setup():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()


asyncio.run(setup())
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8011)
