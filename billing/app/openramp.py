"""Cliente HTTP para el servicio de pagos OpenRampKit.

Billing crea una sesión de checkout en el servicio `payments` (OpenRampKit),
recibe una URL firmada y espera el webhook `session.succeeded`. El servicio
`payments` es el único que habla con Relay/LI.FI y con las wallets; Billing
nunca ve claves de proveedores ni secretos de wallet.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)


class OpenRampKitError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, detail: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class PaymentLink:
    reference_id: str
    checkout_url: str
    raw: dict


@dataclass(frozen=True)
class PaymentStatus:
    reference_id: str
    state: str
    amount_usd: Decimal | None
    filled_amount_usd: Decimal | None
    currency: str | None
    raw: dict


def cents_to_usd(cents: int) -> str:
    return f"{Decimal(cents) / Decimal(100):.2f}"


def usd_string_to_cents(value: str | float | Decimal | None) -> int:
    if value is None:
        return 0
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return 0
    return int((amount * 100).quantize(Decimal(1)))


def customer_id_for_email(email: str) -> str:
    normalized = email.strip().lower().encode("utf-8")
    return "CUS-" + hashlib.sha256(normalized).hexdigest()[:16].upper()


def format_expire(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _header(headers: Mapping[str, str] | Any, name: str) -> str | None:
    if hasattr(headers, "get"):
        value = headers.get(name)
        if value is not None:
            return str(value)
    for key, value in dict(headers).items():
        if key.lower() == name.lower():
            return str(value)
    return None


class OpenRampKitClient:
    """Cliente server-to-server de Billing contra el servicio `payments`."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
        public_url: str | None = None,
        tenant_id: str = "",
        master_key: str = "",
        settlement_network: str = "",
        settlement_asset: str = "",
        settlement_address: str = "",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.public_url = (public_url or base_url).rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport
        self.tenant_id = tenant_id.strip()
        self.master_key = master_key
        self.settlement_network = settlement_network.strip().lower()
        self.settlement_asset = settlement_asset.strip().upper()
        self.settlement_address = settlement_address.strip()

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            headers={
                "X-App-Key": self.api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            transport=self._transport,
        )

    def create_payment(
        self,
        *,
        customer_email: str,
        customer_id: str,
        amount_cents: int,
        invoice_id: str,
        expire: datetime | None = None,
        currency: str | None = None,
        network: str | None = None,
        ttl_minutes: int | None = None,
    ) -> PaymentLink:
        if amount_cents <= 0:
            raise OpenRampKitError("El monto debe ser mayor que cero")
        if not self.tenant_id:
            raise OpenRampKitError("La clave de Payment no tiene un tenant asignado.")
        if not self.settlement_network or not self.settlement_asset or not self.settlement_address:
            raise OpenRampKitError("La red, el activo y la wallet de liquidación no están configurados.")

        payload: dict[str, Any] = {
            "tenantId": self.tenant_id,
            "invoiceId": invoice_id,
            "amount": cents_to_usd(amount_cents),
            "email": customer_email,
            "settlementNetwork": self.settlement_network,
            "settlementAsset": self.settlement_asset,
            "settlementAddress": self.settlement_address,
            "metadata": {"customerId": customer_id},
        }
        if ttl_minutes is not None:
            payload["ttlMinutes"] = ttl_minutes
        # Billing factura en USD. El servicio `payments` fija el destino en USDT
        # (BSC o Solana) y restringe los métodos a wallet/bridge.
        if currency and currency.upper() not in {"USD", "USDT", "USDC"}:
            payload["currency"] = currency.upper()
        if network:
            payload["network"] = network

        with self._client() as client:
            try:
                response = client.post("/api/checkout", json=payload)
            except httpx.HTTPError as exc:
                raise OpenRampKitError(f"No se pudo conectar con OpenRampKit: {exc}") from exc

        if response.status_code not in (200, 201):
            detail = response.text[:1000]
            logger.error("OpenRampKit create_checkout falló status=%s detail=%s", response.status_code, detail)
            raise OpenRampKitError(
                f"OpenRampKit respondió {response.status_code} al crear el checkout",
                status_code=response.status_code,
                detail=detail,
            )

        try:
            data = response.json()
            reference_id = str(data["sessionId"])
            checkout_url = str(data["checkoutUrl"])
        except (KeyError, ValueError, TypeError) as exc:
            raise OpenRampKitError(
                "Respuesta inesperada de OpenRampKit al crear el checkout",
                detail=response.text[:1000],
            ) from exc

        return PaymentLink(reference_id=reference_id, checkout_url=checkout_url, raw=data)

    def _admin_client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            headers={
                "Authorization": f"Bearer {self.master_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            transport=self._transport,
        )

    def rotate_tenant_key(self) -> tuple[str, str]:
        if not self.master_key or not self.tenant_id:
            raise OpenRampKitError("Falta la master key o el tenant de Payment.")
        with self._admin_client() as client:
            try:
                response = client.post("/api/admin/tenants", json={"tenantId": self.tenant_id})
            except httpx.HTTPError as exc:
                raise OpenRampKitError(f"No se pudo conectar con Payment: {exc}") from exc
        if response.status_code not in (200, 201):
            raise OpenRampKitError(
                f"Payment respondió {response.status_code} al rotar la clave",
                status_code=response.status_code,
                detail=response.text[:500],
            )
        try:
            data = response.json()
            return str(data["apiKey"]), str(data["rotatedAt"])
        except (KeyError, ValueError, TypeError) as exc:
            raise OpenRampKitError("Respuesta inesperada de Payment al rotar la clave") from exc

    def tenant_key_valid(self, api_key: str) -> bool:
        if not self.master_key or not self.tenant_id or not api_key:
            return False
        with self._admin_client() as client:
            try:
                response = client.post(
                    "/api/admin/tenants/verify",
                    json={"tenantId": self.tenant_id, "apiKey": api_key},
                )
            except httpx.HTTPError as exc:
                raise OpenRampKitError(f"No se pudo conectar con Payment: {exc}") from exc
        if response.status_code == 404:
            return False
        if response.status_code != 200:
            raise OpenRampKitError(
                f"Payment respondió {response.status_code} al verificar la clave",
                status_code=response.status_code,
            )
        return bool(response.json().get("valid"))

    def get_payment(self, reference_id: str) -> PaymentStatus:
        with self._client() as client:
            try:
                response = client.get(f"/api/checkout/{quote(reference_id, safe='')}")
            except httpx.HTTPError as exc:
                raise OpenRampKitError(f"No se pudo conectar con OpenRampKit: {exc}") from exc

        if response.status_code != 200:
            raise OpenRampKitError(
                f"OpenRampKit respondió {response.status_code} al consultar el pago",
                status_code=response.status_code,
                detail=response.text[:1000],
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise OpenRampKitError("Respuesta no JSON de OpenRampKit", detail=response.text[:1000]) from exc

        status = str(data.get("status") or "requires_payment_method").lower()
        if status == "succeeded":
            state = "FILLED"
        elif status in {"failed", "canceled", "expired", "refunded"}:
            state = "CANCELLED"
        else:
            state = "OPEN"

        amount = _to_decimal(data.get("amount"))
        received = _to_decimal(data.get("received") or data.get("output"))
        if state == "FILLED" and received is None:
            received = amount

        raw = dict(data)
        raw["status"] = state
        if amount is not None:
            raw["amountInUSD"] = str(amount)
        if received is not None:
            raw["filled_amount_in_usd"] = str(received)
        if data.get("currency"):
            raw["currency"] = str(data["currency"])
        txs = data.get("transactions")
        if isinstance(txs, list) and txs:
            raw["payment_info"] = [
                {
                    "transaction_hash": tx.get("hash"),
                    "role": tx.get("role"),
                    "chain": tx.get("chain"),
                }
                for tx in txs
                if isinstance(tx, dict) and tx.get("hash")
            ]
        return PaymentStatus(
            reference_id=str(data.get("sessionId") or reference_id),
            state=state,
            amount_usd=amount,
            filled_amount_usd=received,
            currency=data.get("currency"),
            raw=raw,
        )

    def health(self) -> dict:
        with self._client() as client:
            try:
                response = client.get("/api/health")
            except httpx.HTTPError as exc:
                raise OpenRampKitError(f"No se pudo conectar con OpenRampKit: {exc}") from exc
        if response.status_code != 200:
            raise OpenRampKitError(f"OpenRampKit respondió {response.status_code} en /api/health")
        try:
            data = response.json()
        except ValueError as exc:
            raise OpenRampKitError("Respuesta no JSON de OpenRampKit") from exc
        return data if isinstance(data, dict) else {}

    @staticmethod
    def verify_webhook(
        raw_body: bytes,
        headers: Mapping[str, str] | Any,
        secret: str,
        *,
        tolerance_sec: int = 300,
        now: float | None = None,
    ) -> bool:
        """Verifica un webhook Standard Webhooks de OpenRampKit."""
        event_id = _header(headers, "webhook-id")
        timestamp = _header(headers, "webhook-timestamp")
        signature = _header(headers, "webhook-signature")
        if not event_id or not timestamp or not signature:
            return False
        try:
            ts = int(timestamp)
        except ValueError:
            return False
        current = time.time() if now is None else now
        if abs(current - ts) > tolerance_sec:
            return False

        if secret.startswith("whsec_"):
            try:
                key = base64.b64decode(secret[len("whsec_") :], validate=True)
            except (ValueError, TypeError, binascii.Error):
                return False
        else:
            # Compatibilidad con un secreto crudo de 16+ caracteres.
            key = secret.encode("utf-8")
        expected = base64.b64encode(
            hmac.new(key, f"{event_id}.{timestamp}.".encode() + raw_body, hashlib.sha256).digest()
        ).decode()
        for candidate in signature.split():
            value = candidate[3:] if candidate.startswith("v1,") else candidate
            if hmac.compare_digest(value, expected):
                return True
        return False


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def parse_webhook_payload(raw_body: bytes) -> dict:
    try:
        data = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OpenRampKitError("Webhook con JSON inválido") from exc
    if not isinstance(data, dict):
        raise OpenRampKitError("Webhook con payload inesperado")
    return data
