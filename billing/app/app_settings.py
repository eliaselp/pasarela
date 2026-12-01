"""Configuración editable por usuario, persistida en la base de datos."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AuditLog, UserSetting
from app.openramp import OpenRampKitClient

REPLY_TO_KEY = "reply_to_email"
THEME_KEY = "theme"
THEME_LIGHT = "claro"
THEME_DARK = "oscuro"
THEMES = {THEME_LIGHT, THEME_DARK}
OPENRAMP_API_KEY_KEY = "openramp_api_key"
OPENRAMP_BASE_URL_KEY = "openramp_base_url"
OPENRAMP_PUBLIC_URL_KEY = "openramp_public_url"
OPENRAMP_SETTLEMENT_NETWORK_KEY = "openramp_settlement_network"
OPENRAMP_SETTLEMENT_ADDRESS_KEY = "openramp_settlement_address"

# Claves legacy de la instalación de un solo administrador. Solo se usan para
# migrar la primera cuenta; el código nuevo no las lee para decisiones.
LEGACY_ADMIN_PASSWORD_HASH_KEY = "admin_password_hash"

# Liquidación soportada: USDT en BSC o USDT en Solana.
SETTLEMENTS: dict[str, dict[str, object]] = {
    "bsc": {
        "label": "USDT · BNB Smart Chain (BEP-20)",
        "short": "USDT · BSC",
        "chain": "eip155:56",
        "token": "0x55d398326f99059fF775485246999027B3197955",
        "symbol": "USDT",
        "decimals": 18,
        "address_re": re.compile(r"^0x[a-fA-F0-9]{40}$"),
    },
    "solana": {
        "label": "USDT · Solana (SPL)",
        "short": "USDT · Solana",
        "chain": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
        "token": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
        "symbol": "USDT",
        "decimals": 6,
        "address_re": re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$"),
    },
}

ZERO_EVM = "0x0000000000000000000000000000000000000000"


def get_user_setting(db: Session, user_id: int, key: str, default: str = "") -> str:
    row = db.get(UserSetting, (user_id, key))
    return row.value if row is not None else default


def set_user_setting(
    db: Session,
    user_id: int,
    key: str,
    value: str,
    *,
    actor: str = "system",
) -> None:
    row = db.get(UserSetting, (user_id, key))
    if row is None:
        row = UserSetting(user_id=user_id, key=key, value=value)
        db.add(row)
    else:
        row.value = value

    audit_detail = "[redacted]" if key == OPENRAMP_API_KEY_KEY else value[:4000]
    db.add(
        AuditLog(
            user_id=user_id,
            actor=actor,
            action=f"setting.{key}.updated",
            detail=audit_detail,
        )
    )
    db.commit()


def get_reply_to_email(db: Session, user_id: int) -> str:
    return get_user_setting(db, user_id, REPLY_TO_KEY, "").strip()


def get_theme(db: Session, user_id: int | None) -> str:
    if not user_id:
        return THEME_LIGHT
    value = get_user_setting(db, user_id, THEME_KEY, THEME_LIGHT).strip().lower()
    return value if value in THEMES else THEME_LIGHT


def normalize_settlement_network(value: str) -> str:
    network = (value or "").strip().lower()
    return network if network in SETTLEMENTS else ""


def settlement_address_valid(network: str, address: str) -> bool:
    info = SETTLEMENTS.get(network)
    if not info:
        return False
    address = (address or "").strip()
    if not address or address == ZERO_EVM:
        return False
    return bool(info["address_re"].match(address))


@dataclass(frozen=True)
class OpenRampKitConfig:
    base_url: str
    public_url: str
    api_key: str
    webhook_secret: str
    settlement_network: str
    settlement_address: str

    @property
    def settlement(self) -> dict[str, object] | None:
        info = SETTLEMENTS.get(self.settlement_network)
        return info if info else None

    @property
    def settlement_valid(self) -> bool:
        return settlement_address_valid(self.settlement_network, self.settlement_address)

    @property
    def configured(self) -> bool:
        return bool(
            self.base_url
            and self.public_url
            and self.api_key
            and self.settlement_valid
        )


def get_openramp_config(db: Session, settings: Settings, user_id: int) -> OpenRampKitConfig:
    """Conexión global al servicio de pagos y liquidación por usuario."""
    base_url = (
        get_user_setting(db, user_id, OPENRAMP_BASE_URL_KEY, "").strip()
        or settings.openramp_base_url
    )
    public_url = (
        get_user_setting(db, user_id, OPENRAMP_PUBLIC_URL_KEY, "").strip()
        or settings.openramp_public_url
        or base_url
    )
    api_key = (
        get_user_setting(db, user_id, OPENRAMP_API_KEY_KEY, "").strip()
        or settings.openramp_api_key
    )
    network = normalize_settlement_network(
        get_user_setting(db, user_id, OPENRAMP_SETTLEMENT_NETWORK_KEY, "").strip()
        or settings.openramp_settlement_network
    )
    address = (
        get_user_setting(db, user_id, OPENRAMP_SETTLEMENT_ADDRESS_KEY, "").strip()
        or settings.openramp_settlement_address
    )
    return OpenRampKitConfig(
        base_url=base_url.rstrip("/"),
        public_url=public_url.rstrip("/"),
        api_key=api_key,
        webhook_secret=settings.openramp_webhook_secret,
        settlement_network=network,
        settlement_address=address,
    )


def get_openramp_configured(db: Session, settings: Settings, user_id: int) -> bool:
    return get_openramp_config(db, settings, user_id).configured


def build_openramp_client(
    db: Session,
    settings: Settings,
    user_id: int,
    *,
    timeout: float | None = None,
) -> OpenRampKitClient:
    config = get_openramp_config(db, settings, user_id)
    return OpenRampKitClient(
        config.base_url,
        config.api_key,
        timeout=settings.openramp_timeout_seconds if timeout is None else timeout,
        public_url=config.public_url,
        settlement_network=config.settlement_network,
        settlement_address=config.settlement_address,
    )
