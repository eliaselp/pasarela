"""Recuperación de contraseña por correo.

El token se guarda hasheado en la cuenta y se envía únicamente dentro del
link. No se revela si un correo existe.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.security import LoginRateLimiter, verify_csrf
from app.users import (
    UserError,
    find_user_by_email,
    issue_password_reset,
    reset_password_with_token,
    user_for_reset_token,
)
from app.web import client_ip, flash, redirect, render

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/forgot-password")
def forgot_password_page(request: Request, sent: int = 0):
    return render(request, "forgot_password.html", {"sent": bool(sent)})


@router.post("/forgot-password")
async def forgot_password_submit(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))
    limiter: LoginRateLimiter = request.app.state.reset_limiter
    ip = client_ip(request)
    if limiter.is_blocked(ip):
        flash(request, "Demasiadas solicitudes. Espera unos minutos.", "error")
        return redirect("/forgot-password")
    limiter.record_failure(ip)

    email = str(form.get("email") or "").strip()
    user = find_user_by_email(db, email)
    if user:
        try:
            issue_password_reset(db, user, request.app.state.settings)
        except Exception as exc:  # noqa: BLE001
            # No exponemos si el correo existe ni el detalle del SMTP.
            logger.warning("No se pudo enviar reset para user=%s: %s", user.id, exc)

    flash(
        request,
        "Si el correo está registrado, enviamos un link para restablecer la contraseña. Revisa también spam.",
        "info",
    )
    return redirect("/forgot-password?sent=1")


@router.get("/reset-password/{token}")
def reset_password_page(request: Request, token: str, db: Session = Depends(get_db)):
    user = user_for_reset_token(db, token)
    if not user:
        return render(
            request,
            "reset_password.html",
            {"token": token, "invalid": True},
            status_code=400,
        )
    return render(request, "reset_password.html", {"token": token, "invalid": False})


@router.post("/reset-password/{token}")
async def reset_password_submit(
    request: Request, token: str, db: Session = Depends(get_db)
):
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))
    password = str(form.get("password") or "")
    confirm = str(form.get("confirm_password") or "")

    if len(password) < 12:
        return render(
            request,
            "reset_password.html",
            {
                "token": token,
                "invalid": False,
                "error": "La contraseña debe tener al menos 12 caracteres.",
            },
            status_code=400,
        )
    if password != confirm:
        return render(
            request,
            "reset_password.html",
            {
                "token": token,
                "invalid": False,
                "error": "Las contraseñas no coinciden.",
            },
            status_code=400,
        )

    try:
        user = reset_password_with_token(db, token, password)
    except UserError as exc:
        return render(
            request,
            "reset_password.html",
            {"token": token, "invalid": False, "error": str(exc)},
            status_code=400,
        )
    if not user:
        return render(
            request,
            "reset_password.html",
            {"token": token, "invalid": True},
            status_code=400,
        )

    request.session.clear()
    flash(request, "Contraseña actualizada. Inicia sesión con tu nueva contraseña.", "success")
    return redirect("/login")
