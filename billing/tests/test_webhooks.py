from __future__ import annotations

from sqlalchemy import select

from app.models import Invoice, PaymentAttempt
from tests.helpers import (
    add_attempt,
    create_invoice_record,
    openramp_event,
    post_webhook,
)


def _load(app, invoice_id: int) -> Invoice:
    db = app.state.db.session()
    try:
        invoice = db.get(Invoice, invoice_id)
        assert invoice is not None
        _ = invoice.items
        _ = invoice.payments
        db.expunge(invoice)
        return invoice
    finally:
        db.close()


def _load_attempt(app, reference: str) -> PaymentAttempt:
    db = app.state.db.session()
    try:
        attempt = db.scalar(
            select(PaymentAttempt).where(PaymentAttempt.reference_id == reference)
        )
        assert attempt is not None
        db.expunge(attempt)
        return attempt
    finally:
        db.close()


def test_webhook_succeeded_is_idempotent(app, client):
    db = app.state.db.session()
    try:
        invoice = create_invoice_record(db, total_cents=10000)
        add_attempt(db, invoice, reference="ref-hook-1")
        invoice_id = invoice.id
    finally:
        db.close()

    event = openramp_event(
        _load(app, invoice_id),
        "ref-hook-1",
        received="100.00",
        tx_hash="0xfeed",
        event_id="evt_fixed_1",
    )
    response = post_webhook(client, event)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "paid"

    loaded = _load(app, invoice_id)
    assert loaded.status == "paid"
    assert loaded.paid_amount_cents == 10000
    assert loaded.paid_tx_hash == "0xfeed"
    assert loaded.paid_at is not None

    duplicate = post_webhook(client, event)
    assert duplicate.status_code == 200
    assert duplicate.json().get("duplicate") is True

    regression = post_webhook(
        client,
        openramp_event(
            _load(app, invoice_id),
            "ref-hook-1",
            status="processing",
            event_type="session.processing",
            received="0",
        ),
    )
    assert regression.status_code == 200
    loaded = _load(app, invoice_id)
    assert loaded.status == "paid"
    assert loaded.paid_amount_cents == 10000
    assert _load_attempt(app, "ref-hook-1").state == "FILLED"


def test_webhook_partial_then_full(app, client):
    db = app.state.db.session()
    try:
        invoice = create_invoice_record(db, total_cents=10000)
        add_attempt(db, invoice, reference="ref-hook-2")
        invoice_id = invoice.id
    finally:
        db.close()

    partial = post_webhook(
        client,
        openramp_event(_load(app, invoice_id), "ref-hook-2", received="40.00"),
    )
    assert partial.status_code == 200
    loaded = _load(app, invoice_id)
    assert loaded.status == "partially_paid"
    assert loaded.paid_amount_cents == 4000

    late_open = post_webhook(
        client,
        openramp_event(
            _load(app, invoice_id),
            "ref-hook-2",
            status="processing",
            event_type="session.processing",
            received="0",
        ),
    )
    assert late_open.status_code == 200
    loaded = _load(app, invoice_id)
    assert loaded.status == "partially_paid"
    assert loaded.paid_amount_cents == 4000

    full = post_webhook(
        client,
        openramp_event(_load(app, invoice_id), "ref-hook-2", received="100.00"),
    )
    assert full.status_code == 200
    loaded = _load(app, invoice_id)
    assert loaded.status == "paid"
    assert loaded.paid_amount_cents == 10000


def test_webhook_invalid_signature(app, client):
    db = app.state.db.session()
    try:
        invoice = create_invoice_record(db, total_cents=10000)
        add_attempt(db, invoice, reference="ref-hook-3")
        event = openramp_event(invoice, "ref-hook-3")
        invoice_id = invoice.id
    finally:
        db.close()

    response = client.post(
        "/webhooks/openrampkit",
        json=event,
        headers={
            "webhook-id": event["id"],
            "webhook-timestamp": "1796130000",
            "webhook-signature": "v1,deadbeef",
        },
    )
    assert response.status_code == 401
    assert _load(app, invoice_id).status == "open"


def test_webhook_unknown_reference_is_acknowledged(app, client):
    db = app.state.db.session()
    try:
        invoice = create_invoice_record(db, total_cents=10000)
    finally:
        db.close()
    event = openramp_event(invoice, "does-not-exist")
    response = post_webhook(client, event)
    assert response.status_code == 200
    assert response.json().get("ignored") is True


def test_webhook_rejects_invoice_id_mismatch(app, client):
    db = app.state.db.session()
    try:
        invoice = create_invoice_record(db, total_cents=10000)
        add_attempt(db, invoice, reference="ref-mismatch")
        invoice_id = invoice.id
    finally:
        db.close()

    event = openramp_event(_load(app, invoice_id), "ref-mismatch", invoice_id="INV-OTRA")
    response = post_webhook(client, event)
    assert response.status_code == 400
    loaded = _load(app, invoice_id)
    assert loaded.status == "open"
    assert loaded.paid_amount_cents == 0
