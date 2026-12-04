"""Configuración editable por usuario, persistida en la base de datos."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AuditLog, UserSetting
from app.openramp import OpenRampKitClient, OpenRampKitError

REPLY_TO_KEY = "reply_to_email"
THEME_KEY = "theme"
THEME_LIGHT = "claro"
THEME_DARK = "oscuro"
THEMES = {THEME_LIGHT, THEME_DARK}
OPENRAMP_API_KEY_KEY = "openramp_api_key"
OPENRAMP_KEY_ROTATED_KEY = "openramp_key_rotated_at"
OPENRAMP_BASE_URL_KEY = "openramp_base_url"
OPENRAMP_PUBLIC_URL_KEY = "openramp_public_url"
OPENRAMP_SETTLEMENT_NETWORK_KEY = "openramp_settlement_network"
OPENRAMP_SETTLEMENT_ASSET_KEY = "openramp_settlement_asset"
OPENRAMP_SETTLEMENT_ADDRESS_KEY = "openramp_settlement_address"

# Claves legacy de la instalación de un solo administrador. Solo se usan para
# migrar la primera cuenta; el código nuevo no las lee para decisiones.
LEGACY_ADMIN_PASSWORD_HASH_KEY = "admin_password_hash"

# Una sola pareja red/activo por usuario. Nunca se eligen dos a la vez.
SETTLEMENTS: dict[str, dict[str, object]] = {
    "bsc:USDT": {
        "key": "bsc:USDT",
        "network": "bsc",
        "asset": "USDT",
        "label": "USDT · BNB Smart Chain (BEP-20)",
        "short": "USDT · BSC",
        "chain": "eip155:56",
        "token": "0x55d398326f99059fF775485246999027B3197955",
        "symbol": "USDT",
        "decimals": 18,
    },
    "bsc:USDC": {
        "key": "bsc:USDC",
        "network": "bsc",
        "asset": "USDC",
        "label": "USDC · BNB Smart Chain (BEP-20)",
        "short": "USDC · BSC",
        "chain": "eip155:56",
        "token": "0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d",
        "symbol": "USDC",
        "decimals": 18,
    },
    "solana:USDT": {
        "key": "solana:USDT",
        "network": "solana",
        "asset": "USDT",
        "label": "USDT · Solana (SPL)",
        "short": "USDT · Solana",
        "chain": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
        "token": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
        "symbol": "USDT",
        "decimals": 6,
    },
    "solana:USDC": {
        "key": "solana:USDC",
        "network": "solana",
        "asset": "USDC",
        "label": "USDC · Solana (SPL)",
        "short": "USDC · Solana",
        "chain": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
        "token": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "symbol": "USDC",
        "decimals": 6,
    },
}

EVM_ADDRESS = re.compile(r"^0x[a-fA-F0-9]{40}$")
SOLANA_ADDRESS = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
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


def normalize_settlement_option(value: str) -> str:
    option = (value or "").strip()
    return option if option in SETTLEMENTS else ""


def normalize_settlement_network(value: str) -> str:
    network = (value or "").strip().lower()
    return network if network in {"bsc", "solana"} else ""


def settlement_option_for(network: str, asset: str) -> str:
    option = f"{normalize_settlement_network(network)}:{(asset or '').strip().upper()}"
    return option if option in SETTLEMENTS else ""


def settlement_address_valid(network: str, address: str) -> bool:
    network = normalize_settlement_network(network)
    address = (address or "").strip()
    if network == "bsc":
        return bool(address and address != ZERO_EVM and EVM_ADDRESS.match(address))
    if network == "solana":
        return bool(address and SOLANA_ADDRESS.match(address))
    return False


@dataclass(frozen=True)
class OpenRampKitConfig:
    base_url: str
    public_url: str
    api_key: str
    master_key: str
    webhook_secret: str
    settlement_option: str
    settlement_network: str
    settlement_asset: str
    settlement_address: str
    key_rotated_at: str

    @property
    def settlement(self) -> dict[str, object] | None:
        return SETTLEMENTS.get(self.settlement_option)

    @property
    def settlement_valid(self) -> bool:
        return bool(
            self.settlement
            and settlement_address_valid(self.settlement_network, self.settlement_address)
        )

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
    option = normalize_settlement_option(
        get_user_setting(db, user_id, "openramp_settlement_option", "").strip()
    )
    network = normalize_settlement_network(
        get_user_setting(db, user_id, OPENRAMP_SETTLEMENT_NETWORK_KEY, "").strip()
        or settings.openramp_settlement_network
    )
    asset = (
        get_user_setting(db, user_id, OPENRAMP_SETTLEMENT_ASSET_KEY, "").strip().upper()
        or settings.openramp_settlement_asset.strip().upper()
    )
    if not option:
        option = settlement_option_for(network, asset)
    info = SETTLEMENTS.get(option)
    if info:
        network = str(info["network"])
        asset = str(info["asset"])
    address = (
        get_user_setting(db, user_id, OPENRAMP_SETTLEMENT_ADDRESS_KEY, "").strip()
        or settings.openramp_settlement_address
    )
    return OpenRampKitConfig(
        base_url=base_url.rstrip("/"),
        public_url=public_url.rstrip("/"),
        api_key=api_key,
        master_key=settings.openramp_master_key,
        webhook_secret=settings.openramp_webhook_secret,
        settlement_option=option,
        settlement_network=network,
        settlement_asset=asset,
        settlement_address=address,
        key_rotated_at=get_user_setting(db, user_id, OPENRAMP_KEY_ROTATED_KEY, "").strip(),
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
    if config.master_key and config.base_url:
        ensure_user_payment_key(db, settings, user_id)
        config = get_openramp_config(db, settings, user_id)
    return OpenRampKitClient(
        config.base_url,
        config.api_key,
        timeout=settings.openramp_timeout_seconds if timeout is None else timeout,
        public_url=config.public_url,
        tenant_id=str(user_id),
        master_key=config.master_key,
        settlement_network=config.settlement_network,
        settlement_asset=config.settlement_asset,
        settlement_address=config.settlement_address,
    )


def _provision_client(config: OpenRampKitConfig, user_id: int) -> OpenRampKitClient:
    return OpenRampKitClient(
        config.base_url,
        "",
        public_url=config.public_url,
        tenant_id=str(user_id),
        master_key=config.master_key,
        settlement_network=config.settlement_network,
        settlement_asset=config.settlement_asset,
        settlement_address=config.settlement_address,
    )


def rotate_user_payment_key(
    db: Session,
    settings: Settings,
    user_id: int,
    *,
    actor: str = "system",
) -> str:
    """Pide a Payment una clave nueva para este tenant y revoca la anterior."""
    config = get_openramp_config(db, settings, user_id)
    if not config.base_url:
        raise OpenRampKitError("Payment no está configurado para emitir claves.")
    if config.master_key:
        client = _provision_client(config, user_id)
        key, rotated_at = client.rotate_tenant_key()
    else:
        # Solo desarrollo/tests: sin master key no hay registro remoto.
        key = "ork_local_" + secrets.token_urlsafe(32)
        rotated_at = datetime.now(UTC).isoformat()
    set_user_setting(db, user_id, OPENRAMP_API_KEY_KEY, key, actor=actor)
    set_user_setting(db, user_id, OPENRAMP_KEY_ROTATED_KEY, rotated_at, actor=actor)
    return key


def ensure_user_payment_key(
    db: Session,
    settings: Settings,
    user_id: int,
    *,
    actor: str = "system",
) -> str:
    """Garantiza una clave de Payment válida y única para el usuario.

    Si el usuario tiene la clave global antigua, no tiene fecha de rotación o
    Payment ya no la reconoce, se genera una nueva y se revoca la anterior.
    """
    config = get_openramp_config(db, settings, user_id)
    if config.api_key and config.key_rotated_at:
        if not config.master_key:
            return config.api_key
        client = _provision_client(config, user_id)
        try:
            if client.tenant_key_valid(config.api_key):
                return config.api_key
        except OpenRampKitError:
            pass
    return rotate_user_payment_key(db, settings, user_id, actor=actor)
