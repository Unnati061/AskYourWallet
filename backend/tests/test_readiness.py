from unittest.mock import AsyncMock, patch
from sqlalchemy.exc import OperationalError


async def test_readiness_checks_database_and_is_not_cached(client):
    response = await client.get('/api/ready')
    assert response.status_code == 200
    assert response.json() == {'status': 'ready'}
    assert response.headers['cache-control'] == 'no-store'


async def test_database_outage_is_readiness_503_without_leaking_details(client, db_session):
    private_error = OperationalError('private SQL', {}, Exception('private credential'))
    with patch.object(db_session, 'execute', new=AsyncMock(side_effect=private_error)):
        response = await client.get('/api/ready')
        assert response.status_code == 503
        assert 'private' not in response.text
        # A database failure must not masquerade as a dead process.
        assert (await client.get('/health')).status_code == 200


async def test_database_timeout_is_a_readiness_failure(client, db_session):
    with patch.object(db_session, 'execute', new=AsyncMock(side_effect=TimeoutError)):
        assert (await client.get('/api/ready')).status_code == 503
