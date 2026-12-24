import os
import json
import secrets
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, Request, status
from pydantic import BaseModel
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings
from app.core import rate_limit, security
from app.core.database import get_db
from app.models.restaurant import Restaurant
from app.models.admin_user import AdminUser
from app.core.security import (
    create_admin_token,
    decode_admin_token,
    revoke_admin_token,
    is_revoked,
    is_valid_token,
    get_current_admin,
    hash_password,
    verify_password,
    hash_password_async,
    verify_password_async,
    check_restaurant_access,
    check_permission,
    AdminSession,
    check_new_password
)
from app.services.operations import audit

router = APIRouter(prefix="/auth", tags=["Authentication"])


async def find_restaurant_manager(db: AsyncSession, restaurant_id: int) -> Optional[AdminUser]:
    """Управляющий ресторана. Без отбора по роли «первым сотрудником» мог оказаться официант."""
    result = await db.execute(
        select(AdminUser)
        .where(AdminUser.restaurant_id == restaurant_id, AdminUser.role == "manager")
        .order_by(AdminUser.is_active.desc(), AdminUser.id)
    )
    return result.scalars().first()


async def set_password(user: AdminUser, password: str) -> None:
    user.password_hash = await hash_password_async(password)
    user.sessions_from = datetime.utcnow()


async def set_manager_password(db: AsyncSession, rest: Restaurant, password: str) -> AdminUser:
    """Пароль первого управляющего. Нет управляющего — заводим. Логин не меняем: человек его уже знает."""
    user = await find_restaurant_manager(db, rest.id)
    if user is None:
        login = f"manager_{rest.slug}"[:64]
        if (await db.execute(select(AdminUser.id).where(AdminUser.username == login))).scalar_one_or_none():
            login = f"{login[:52]}_{rest.id}"
        user = AdminUser(username=login, password_hash="", role="manager", restaurant_id=rest.id, is_active=True)
        db.add(user)
    await set_password(user, password)
    return user


def check_staff_change(
    admin: AdminSession,
    current_role: Optional[str] = None,
    new_role: Optional[str] = None,
    new_permissions: Optional[List[str]] = None
):
    """
    Право manage_staff не поднимает выше собственного уровня: владельца сети назначает только владелец,
    управляющих — управляющий, а выдать можно лишь те права, которые есть у самого сотрудника.
    """
    if admin.role == "superadmin":
        return
    roles = {current_role, new_role}
    if "superadmin" in roles:
        raise HTTPException(status_code=403, detail="Роль владельца сети может назначить только владелец сети")
    if admin.role == "manager":
        return
    if "manager" in roles:
        raise HTTPException(status_code=403, detail="Учётную запись управляющего может менять только управляющий")
    if "*" not in admin.permissions and set(new_permissions or []) - set(admin.permissions):
        raise HTTPException(status_code=403, detail="Нельзя выдать права, которых нет у вас")


class LoginRequest(BaseModel):
    password: str
    username: Optional[str] = None
    slug: Optional[str] = None


class LoginResponse(BaseModel):
    status: str
    token: str
    role: str = "superadmin"
    restaurant_id: Optional[int] = None
    restaurant_slug: Optional[str] = None
    permissions: List[str] = []
    message: str
    notice: Optional[str] = None


class VerifyTokenRequest(BaseModel):
    token: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str
    restaurant_slug: Optional[str] = None


def login_response(message: str, role: str, permissions: List[str], username: str, rest: Optional[Restaurant] = None,
                   notice: Optional[str] = None) -> LoginResponse:
    token = create_admin_token(role=role, permissions=permissions, username=username,
                               restaurant_id=rest.id if rest else None, restaurant_slug=rest.slug if rest else None)
    return LoginResponse(
        status="success", token=token, permissions=decode_admin_token(token)["permissions"], role=role,
        restaurant_id=rest.id if rest else None, restaurant_slug=rest.slug if rest else None, message=message, notice=notice)


@router.post("/login", response_model=LoginResponse)
async def admin_login(data: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    pwd = data.password.strip()
    username = (data.username or "").strip()
    if not username:
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")

    # Перебор пароля: считаем только неудачи, обычный вход не ограничен
    by_address = f"login:{username.lower()}:{rate_limit.client_address(request)}"
    by_name = f"login:{username.lower()}"
    if rate_limit.count(by_address, rate_limit.LOGIN_WINDOW) >= rate_limit.LOGIN_FAILS_FROM_ADDRESS \
            or rate_limit.count(by_name, rate_limit.LOGIN_WINDOW) >= rate_limit.LOGIN_FAILS_TOTAL:
        raise HTTPException(status_code=429, detail="Слишком много неверных попыток. Подождите 15 минут")

    user = (await db.execute(select(AdminUser).where(
        AdminUser.username == username, AdminUser.is_active.is_(True)))).scalars().first()
    is_owner = username == "superadmin"
    if (is_owner and await verify_password_async(pwd, security.IMMUTABLE_SUPERADMIN_HASH)) \
            or (user and await verify_password_async(pwd, user.password_hash)):
        if is_owner:
            notice = ("Задайте свой пароль владельца: на сервере выполните bash set_superadmin_password.sh"
                      if security.needs_own_superadmin_password() else None)
            return login_response("Вход выполнен", "superadmin", ["*"], "superadmin", notice=notice)
        rest = await db.get(Restaurant, user.restaurant_id) if user.restaurant_id else None
        permissions = user.permissions or (["*"] if user.role == "superadmin" else ["view_menu", "toggle_stop_list", "resolve_requests"])
        return login_response("Вход выполнен", user.role, permissions, user.username, rest)

    rate_limit.hit(by_address, rate_limit.LOGIN_WINDOW)
    rate_limit.hit(by_name, rate_limit.LOGIN_WINDOW)
    raise HTTPException(status_code=401, detail="Неверный логин или пароль")


@router.post("/verify")
async def verify_token(req: Optional[VerifyTokenRequest] = None, db: AsyncSession = Depends(get_db)):
    token = req.token if req else None
    if token and is_valid_token(token) and not await is_revoked(db, token):
        return {"valid": True}
    return {"valid": False}


@router.post("/change-password")
async def change_admin_password(
    data: ChangePasswordRequest,
    current_admin: AdminSession = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    new_p = check_new_password(data.new_password)
    if current_admin.role == "superadmin":
        # Пароль управляющего владелец сети меняет без старого, свой — только скриптом на сервере
        if not data.restaurant_slug:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail="Пароль владельца меняют на сервере: bash set_superadmin_password.sh")
        rest = (await db.execute(select(Restaurant).where(Restaurant.slug == data.restaurant_slug.strip()))).scalar_one_or_none()
        if not rest:
            raise HTTPException(status_code=404, detail="Указанное заведение не найдено")
        await set_manager_password(db, rest, new_p)
        audit.record(db, rest.id, audit.user_name(current_admin), "staff", "Сменил пароль управляющего")
        await db.commit()
        return {"status": "success", "message": f"Пароль управляющего «{rest.name}» изменён"}

    if data.restaurant_slug and current_admin.role != "manager":
        raise HTTPException(status_code=403, detail="Чужой пароль меняет только управляющий")
    if current_admin.username:
        user = (await db.execute(select(AdminUser).where(AdminUser.username == current_admin.username))).scalar_one_or_none()
    else:
        user = await find_restaurant_manager(db, current_admin.restaurant_id) if current_admin.role == "manager" else None
    if user is None:
        raise HTTPException(status_code=403, detail="Войдите под своим логином")
    if not await verify_password_async(data.current_password.strip(), user.password_hash):
        raise HTTPException(status_code=400, detail="Текущий пароль указан неверно")
    await set_password(user, new_p)
    audit.record(db, user.restaurant_id, user.username, "staff", "Сменил свой пароль")
    await db.commit()
    # Прежние входы закрыты, поэтому выдаём новый: на этом устройстве человек остаётся в системе
    token = create_admin_token(role=user.role, permissions=user.permissions, restaurant_id=user.restaurant_id,
                               restaurant_slug=current_admin.restaurant_slug, username=user.username)
    return {"status": "success", "message": "Пароль изменён. На других устройствах нужно войти заново", "token": token}


@router.post("/logout")
async def admin_logout(req: Optional[VerifyTokenRequest] = None, db: AsyncSession = Depends(get_db)):
    if req and req.token:
        await revoke_admin_token(db, req.token)
    return {"status": "logged_out"}


# -------------------------------------------------------------
# Staff & RBAC Management Endpoints
# -------------------------------------------------------------

class CreateStaffRequest(BaseModel):
    username: str
    password: str
    role: str = "waiter"  # manager, hostess, waiter, chef
    permissions: List[str] = ["view_menu", "toggle_stop_list", "resolve_requests"]
    restaurant_slug: str


class UpdateStaffRequest(BaseModel):
    role: Optional[str] = None
    permissions: Optional[List[str]] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None


@router.get("/staff")
@router.get("/users")
async def list_staff_members(
    restaurant_slug: str,
    current_admin: AdminSession = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    rest = (await db.execute(select(Restaurant).where(Restaurant.slug == restaurant_slug))).scalar_one_or_none()
    if not rest:
        raise HTTPException(status_code=404, detail="Заведение не найдено")
    check_restaurant_access(current_admin, rest.id)
    check_permission(current_admin, "manage_staff")

    res = await db.execute(select(AdminUser).where(AdminUser.restaurant_id == rest.id))
    users = res.scalars().all()
    return [{
        "id": u.id,
        "username": u.username,
        "role": u.role,
        "permissions": u.permissions or [],
        "is_active": u.is_active,
        "created_at": u.created_at.isoformat() if u.created_at else None
    } for u in users]


@router.post("/staff")
@router.post("/users")
async def create_staff_member(
    data: CreateStaffRequest,
    current_admin: AdminSession = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    check_permission(current_admin, "manage_staff")
    rest = (await db.execute(select(Restaurant).where(Restaurant.slug == data.restaurant_slug))).scalar_one_or_none()
    if not rest:
        raise HTTPException(status_code=404, detail="Заведение не найдено")
    check_restaurant_access(current_admin, rest.id)
    check_staff_change(current_admin, new_role=data.role, new_permissions=data.permissions)

    # Проверка уникальности логина
    exists = (await db.execute(select(AdminUser).where(AdminUser.username == data.username.strip()))).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=400, detail="Сотрудник с таким логином уже зарегистрирован")

    pwd_hash = await hash_password_async(check_new_password(data.password))
    new_user = AdminUser(
        username=data.username.strip(),
        password_hash=pwd_hash,
        role=data.role,
        permissions=data.permissions,
        restaurant_id=rest.id,
        is_active=True
    )
    db.add(new_user)
    audit.record(db, rest.id, audit.user_name(current_admin), "staff", f"Добавил {new_user.username}, роль {new_user.role}")
    await db.commit()
    await db.refresh(new_user)
    return {
        "status": "created",
        "id": new_user.id,
        "username": new_user.username,
        "role": new_user.role,
        "permissions": new_user.permissions
    }


@router.put("/staff/{user_id}")
@router.put("/users/{user_id}")
async def update_staff_member(
    user_id: int,
    data: UpdateStaffRequest,
    current_admin: AdminSession = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    check_permission(current_admin, "manage_staff")
    user = await db.get(AdminUser, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    check_restaurant_access(current_admin, user.restaurant_id)
    check_staff_change(current_admin, user.role, data.role, data.permissions)

    changes = []
    if data.role is not None and data.role != user.role:
        changes.append(f"роль {user.role} → {data.role}")
    if data.permissions is not None and set(data.permissions) != set(user.permissions or []):
        given, taken = sorted(set(data.permissions) - set(user.permissions or [])), sorted(set(user.permissions or []) - set(data.permissions))
        changes += [f"выданы права: {', '.join(given)}"] * bool(given) + [f"сняты права: {', '.join(taken)}"] * bool(taken)
    if data.is_active is not None and data.is_active != user.is_active:
        changes.append("вход включён" if data.is_active else "вход отключён")
    if data.role is not None:
        user.role = data.role
    if data.permissions is not None:
        user.permissions = data.permissions
    if data.is_active is not None:
        user.is_active = data.is_active
    if data.password and data.password.strip():
        await set_password(user, check_new_password(data.password))
        changes.append("новый пароль")
    if changes:
        audit.record(db, user.restaurant_id, audit.user_name(current_admin), "staff", f"{user.username}: {'; '.join(changes)}")

    await db.commit()
    await db.refresh(user)
    return {
        "status": "updated",
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "permissions": user.permissions,
        "is_active": user.is_active
    }


@router.delete("/staff/{user_id}")
@router.delete("/users/{user_id}")
async def delete_staff_member(
    user_id: int,
    current_admin: AdminSession = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    check_permission(current_admin, "manage_staff")
    user = await db.get(AdminUser, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    check_restaurant_access(current_admin, user.restaurant_id)
    check_staff_change(current_admin, user.role)
    audit.record(db, user.restaurant_id, audit.user_name(current_admin), "staff", f"Удалил {user.username}")
    await db.delete(user)
    await db.commit()
    return {"status": "deleted", "id": user_id}
