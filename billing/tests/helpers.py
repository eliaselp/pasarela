from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.invoices import create_invoice
from app.models import Invoice, PaymentAttempt, User
from app.users import create_user


def default_user_id(db: Session) -> int:
    user_id = db.scalar(select(User.id).order_by(User.id).limit(1))
    assert user_id is not None
    return int(user_id)


def create_tenant(
    app,
    *,
    username: str,
    password: str = "tenant-secret-123",
    email: str | None = None,
    api_key: str = "tenant-api-key",
    openramp_api_key: str = "tenant-openramp-key",
) -> tuple[int, str]:
    with app.state.db.session() as db:
        user, _ = create_user(
            db,
            app.state.settings,
            username=username,
            email=email,
            password=password,
            api_key=api_key,
            openramp_base_url="https://openramp.test",
            openramp_api_key=openramp_api_key,
        )
        return user.id, user.webhook_token


def create_invoice_record(
    db: Session,
    *,
    user_id: int | None = None,
    customer_email: str = "cliente@example.com",
    total_cents: int = 10_000,
    tax_rate_bps: int = 0,
) -> Invoice:
    # Construye una factura de una línea cuyo total sea exactamente total_cents
    # (sin impuesto) o con el impuesto indicado.
    if tax_rate_bps:
        base = int(total_cents * 10_000 / (10_000 + tax_rate_bps))
        unit = base
    else:
        unit = total_cents
    user_id = user_id or default_user_id(db)
    invoice = create_invoice(
        db,
        user_id=user_id,
        customer_name="Cliente Prueba",
        customer_email=customer_email,
        customer_phone="+15550100",
        description="Servicio de prueba",
        notes="Notas de prueba",
        items=[
            {
                "description": "Servicio",
                "quantity": 1,
                "unit_price_cents": unit,
            }
        ],
        tax_rate_bps=tax_rate_bps,
        prefix="INV",
        actor="test",
    )
    return invoice


def add_attempt(
    db: Session,
    invoice: Invoice,
    *,
    reference: str = "ref-test-1",
    state: str = "OPEN",
    filled_cents: int = 0,
    expires_in_days: int | None = 7,
) -> PaymentAttempt:
    expires = (
        datetime.now(UTC) + timedelta(days=expires_in_days)
        if expires_in_days is not None
        else None
    )
    attempt = PaymentAttempt(
        user_id=invoice.user_id,
        invoice_id=invoice.id,
        reference_id=reference,
        url=f"https://openramp.test/checkout?c={reference}",
        state=state,
        requested_amount_cents=invoice.total_cents - invoice.paid_amount_cents,
        filled_amount_cents=filled_cents,
        expires_at=expires,
    )
    invoice.payment_reference_id = reference
    invoice.payment_url = attempt.url
    invoice.last_payment_state = state
    if invoice.status == "draft":
        invoice.status = "open"
    db.add(attempt)
    db.add(invoice)
    db.commit()
    db.refresh(attempt)
    db.refresh(invoice)
    return attempt


TEST_WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"pasarela-test-only-secret").decode()


def checkout_payload(session_id: str, amount: str = "10.00", network: str = "bsc") -> dict:
    return {
        "sessionId": session_id,
        "checkoutUrl": f"https://payment.test/checkout?c={session_id}",
        "amount": amount,
        "network": network,
        "currency": "USDT",
        "expiresAt": "2026-12-31T00:00:00.000Z",
    }


def openramp_event(
    invoice: Invoice,
    reference: str,
    *,
    status: str = "succeeded",
    received: str | None = None,
    event_type: str | None = None,
    invoice_id: str | None = None,
    tx_hash: str = "0xabc123",
    event_id: str | None = None,
) -> dict:
    succeeded = status == "succeeded"
    amount = received if received is not None else f"{invoice.total_cents / 100:.2f}"
    type_ = event_type or ("session.succeeded" if succeeded else "session.processing")
    sequence = secrets.token_hex(8)
    return {
        "id": event_id or f"evt_{sequence}",
        "object": "event",
        "apiVersion": 1,
        "type": type_,
        "createdAt": "2026-12-01T00:00:00.000Z",
        "livemode": False,
        "sessionId": reference,
        "data": {
            "object": {
                "session": {
                    "id": reference,
                    "direction": "deposit",
                    "status": status,
                    "userId": f"billing:{invoice.number}",
                    "metadata": {"invoiceId": invoice_id or invoice.number},
                    "destination": {
                        "type": "crypto",
                        "chain": "eip155:56",
                        "token": "0x55d398326f99059fF775485246999027B3197955",
                        "symbol": "USDT",
                        "decimals": 18,
                        "address": "0x000000000000000000000000000000000000dEaD",
                    },
                    "step": {"state": "COMPLETED" if succeeded else "PAYMENT", "transitions": []},
                    "result": {
                        "method": "wallet",
                        "provider": "Relay",
                        "input": {
                            "value": amount,
                            "asset": {"kind": "crypto", "chain": "eip155:8453", "token": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", "symbol": "USDC", "decimals": 6},
                        },
                        "output": {
                            "value": amount,
                            "asset": {"kind": "crypto", "chain": "eip155:56", "token": "0x55d398326f99059fF775485246999027B3197955", "symbol": "USDT", "decimals": 18},
                        },
                        "outputConfirmed": True,
                        "fees": [],
                        "transactions": [
                            {"role": "destination", "chain": "eip155:56", "hash": tx_hash}
                        ],
                        "delivery": {"status": "ok"},
                    },
                    "expiresAt": "2026-12-31T00:00:00.000Z",
                    "livemode": False,
                }
            }
        },
    }


def post_webhook(
    client: TestClient,
    event: dict,
    secret: str = TEST_WEBHOOK_SECRET,
    path: str = "/webhooks/openrampkit",
):
    raw = json.dumps(event, separators=(",", ":")).encode()
    event_id = str(event.get("id") or f"evt_{secrets.token_hex(8)}")
    ts = str(int(time.time()))
    if secret.startswith("whsec_"):
        try:
            key = base64.b64decode(secret[6:], validate=True)
        except Exception:
            key = secret.encode()
    else:
        key = secret.encode()
    digest = hmac.new(key, f"{event_id}.{ts}.".encode() + raw, hashlib.sha256).digest()
    signature = "v1," + base64.b64encode(digest).decode()
    return client.post(
        path,
        content=raw,
        headers={
            "webhook-id": event_id,
            "webhook-timestamp": ts,
            "webhook-signature": signature,
            "content-type": "application/json",
        },
    )

def login_as(
    client: TestClient,
    username: str,
    password: str = "admin-secret-123",
) -> None:
    response = client.get("/login")
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert match, response.text[:500]
    response = client.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": match.group(1),
            "next": "/admin",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text[:500]


def login(client: TestClient, password: str = "admin-secret-123") -> None:
    login_as(client, "admin", password)
