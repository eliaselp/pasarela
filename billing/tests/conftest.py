from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.app_settings import build_openramp_client
from app.config import Settings
from app.main import create_app
from app.security import hash_password
from app.users import default_user
from tests.helpers import TEST_WEBHOOK_SECRET


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        environment="local",
        debug=True,
        log_level="WARNING",
        base_url="http://testserver",
        allowed_hosts="testserver,localhost,127.0.0.1",
        secret_key="test-secret-key-" + "x" * 40,
        cookie_secure=False,
        admin_username="admin",
        admin_password_hash=hash_password("admin-secret-123"),
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        auto_create_schema=True,
        invoice_prefix="INV",
        invoice_link_ttl_days=7,
        default_tax_rate_bps=0,
        company_name="Test Company",
        company_legal_name="Test Company S.A.S.",
        company_tax_id="TEST-123",
        company_address="Calle 1, Ciudad",
        company_email="billing@test.local",
        company_phone="+1 555 0100",
        company_website="https://test.local",
        openramp_base_url="https://openramp.test",
        openramp_public_url="https://payment.test",
        openramp_api_key="test-openramp-key",
        openramp_webhook_secret=TEST_WEBHOOK_SECRET,
        openramp_webhook_require_signature=True,
        openramp_timeout_seconds=5,
        openramp_settlement_network="bsc",
        openramp_settlement_asset="USDT",
        openramp_settlement_address="0x000000000000000000000000000000000000dEaD",
        smtp_host="",
        billing_api_key="test-api-key",
        default_country_code="1",
    )


@pytest.fixture()
def app(settings: Settings):
    application = create_app(settings)
    # Compatibilidad para tests que usan el cliente OpenRampKit directamente.
    with application.state.db.session() as db:
        user = default_user(db)
        assert user is not None
        application.state.openramp = build_openramp_client(db, settings, user.id)
    yield application
    application.state.db.dispose()


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client
