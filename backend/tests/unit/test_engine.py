"""Engine factory behaviour that needs no database (connections are lazy)."""

import pytest

from app.db.engine import build_engine, connect_arguments, ssl_argument
from app.repositories.postgres import PostgresRepository

URL = "postgresql+asyncpg://kavach_user:s3cret-pass-word@127.0.0.1:1/kavach"


def settings(make_settings, **overrides):
    return make_settings(persistence_mode="postgres", database_url=URL, **overrides)


def test_ssl_mode_maps_to_the_asyncpg_argument():
    assert ssl_argument("require") == "require"
    assert ssl_argument("disable") is False
    with pytest.raises(ValueError):
        ssl_argument("verify-full")


def test_connect_arguments_carry_only_tls_and_the_connect_timeout(make_settings):
    cfg = settings(make_settings, db_connect_timeout_seconds=7)
    args = connect_arguments(cfg)
    assert args == {"ssl": "require", "timeout": 7}
    assert "server_settings" not in args  # shared poolers can reject startup parameters


def test_pool_configuration_comes_from_settings(make_settings):
    cfg = settings(
        make_settings,
        db_pool_size=3,
        db_max_overflow=2,
        db_pool_timeout_seconds=4,
        db_pool_recycle_seconds=120,
    )
    engine = build_engine(cfg)
    pool = engine.pool
    assert (pool.size(), pool._max_overflow, pool._timeout, pool._recycle) == (3, 2, 4, 120)
    assert pool._pre_ping is True


def test_creating_an_engine_opens_no_connection(make_settings):
    engine = build_engine(settings(make_settings))  # nothing listens on port 1
    assert engine.pool.checkedout() == 0 and engine.pool.checkedin() == 0


def test_the_one_shot_engine_for_migrations_and_maintenance_does_not_pool(make_settings):
    assert (
        build_engine(settings(make_settings), null_pool=True).pool.__class__.__name__ == "NullPool"
    )


def test_the_url_never_exposes_the_password(make_settings):
    cfg = settings(make_settings)
    engine = build_engine(cfg)
    for text in (repr(engine), str(engine.url), repr(cfg), repr(cfg.database_url)):
        assert "s3cret-pass-word" not in text


def test_statement_parameters_are_hidden_from_errors(make_settings):
    assert build_engine(settings(make_settings)).sync_engine.hide_parameters is True


@pytest.mark.parametrize("query", ["?ssl=require", "?sslmode=disable", "?options=-csearch_path"])
def test_urls_with_query_parameters_are_rejected_at_startup(make_settings, query):
    with pytest.raises(ValueError, match="query parameters"):
        make_settings(persistence_mode="postgres", database_url=URL + query)


def test_disabling_tls_is_only_allowed_for_local_and_test(make_settings):
    with pytest.raises(ValueError, match="DB_SSL_MODE"):
        settings(make_settings, db_ssl_mode="disable", app_env="production")
    assert settings(make_settings, db_ssl_mode="disable", app_env="test")


async def test_the_repository_disposes_its_engine(make_settings):
    repo = PostgresRepository(build_engine(settings(make_settings)))
    await repo.aclose()
    assert repo.durability == "durable"
