"""Gestión de cuentas, exclusiva del rol superadministrador."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.app_settings import ensure_user_payment_key
from app.db import get_db
from app.openramp import OpenRampKitError
from app.models import User
from app.security import verify_csrf
from app.users import (
    ROLE_SUPERADMIN,
    ROLE_USER,
    ROLES,
    UserError,
    count_active_superadmins,
    create_user,
    issue_password_reset,
    update_user,
    user_invoice_count,
    webhook_url,
)
from app.web import (
    flash,
    get_current_user,
    redirect,
    render,
    require_superadmin,
)

logger = logging.getLogger(__name__)

router = APIRouter()

ROLE_LABELS = {
    ROLE_SUPERADMIN: "Superadministrador",
    ROLE_USER: "Usuario",
}


def _user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    return user


def _form_context(user: User | None = None, error: str | None = None) -> dict:
    return {
        "user": user,
        "error": error,
        "roles": [(role, ROLE_LABELS[role]) for role in ROLES],
    }


@router.get("/admin/users")
def users_list(request: Request, db: Session = Depends(get_db)):
    require_superadmin(request)
    users = list(db.scalars(select(User).order_by(User.id)))
    return render(
        request,
        "users.html",
        {
            "users": users,
            "role_labels": ROLE_LABELS,
            "invoice_counts": {u.id: user_invoice_count(db, u.id) for u in users},
        },
    )


@router.get("/admin/users/new")
def user_new_page(request: Request):
    require_superadmin(request)
    return render(request, "user_form.html", _form_context())


@router.post("/admin/users")
async def user_create(request: Request, db: Session = Depends(get_db)):
    require_superadmin(request)
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))

    username = str(form.get("username") or "").strip()
    email = str(form.get("email") or "").strip()
    role = str(form.get("role") or ROLE_USER).strip()
    password = str(form.get("password") or "")
    confirm = str(form.get("confirm_password") or "")
    is_active = form.get("is_active") is not None

    if password != confirm:
        return render(
            request,
            "user_form.html",
            _form_context(error="Las contraseñas no coinciden."),
            status_code=400,
        )
    try:
        user, raw_api_key = create_user(
            db,
            request.app.state.settings,
            username=username,
            email=email or None,
            password=password,
            role=role,
        )
        if not is_active:
            user.is_active = False
            db.commit()
            db.refresh(user)
        try:
            ensure_user_payment_key(db, request.app.state.settings, user.id, actor="system")
        except OpenRampKitError:
            logger.warning("No se pudo provisionar la clave de Payment para el usuario %s", user.id)
    except UserError as exc:
        return render(
            request,
            "user_form.html",
            _form_context(error=str(exc)),
            status_code=400,
        )

    return render(
        request,
        "user_created.html",
        {
            "user": user,
            "api_key": raw_api_key,
            "webhook_url": webhook_url(request.app.state.settings, user),
            "role_labels": ROLE_LABELS,
        },
    )


@router.get("/admin/users/{user_id}")
def user_edit_page(request: Request, user_id: int, db: Session = Depends(get_db)):
    require_superadmin(request)
    user = _user_or_404(db, user_id)
    return render(request, "user_form.html", _form_context(user=user))


@router.post("/admin/users/{user_id}")
async def user_edit(
    request: Request, user_id: int, db: Session = Depends(get_db)
):
    require_superadmin(request)
    current = get_current_user(request, db)
    user = _user_or_404(db, user_id)
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))

    username = str(form.get("username") or "").strip()
    email = str(form.get("email") or "").strip()
    role = str(form.get("role") or ROLE_USER).strip()
    password = str(form.get("password") or "")
    confirm = str(form.get("confirm_password") or "")
    is_active = form.get("is_active") is not None

    if password != confirm:
        return render(
            request,
            "user_form.html",
            _form_context(user=user, error="Las contraseñas no coinciden."),
            status_code=400,
        )

    is_self = user.id == current.id
    if is_self and role != ROLE_SUPERADMIN:
        return render(
            request,
            "user_form.html",
            _form_context(
                user=user,
                error="No puedes quitarte a ti mismo el rol de superadministrador.",
            ),
            status_code=400,
        )
    if is_self and not is_active:
        return render(
            request,
            "user_form.html",
            _form_context(user=user, error="No puedes desactivar tu propia cuenta."),
            status_code=400,
        )
    if (
        user.role == ROLE_SUPERADMIN
        and (role != ROLE_SUPERADMIN or not is_active)
        and count_active_superadmins(db) <= 1
    ):
        return render(
            request,
            "user_form.html",
            _form_context(
                user=user,
                error="Debe quedar al menos un superadministrador activo.",
            ),
            status_code=400,
        )

    try:
        update_user(
            db,
            user,
            username=username,
            email=email or None,
            role=role,
            is_active=is_active,
            password=password or None,
        )
    except UserError as exc:
        return render(
            request,
            "user_form.html",
            _form_context(user=user, error=str(exc)),
            status_code=400,
        )

    if is_self and password:
        request.session.clear()
        flash(request, "Contraseña actualizada. Inicia sesión de nuevo.", "success")
        return redirect("/login")

    flash(request, "Cuenta actualizada.", "success")
    return redirect("/admin/users")


@router.post("/admin/users/{user_id}/reset-link")
async def user_send_reset_link(
    request: Request, user_id: int, db: Session = Depends(get_db)
):
    require_superadmin(request)
    user = _user_or_404(db, user_id)
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))
    if not user.email:
        flash(request, "La cuenta no tiene correo configurado.", "error")
        return redirect("/admin/users")
    try:
        issue_password_reset(db, user, request.app.state.settings)
    except UserError as exc:
        flash(request, str(exc), "error")
        return redirect("/admin/users")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Reset link falló para user=%s: %s", user.id, exc)
        flash(request, "No se pudo enviar el correo. Revisa el SMTP.", "error")
        return redirect("/admin/users")

    flash(request, f"Link de recuperación enviado a {user.email}.", "success")
    return redirect("/admin/users")
