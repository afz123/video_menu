import os
import json
import secrets
from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_db
from app.models.restaurant import Restaurant
from app.models.admin_user import AdminUser
from app.core.security import (
    create_admin_token,
    decode_admin_token,
    revoke_admin_token,
    is_valid_token,
    get_current_admin,
    hash_password,
    verify_password,
    hash_password_async,
    verify_password_async,
    check_restaurant_access,
    check_permission,
    AdminSession
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


async def find_restaurant_manager(db: AsyncSession, restaurant_id: int) -> Optional[AdminUser]:
    """Управляющий ресторана. Без отбора по роли «первым сотрудником» мог оказаться официант."""
    result = await db.execute(
        select(AdminUser)
        .where(AdminUser.restaurant_id == restaurant_id, AdminUser.role == "manager")
        .order_by(AdminUser.is_active.desc(), AdminUser.id)
    )
    return result.scalars().first()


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


class VerifyTokenRequest(BaseModel):
    token: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str
    restaurant_slug: Optional[str] = None


@router.post("/login", response_model=LoginResponse)
async def admin_login(data: LoginRequest, db: AsyncSession = Depends(get_db)):
    pwd = data.password.strip()
    username = data.username.strip() if data.username else None

    # Если логин указан — проверяем Супер-Админа напрямую из зашитого ядра
    if username == "superadmin":
        from app.core.security import IMMUTABLE_SUPERADMIN_HASH
        if await verify_password_async(pwd, IMMUTABLE_SUPERADMIN_HASH):
            token = create_admin_token(role="superadmin", permissions=["*"], username="superadmin")
            return LoginResponse(
                status="success",
                token=token,
                permissions=decode_admin_token(token)["permissions"],
                role="superadmin",
                message="Авторизация успешна (Владелец сети / SuperAdmin)"
            )
        # Также проверяем супер-админа в базе данных
        u_res = await db.execute(
            select(AdminUser).where(AdminUser.username == username, AdminUser.is_active == True)
        )
        user = u_res.scalars().first()
        if user and user.password_hash and (await verify_password_async(pwd, user.password_hash)):
            token = create_admin_token(role="superadmin", permissions=["*"], username="superadmin")
            return LoginResponse(
                status="success",
                token=token,
                permissions=decode_admin_token(token)["permissions"],
                role="superadmin",
                message="Авторизация успешна (Владелец сети / SuperAdmin)"
            )
        raise HTTPException(status_code=401, detail="Неверный пароль Супер-Админа")

    # Если логин указан — авторизуем строго по логину и паролю
    if username:
        u_res = await db.execute(
            select(AdminUser).where(AdminUser.username == username, AdminUser.is_active == True)
        )
        user = u_res.scalars().first()
        if user and user.password_hash and (await verify_password_async(pwd, user.password_hash)):
            rest = await db.get(Restaurant, user.restaurant_id) if user.restaurant_id else None
            token = create_admin_token(
                role=user.role,
                permissions=user.permissions or (["*"] if user.role == "superadmin" else ["view_menu", "toggle_stop_list", "resolve_requests"]),
                restaurant_id=user.restaurant_id,
                restaurant_slug=rest.slug if rest else None,
                username=user.username
            )
            role_title = "Владелец сети" if user.role == "superadmin" else f"Сотрудник ({user.role})"
            return LoginResponse(
                status="success",
                token=token,
                permissions=decode_admin_token(token)["permissions"],
                role=user.role,
                restaurant_id=user.restaurant_id,
                restaurant_slug=rest.slug if rest else None,
                message=f"Авторизация успешна ({user.username} • {role_title})"
            )

        raise HTTPException(status_code=401, detail="Неверный логин или пароль")

    # Фоллбэк без логина (для обратной совместимости)
    # 1. Проверка мастер-пользователя (SuperAdmin) в PostgreSQL
    superadmin_res = await db.execute(
        select(AdminUser).where(AdminUser.role == "superadmin", AdminUser.is_active == True)
    )
    master_admin = superadmin_res.scalars().first()
    if master_admin and master_admin.password_hash:
        if await verify_password_async(pwd, master_admin.password_hash):
            token = create_admin_token(role="superadmin", permissions=["*"], username="superadmin")
            return LoginResponse(
                status="success",
                token=token,
                permissions=decode_admin_token(token)["permissions"],
                role="superadmin",
                message="Авторизация успешна (Владелец сети / SuperAdmin)"
            )

    # 2. Проверка доступа управляющего (Manager) для конкретного заведения
    if data.slug:
        res = await db.execute(select(Restaurant).where(Restaurant.slug == data.slug.strip()))
        rest = res.scalar_one_or_none()
        if rest:
            mgr = await find_restaurant_manager(db, rest.id)
            if mgr and mgr.is_active and mgr.password_hash and (await verify_password_async(pwd, mgr.password_hash)):
                token = create_admin_token(
                    role="manager",
                    permissions=mgr.permissions or ["*"],
                    restaurant_id=rest.id,
                    restaurant_slug=rest.slug,
                    username=mgr.username
                )
                return LoginResponse(
                    status="success",
                    token=token,
                    permissions=decode_admin_token(token)["permissions"],
                    role="manager",
                    restaurant_id=rest.id,
                    restaurant_slug=rest.slug,
                    message=f"Авторизация успешна (Управляющий филиала: {rest.name})"
                )

            if rest.admin_password_hash and (await verify_password_async(pwd, rest.admin_password_hash)):
                token = create_admin_token(
                    role="manager",
                    permissions=["*"],
                    restaurant_id=rest.id,
                    restaurant_slug=rest.slug
                )
                return LoginResponse(
                    status="success",
                    token=token,
                    permissions=decode_admin_token(token)["permissions"],
                    role="manager",
                    restaurant_id=rest.id,
                    restaurant_slug=rest.slug,
                    message=f"Авторизация успешна (Управляющий филиала: {rest.name})"
                )

    raise HTTPException(status_code=401, detail="Неверный логин или пароль")


@router.post("/verify")
async def verify_token(req: Optional[VerifyTokenRequest] = None):
    token = req.token if req else None
    if token and is_valid_token(token):
        return {"valid": True}
    return {"valid": False}


@router.post("/change-password")
async def change_admin_password(
    data: ChangePasswordRequest,
    current_admin: AdminSession = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    curr = data.current_password.strip()
    new_p = data.new_password.strip()

    if len(new_p) < 4:
        raise HTTPException(status_code=400, detail="Новый пароль должен содержать минимум 4 символа")

    # If manager of a specific branch
    if getattr(current_admin, "role", None) == "manager" and getattr(current_admin, "restaurant_id", None):
        rest = await db.get(Restaurant, current_admin.restaurant_id)
        if not rest:
            raise HTTPException(status_code=404, detail="Заведение не найдено")
        if not rest.admin_password_hash or not (await verify_password_async(curr, rest.admin_password_hash)):
            raise HTTPException(status_code=400, detail="Текущий пароль филиала указан неверно")

        new_hash = await hash_password_async(new_p)
        rest.admin_password_hash = new_hash

        # Синхронизация с таблицей admin_users
        mgr_user = await find_restaurant_manager(db, rest.id)
        if not mgr_user:
            mgr_user = AdminUser(
                username=f"manager_{rest.slug}",
                password_hash=new_hash,
                role="manager",
                restaurant_id=rest.id,
                is_active=True
            )
            db.add(mgr_user)
        else:
            mgr_user.password_hash = new_hash

        await db.commit()
        return {
            "status": "success",
            "message": f"Пароль управляющего для '{rest.name}' успешно обновлен!"
        }

    # Дальше — сброс пароля любого ресторана без старого пароля: только владелец сети
    if current_admin.role != "superadmin":
        raise HTTPException(status_code=403, detail="Пароль управляющего может сменить только сам управляющий или владелец сети")

    # If superadmin changing a specific restaurant's password
    if data.restaurant_slug:
        res = await db.execute(select(Restaurant).where(Restaurant.slug == data.restaurant_slug.strip()))
        target_rest = res.scalar_one_or_none()
        if not target_rest:
            raise HTTPException(status_code=404, detail="Указанное заведение не найдено")
        new_hash = await hash_password_async(new_p)
        target_rest.admin_password_hash = new_hash

        mgr_user = await find_restaurant_manager(db, target_rest.id)
        if not mgr_user:
            mgr_user = AdminUser(
                username=f"manager_{target_rest.slug}",
                password_hash=new_hash,
                role="manager",
                restaurant_id=target_rest.id,
                is_active=True
            )
            db.add(mgr_user)
        else:
            mgr_user.password_hash = new_hash

        await db.commit()
        return {
            "status": "success",
            "message": f"Пароль для '{target_rest.name}' успешно обновлен владельцем сети!"
        }

    # Otherwise superadmin updating network master password in Database
    # Пароль супер-админа зашит в ядре и не подлежит изменению через БД
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Пароль Супер-Админа аппаратно зашит в бинарном ядре платформы и защищён от изменения через БД."
    )


@router.post("/logout")
async def admin_logout(req: Optional[VerifyTokenRequest] = None):
    if req and req.token:
        revoke_admin_token(req.token)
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

    pwd_hash = await hash_password_async(data.password.strip())
    new_user = AdminUser(
        username=data.username.strip(),
        password_hash=pwd_hash,
        role=data.role,
        permissions=data.permissions,
        restaurant_id=rest.id,
        is_active=True
    )
    db.add(new_user)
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

    if data.role is not None:
        user.role = data.role
    if data.permissions is not None:
        user.permissions = data.permissions
    if data.is_active is not None:
        user.is_active = data.is_active
    if data.password and data.password.strip():
        user.password_hash = await hash_password_async(data.password.strip())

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
    await db.delete(user)
    await db.commit()
    return {"status": "deleted", "id": user_id}
