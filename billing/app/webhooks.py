"""Webhooks firmados de OpenRampKit (Standard Webhooks)."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.app_settings import get_reply_to_email
from app.config import Settings
from app.db import get_db
from app.invoices import apply_payment_status, mark_receipt_sent
from app.mailer import send_receipt_email
from app.models import Invoice, PaymentAttempt, User, WebhookEvent, utcnow
from app.openramp import OpenRampKitClient, OpenRampKitError, parse_webhook_payload
from app.pdf import build_invoice_pdf
from app.users import default_user

logger = logging.getLogger(__name__)

router = APIRouter()

FINAL_FAILURE_STATUSES = {"failed", "canceled", "cancelled", "expired", "refunded", "reversed"}


def _send_receipt_task(
    invoice_id: int,
    session_factory,
    settings: Settings,
    user_id: int,
) -> None:
    db = session_factory()
    try:
        invoice = db.get(Invoice, invoice_id)
        if not invoice or invoice.receipt_sent_at or not settings.smtp_configured:
            return
        pdf_bytes = build_invoice_pdf(invoice, settings)
        send_receipt_email(
            invoice,
            settings,
            pdf_bytes,
            reply_to=get_reply_to_email(db, user_id),
        )
        mark_receipt_sent(db, invoice)
        logger.info("Recibo enviado para %s", invoice.number)
    except Exception:
        logger.exception("No se pudo enviar el recibo de la factura %s", invoice_id)
    finally:
        db.close()


def _find_attempt(
    db: Session,
    reference_id: str,
    token: str | None,
) -> tuple[User | None, PaymentAttempt | None]:
    if token:
        user = db.scalar(
            select(User).where(User.webhook_token == token, User.is_active.is_(True))
        )
        if not user:
            return None, None
        attempt = db.scalar(
            select(PaymentAttempt).where(
                PaymentAttempt.user_id == user.id,
                PaymentAttempt.reference_id == reference_id,
            )
        )
        return user, attempt

    attempt = db.scalar(
        select(PaymentAttempt).where(PaymentAttempt.reference_id == reference_id)
    )
    if not attempt:
        return None, None
    invoice = db.get(Invoice, attempt.invoice_id)
    if not invoice:
        return None, attempt
    user = db.get(User, invoice.user_id)
    return (user if user and user.is_active else None), attempt


def _result_amount(result: dict[str, Any], *, succeeded: bool, requested_cents: int) -> str:
    if not succeeded:
        return "0"
    output = result.get("output") or {}
    value = output.get("value") if isinstance(output, dict) else None
    if value:
        return str(value)
    input_asset = (result.get("input") or {}).get("asset") or {}
    if isinstance(input_asset, dict) and str(input_asset.get("currency", "")).upper() in {"USD", "USDT"}:
        input_value = (result.get("input") or {}).get("value")
        if input_value:
            return str(input_value)
    return f"{requested_cents / 100:.2f}"


def _normalize_event(
    event: dict[str, Any],
    attempt: PaymentAttempt,
    invoice: Invoice,
) -> tuple[str, dict[str, Any]]:
    """Convierte un evento OpenRampKit al payload que entiende `apply_payment_status`."""
    data = event.get("data") or {}
    obj = (data.get("object") or {}) if isinstance(data, dict) else {}
    session = (obj.get("session") or {}) if isinstance(obj, dict) else {}
    event_type = str(event.get("type") or "")
    status = str(session.get("status") or "").lower()

    succeeded = event_type == "session.succeeded" or status == "succeeded"
    if succeeded:
        state = "FILLED"
    elif status in FINAL_FAILURE_STATUSES:
        state = "CANCELLED"
    else:
        state = "OPEN"

    result = session.get("result") or {}
    if not isinstance(result, dict):
        result = {}
    received = _result_amount(result, succeeded=succeeded, requested_cents=attempt.requested_amount_cents)
    output = result.get("output") or {}
    input_ = result.get("input") or {}
    currency = None
    if isinstance(output, dict):
        currency = (output.get("asset") or {}).get("symbol")
    if not currency and isinstance(input_, dict):
        currency = (input_.get("asset") or {}).get("currency")

    transactions = result.get("transactions") or []
    info: list[dict[str, Any]] = []
    if isinstance(transactions, list):
        for tx in transactions:
            if not isinstance(tx, dict) or not tx.get("hash"):
                continue
            info.append(
                {
                    "transaction_hash": tx.get("hash"),
                    "role": tx.get("role"),
                    "chain": tx.get("chain"),
                }
            )
        # `apply_payment_status` guarda el último hash; prioriza la entrega.
        info.sort(key=lambda x: 1 if x.get("role") in {"destination", "settlement"} else 0)

    payload: dict[str, Any] = {
        "reference_id": attempt.reference_id,
        "invoice_id": invoice.number,
        "status": state,
        "amountInUSD": f"{attempt.requested_amount_cents / 100:.2f}",
        "filled_amount_in_usd": received,
        "currency": currency or "USDT",
        "payment_info": info,
        "openramp_event": event_type,
        "openramp_session_status": status or None,
    }
    return state, payload


async def _handle_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session,
    token: str | None,
):
    settings: Settings = request.app.state.settings
    raw_body = await request.body()
    if len(raw_body) > settings.openramp_max_webhook_bytes:
        return JSONResponse({"error": "Payload demasiado grande"}, status_code=413)

    if not settings.openramp_webhook_secret:
        logger.error("Webhook de OpenRampKit recibido sin OPENRAMP_WEBHOOK_SECRET configurado")
        return JSONResponse({"error": "Webhook no configurado"}, status_code=503)
    if not OpenRampKitClient.verify_webhook(
        raw_body,
        request.headers,
        settings.openramp_webhook_secret,
    ):
        logger.warning(
            "Webhook de OpenRampKit con firma inválida desde %s",
            request.client.host if request.client else "?",
        )
        return JSONResponse({"error": "Firma inválida"}, status_code=401)

    try:
        event = parse_webhook_payload(raw_body)
    except OpenRampKitError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    event_id = str(event.get("id") or request.headers.get("webhook-id") or "").strip()
    event_hash = hashlib.sha256(
        (event_id or raw_body.decode("utf-8", errors="replace")).encode()
    ).hexdigest()
    existing = db.scalar(select(WebhookEvent).where(WebhookEvent.event_hash == event_hash))
    if existing and existing.processed_at:
        return JSONResponse({"ok": True, "duplicate": True})

    data = event.get("data") or {}
    obj = (data.get("object") or {}) if isinstance(data, dict) else {}
    session = (obj.get("session") or {}) if isinstance(obj, dict) else {}
    reference_id = str(event.get("sessionId") or session.get("id") or "").strip()
    event_type = str(event.get("type") or "")
    if not reference_id:
        return JSONResponse({"ok": True, "ignored": True})

    user, attempt = _find_attempt(db, reference_id, token)
    if token and not user:
        return JSONResponse({"error": "Webhook no encontrado"}, status_code=404)

    if not attempt or not user:
        logger.warning("Webhook de referencia desconocida: %s", reference_id)
        db.add(
            WebhookEvent(
                user_id=user.id if user else None,
                event_hash=event_hash,
                reference_id=reference_id or None,
                status=event_type[:32] or None,
                payload_json=raw_body.decode("utf-8", errors="replace")[:16000],
                processed_at=utcnow(),
                error="reference_id desconocido",
            )
        )
        db.commit()
        return JSONResponse({"ok": True, "ignored": True})

    invoice = db.get(Invoice, attempt.invoice_id)
    if not invoice or invoice.user_id != user.id:
        return JSONResponse({"ok": True, "ignored": True})

    metadata = session.get("metadata") if isinstance(session, dict) else None
    payload_invoice = None
    if isinstance(metadata, dict):
        payload_invoice = metadata.get("invoiceId") or metadata.get("invoice")
    if payload_invoice and str(payload_invoice) != invoice.number:
        logger.error(
            "Webhook con invoice_id inconsistente: payload=%s local=%s ref=%s",
            payload_invoice,
            invoice.number,
            reference_id,
        )
        return JSONResponse({"error": "invoice_id inconsistente"}, status_code=400)

    state, payload = _normalize_event(event, attempt, invoice)

    if event_type == "session.reversed":
        # Un bridge puede revertir excepcionalmente. No se desacredita solo:
        # se marca para revisión y se conserva el pago para un operador.
        logger.error(
            "Pago revertido para %s ref=%s: revisar manualmente", invoice.number, reference_id
        )
        invoice.last_payment_state = "REVERSED"
        db.add(invoice)
        db.add(
            WebhookEvent(
                user_id=user.id,
                event_hash=event_hash,
                reference_id=reference_id,
                invoice_id=invoice.id,
                status="REVERSED",
                payload_json=raw_body.decode("utf-8", errors="replace")[:16000],
                processed_at=utcnow(),
            )
        )
        db.commit()
        return JSONResponse({"ok": True, "status": invoice.status, "reversed": True})

    try:
        became_paid = apply_payment_status(
            db, invoice, attempt, payload, actor="openramp-webhook"
        )
    except Exception:
        db.rollback()
        logger.exception("Error procesando webhook %s para %s", event_type, invoice.number)
        return JSONResponse({"error": "Error temporal"}, status_code=500)

    event_row = existing or WebhookEvent(
        user_id=user.id,
        event_hash=event_hash,
        reference_id=reference_id,
        invoice_id=invoice.id,
        status=state[:32],
        payload_json=raw_body.decode("utf-8", errors="replace")[:16000],
    )
    event_row.user_id = user.id
    event_row.invoice_id = invoice.id
    event_row.status = state[:32]
    event_row.processed_at = utcnow()
    event_row.error = None
    db.add(event_row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("No se pudo registrar el evento de webhook")

    if became_paid and not invoice.receipt_sent_at and settings.smtp_configured:
        background_tasks.add_task(
            _send_receipt_task,
            invoice.id,
            request.app.state.db.session_factory,
            settings,
            user.id,
        )

    return JSONResponse({"ok": True, "status": invoice.status})


@router.post("/webhooks/openrampkit")
async def openramp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return await _handle_webhook(request, background_tasks, db, None)


@router.post("/webhooks/openrampkit/{token}")
async def openramp_webhook_scoped(
    request: Request,
    token: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return await _handle_webhook(request, background_tasks, db, token)


@router.post("/webhooks/openramp")
async def openramp_webhook_legacy(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Compatibilidad con la URL anterior /webhooks/openramp."""
    return await _handle_webhook(request, background_tasks, db, None)
