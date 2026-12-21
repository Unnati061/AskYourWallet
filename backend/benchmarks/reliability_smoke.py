"""Disposable localhost-only UI fault sandbox. Never uses a real user's database."""
import asyncio
import os
from pathlib import Path
import secrets
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
folder = Path(tempfile.mkdtemp(prefix='wallet-reliability-qa-'))
os.environ['DATABASE_URL'] = 'sqlite+aiosqlite:///' + (folder/'sandbox.db').as_posix()
os.environ['GROQ_API_KEY'] = ''
os.environ['JWT_SECRET_KEY'] = secrets.token_urlsafe(48)
os.environ['FRONTEND_URL'] = 'http://127.0.0.1:5180'
from app.database import Base, engine
from app import models
from app.main import app
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

faults = {}
counts = {}
paths = {'login':'/api/auth/login', 'me':'/api/auth/me', 'ready':'/api/ready'}


@app.middleware('http')
async def simulate_outage(request: Request, call_next):
    if request.method != 'OPTIONS' and request.url.path in paths.values():
        path = request.url.path
        counts[path] = counts.get(path,0) + 1
        remaining, status = faults.get(path,(0,503))
        if remaining:
            faults[path] = (remaining-1,status)
            return JSONResponse({'detail':'Synthetic temporary outage'},status_code=status,headers={
                'Access-Control-Allow-Origin':os.environ['FRONTEND_URL'], 'Retry-After':'2',
                'Access-Control-Expose-Headers':'Retry-After',
            })
    return await call_next(request)


@app.post('/_qa/fault')
async def set_fault(data: dict):
    if data.get('target') not in paths or data.get('status') not in [429,503] or not 0 <= data.get('count',-1) <= 10:
        raise HTTPException(400,'Invalid synthetic fault')
    faults[paths[data['target']]] = (data['count'],data['status'])
    return {'configured':True}


@app.get('/_qa/counts')
async def request_counts():
    return counts


async def setup():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()


if __name__ == '__main__':
    import uvicorn
    asyncio.run(setup())
    uvicorn.run(app,host='127.0.0.1',port=8014)
