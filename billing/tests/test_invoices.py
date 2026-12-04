from __future__ import annotations

import json
from decimal import Decimal

import httpx
import respx

from app.invoices import create_invoice, ensure_payment_link, reconcile_invoice
from app.openramp import OpenRampKitClient
from app.pdf import build_invoice_pdf
from tests.helpers import default_user_id


def test_invoice_totals_and_number(app):
    db = app.state.db.session()
    try:
        invoice = create_invoice(
            db,
            user_id=default_user_id(db),
            customer_name="ACME",
            customer_email="acme@example.com",
            customer_phone=None,
            description="Proyecto",
            notes="",
            items=[
                {"description": "Diseño", "quantity": 2, "unit_price_cents": 5000},
                {"description": "Hosting", "quantity": 1, "unit_price_cents": 2500},
            ],
            tax_rate_bps=1600,
            prefix="INV",
        )
        assert invoice.total_cents == 14500
        assert invoice.subtotal_cents == 12500
        assert invoice.tax_cents == 2000
        assert invoice.number.startswith("INV-")
        assert invoice.number.endswith("00001")
        assert invoice.public_token
        assert invoice.status == "draft"
        assert len(invoice.items) == 2
    finally:
        db.close()


def test_openramp_create_payment_payload(app):
    db = app.state.db.session()
    try:
        invoice = create_invoice(
            db,
            user_id=default_user_id(db),
            customer_name="ACME",
            customer_email="acme@example.com",
            customer_phone=None,
            description="",
            notes="",
            items=[{"description": "Servicio", "quantity": 1, "unit_price_cents": 12345}],
            tax_rate_bps=0,
        )
        with respx.mock(assert_all_called=True) as mock:
            route = mock.post("https://openramp.test/api/checkout").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "sessionId": "ref-123",
                        "checkoutUrl": "https://payment.test/checkout?c=ref-123",
                        "amount": "123.45",
                        "network": "bsc",
                        "currency": "USDT",
                    },
                )
            )
            attempt = ensure_payment_link(db, invoice, app.state.settings, app.state.openramp)
            request = route.calls[0].request
            body = json.loads(request.content)
            assert request.headers["X-App-Key"] == "test-openramp-key"
            assert body["email"] == "acme@example.com"
            assert body["amount"] == "123.45"
            assert body["invoiceId"] == invoice.number
            assert body["tenantId"] == str(invoice.user_id)
            assert body["settlementNetwork"] == "bsc"
            assert body["settlementAsset"] == "USDT"
            assert body["settlementAddress"] == "0x000000000000000000000000000000000000dEaD"
            assert attempt.reference_id == "ref-123"
            assert attempt.url.startswith("https://payment.test/checkout")
            assert invoice.status == "open"
            assert invoice.payment_reference_id == "ref-123"
    finally:
        db.close()


def test_partial_payment_new_link_uses_remaining_amount(app):
    db = app.state.db.session()
    try:
        invoice = create_invoice(
            db,
            user_id=default_user_id(db),
            customer_name="ACME",
            customer_email="acme@example.com",
            customer_phone=None,
            description="",
            notes="",
            items=[{"description": "Servicio", "quantity": 1, "unit_price_cents": 10000}],
            tax_rate_bps=0,
        )
        from tests.helpers import add_attempt

        add_attempt(db, invoice, reference="ref-partial", state="PARTIALLY_FILLED", filled_cents=4000)
        invoice.paid_amount_cents = 4000
        invoice.status = "partially_paid"
        db.add(invoice)
        db.commit()

        with respx.mock(assert_all_called=True) as mock:
            route = mock.post("https://openramp.test/api/checkout").mock(
                return_value=httpx.Response(
                    200,
                    json={"sessionId": "ref-remaining", "checkoutUrl": "https://payment.test/checkout?c=ref-remaining", "amount": "60.00", "network": "bsc", "currency": "USDT"},
                )
            )
            from app.invoices import ensure_payment_link

            new_attempt = ensure_payment_link(
                db, invoice, app.state.settings, app.state.openramp, force_new=True
            )
            body = json.loads(route.calls[0].request.content)
            assert body["amount"] == "60.00"
            assert new_attempt.requested_amount_cents == 6000
            assert new_attempt.reference_id == "ref-remaining"
            assert invoice.status == "partially_paid"
    finally:
        db.close()


def test_openramp_client_applies_timeout_and_parses_status():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-App-Key"] == "k"
        assert request.url.path == "/api/checkout/ref-1"
        return httpx.Response(
            200,
            json={
                "sessionId": "ref-1",
                "status": "succeeded",
                "amount": "10.00",
                "received": "10.00",
                "receivedConfirmed": True,
                "currency": "USDT",
                "transactions": [{"hash": "0xdeadbeef", "role": "destination", "chain": "eip155:56"}],
            },
        )

    client = OpenRampKitClient("https://openramp.test", "k", transport=httpx.MockTransport(handler))
    status = client.get_payment("ref-1")
    assert status.state == "FILLED"
    assert status.filled_amount_usd == Decimal("10.00")
    assert status.raw["payment_info"][0]["transaction_hash"] == "0xdeadbeef"


def test_reconcile_marks_paid(app):
    db = app.state.db.session()
    try:
        invoice = create_invoice(
            db,
            user_id=default_user_id(db),
            customer_name="ACME",
            customer_email="acme@example.com",
            customer_phone=None,
            description="",
            notes="",
            items=[{"description": "Servicio", "quantity": 1, "unit_price_cents": 10000}],
            tax_rate_bps=0,
        )
        from tests.helpers import add_attempt

        add_attempt(db, invoice, reference="ref-reconcile")
        with respx.mock(assert_all_called=True) as mock:
            mock.get("https://openramp.test/api/checkout/ref-reconcile").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "sessionId": "ref-reconcile",
                        "status": "succeeded",
                        "amount": "100.00",
                        "received": "100.00",
                        "receivedConfirmed": True,
                        "currency": "USDT",
                        "transactions": [{"hash": "0xdeadbeef", "role": "destination", "chain": "eip155:56"}],
                    },
                )
            )
            became_paid = reconcile_invoice(db, invoice, app.state.openramp)
        assert became_paid is True
        assert invoice.status == "paid"
        assert invoice.paid_amount_cents == 10000
        assert invoice.paid_tx_hash == "0xdeadbeef"
        assert invoice.paid_at is not None
    finally:
        db.close()


def test_pdf_generation(app):
    db = app.state.db.session()
    try:
        invoice = create_invoice(
            db,
            user_id=default_user_id(db),
            customer_name="ACME",
            customer_email="acme@example.com",
            customer_phone="+15550100",
            description="Proyecto",
            notes="Gracias por su compra.",
            items=[{"description": "Servicio", "quantity": 1, "unit_price_cents": 10000}],
            tax_rate_bps=1600,
        )
        pdf = build_invoice_pdf(invoice, app.state.settings)
        assert pdf.startswith(b"%PDF")
        assert len(pdf) > 1000
    finally:
        db.close()
