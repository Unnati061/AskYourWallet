from app.config import Settings
from app.database import _engine_kwargs


def test_neon_uri_keeps_required_ssl_and_channel_binding():
    uri='postgresql://synthetic:synthetic@ep-synthetic.ap-southeast-1.aws.neon.tech/askyourwallet?sslmode=require&channel_binding=require'
    configured=Settings(DATABASE_URL=uri, _env_file=None).DATABASE_URL
    assert configured.startswith('postgresql+psycopg://')
    assert configured.endswith('sslmode=require&channel_binding=require')
    options=_engine_kwargs(configured)
    assert options['connect_args']['sslmode']=='verify-full'
    assert options['connect_args']['channel_binding']=='require'
    assert options['connect_args']['sslrootcert']
    assert options['pool_pre_ping'] is True
    assert options['pool_size']+options['max_overflow']==5


def test_render_and_local_urls_remain_compatible():
    assert Settings(DATABASE_URL='postgres://synthetic:synthetic@internal-render/db', _env_file=None).DATABASE_URL.startswith('postgresql+asyncpg://')
    assert _engine_kwargs('sqlite+aiosqlite:///./synthetic.db')=={}


def test_lookalike_neon_hostname_is_not_trusted():
    assert Settings(DATABASE_URL='postgresql://synthetic:synthetic@neon.tech.untrusted.example/db', _env_file=None).DATABASE_URL.startswith('postgresql+asyncpg://')
