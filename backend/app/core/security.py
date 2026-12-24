import json
import os
import secrets
import hashlib
import hmac
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
import jwt
from fastapi import Depends, HTTPException, Security, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import DEV_ENVIRONMENTS, settings
from app.core.database import get_db
from app.models.admin_user import AdminUser, RevokedToken

logger = logging.getLogger("video_menu.security")

# Зашитый в бинарный код хэш Супер-Админа (не изменяется через БД)
IMMUTABLE_SUPERADMIN_HASH = os.getenv(
    "IMMUTABLE_SUPERADMIN_HASH",
    "ba6fcbe7aa837f0c9843ea90b7e29062$42e8a1e7d56332cb0a35e5f9a1f63cc4dc9e99908c2c4073c41d81eb48d7c080"
)

MIN_PASSWORD_LENGTH = 8

MASTER_DEMO_TOKEN = "demo_master_token"

def _is_dev_environment() -> bool:
    env = getattr(settings, "ENVIRONMENT", "production").lower()
    return env in DEV_ENVIRONMENTS


def needs_own_superadmin_password() -> bool:
    """На боевом сервере владелец должен задать свой пароль: deploy/set_superadmin_password.sh."""
    return not os.getenv("IMMUTABLE_SUPERADMIN_HASH") and not _is_dev_environment()


def check_new_password(password: str) -> str:
    password = (password or "").strip()
    if len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"Пароль должен быть не короче {MIN_PASSWORD_LENGTH} символов")
    return password


ALLOW_MASTER_DEMO_TOKEN: bool = _is_dev_environment()

security_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Cryptographically secure PBKDF2-HMAC-SHA256 password hashing (synchronous)."""
    if not salt:
        salt = secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000
    ).hex()
    return f"{salt}${hashed}"


async def hash_password_async(password: str, salt: Optional[str] = None) -> str:
    """Async PBKDF2-HMAC-SHA256 password hashing via thread pool to prevent Event Loop stalls."""
    def _compute():
        nonlocal salt
        if not salt:
            salt = secrets.token_hex(16)
        hashed = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000
        ).hex()
        return f"{salt}${hashed}"
    return await asyncio.to_thread(_compute)


# Хэши демо-паролей, которые открыто лежат в репозитории: вход по ним возможен только в разработке
PUBLISHED_PASSWORD_HASHES = frozenset({
    "0123456789abcdef0123456789abcdef$81099d818b89c8bd6eb98a94698e053edfb59a092363020a6e25e790a33710d7",
})


def verify_password(password: str, password_hash: Optional[str]) -> bool:
    """Verifies a plain password against a stored PBKDF2 hash (synchronous)."""
    if not password_hash or "$" not in password_hash:
        return False
    if password_hash in PUBLISHED_PASSWORD_HASHES and not _is_dev_environment():
        logger.warning("Вход по демо-паролю из репозитория отклонён: в production он отключён")
        return False
    try:
        salt, hashed = password_hash.split("$", 1)
        test_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000
        ).hex()
        if secrets.compare_digest(hashed, test_hash):
            return True
        return secrets.compare_digest(hashed, hashlib.sha256(password.encode("utf-8")).hexdigest())
    except Exception:
        return False


async def verify_password_async(password: str, password_hash: Optional[str]) -> bool:
    """Async PBKDF2 password verification via thread pool to prevent Event Loop freezing."""
    return await asyncio.to_thread(verify_password, password, password_hash)


def generate_table_signature(restaurant_id: int, table: str, key: Optional[str] = None) -> str:
    """Generates an HMAC-SHA256 16-char hex signature for QR table verification."""
    secret = key or settings.QR_SECRET_KEY
    normalized_table = str(table).strip()
    return hmac.new(
        secret.encode("utf-8"),
        f"{restaurant_id}:{normalized_table}".encode("utf-8"),
        hashlib.sha256
    ).hexdigest()[:16]


def verify_table_signature(restaurant_id: int, table: str, token: Optional[str]) -> bool:
    """Verifies HMAC digital signature of table number to prevent tampering/spoofing."""
    if not token or not str(token).strip():
        return False
    provided = str(token).strip().encode("utf-8")
    keys = [settings.QR_SECRET_KEY, settings.QR_SECRET_KEY_PREVIOUS]
    return any(
        hmac.compare_digest(generate_table_signature(restaurant_id, table, key).encode("utf-8"), provided)
        for key in keys if key
    )


class AdminSession(str):
    """
    Subclasses str so that any code expecting a string token continues
    to work seamlessly, while exposing multi-tenant context attributes and permissions.
    """
    role: str = "superadmin"
    permissions: list = []
    restaurant_id: Optional[int] = None
    restaurant_slug: Optional[str] = None
    username: Optional[str] = None

    def __new__(
        cls,
        token: str,
        role: str = "superadmin",
        permissions: Optional[list] = None,
        restaurant_id: Optional[int] = None,
        restaurant_slug: Optional[str] = None,
        username: Optional[str] = None
    ):
        instance = super().__new__(cls, token)
        instance.role = role
        instance.permissions = permissions or []
        instance.restaurant_id = restaurant_id
        instance.restaurant_slug = restaurant_slug
        instance.username = username
        return instance

def check_permission(admin: Any, required_perm: str):
    role = getattr(admin, "role", "superadmin")
    if role in ("superadmin", "manager"):
        return
    perms = getattr(admin, "permissions", [])
    if "*" in perms or required_perm in perms:
        return
    if required_perm in ("edit_dish", "edit_dishes") and any(p in perms for p in ("edit_dish", "edit_dishes")):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Недостаточно прав: требуется разрешение '{required_perm}'"
    )


def create_admin_token(
    role: str = "superadmin",
    permissions: Optional[list] = None,
    restaurant_id: Optional[int] = None,
    restaurant_slug: Optional[str] = None,
    username: Optional[str] = None
) -> str:
    """
    Creates a stateless cryptographically signed JWT token with standard claims.
    No filesystem writes or locks required.
    """
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=getattr(settings, "JWT_EXPIRE_DAYS", 30))
    payload = {
        "sub": f"admin_{role}",
        "jti": secrets.token_hex(16),
        "role": role,
        "permissions": permissions or (["*"] if role == "superadmin" else ["view_menu", "toggle_stop_list", "resolve_requests"]),
        "restaurant_id": restaurant_id,
        "restaurant_slug": restaurant_slug,
        "username": username,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp())
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_admin_token(token: str) -> Optional[Dict[str, Any]]:
    """Decodes and validates a signed JWT admin token."""
    if not token:
        return None
    if _is_dev_environment() and token == MASTER_DEMO_TOKEN:
        return {
            "role": "superadmin",
            "permissions": ["*"],
            "restaurant_id": None,
            "restaurant_slug": None
        }
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM]
        )
        return payload
    except Exception:
        return None


async def is_revoked(db: AsyncSession, token: str) -> bool:
    """Вышел ли сотрудник из этого входа. Список в базе, поэтому выход переживает перезапуск сервера."""
    jti = (decode_admin_token(token) or {}).get("jti")
    return bool(jti) and await db.get(RevokedToken, jti) is not None


async def revoke_admin_token(db: AsyncSession, token: str) -> None:
    payload = decode_admin_token(token) or {}
    if not payload.get("jti") or await is_revoked(db, token):
        return
    await db.execute(delete(RevokedToken).where(RevokedToken.expires_at < datetime.utcnow()))
    db.add(RevokedToken(jti=payload["jti"], expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc).replace(tzinfo=None)))
    try:
        await db.commit()
    except IntegrityError:      # кнопку «Выйти» нажали дважды
        await db.rollback()


def is_valid_token(token: str) -> bool:
    """Validates if token signature and expiration are correct."""
    return decode_admin_token(token) is not None


def get_admin_session(token: str) -> Optional[AdminSession]:
    """Builds AdminSession from verified JWT payload."""
    payload = decode_admin_token(token)
    if not payload:
        return None
    return AdminSession(
        token=token,
        role=payload.get("role", "superadmin"),
        permissions=payload.get("permissions", []),
        restaurant_id=payload.get("restaurant_id"),
        restaurant_slug=payload.get("restaurant_slug"),
        username=payload.get("username")
    )


def check_restaurant_access(admin: Any, restaurant_id: int):
    """
    Prevents cross-tenant IDOR attacks.
    Superadmins can access any restaurant.
    Managers are strictly scoped to their assigned restaurant_id.
    """
    role = getattr(admin, "role", "superadmin")
    if role == "superadmin":
        return
    admin_rest_id = getattr(admin, "restaurant_id", None)
    if admin_rest_id is not None and admin_rest_id != restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ запрещён: вы можете управлять только своим заведением"
        )


async def get_current_admin(
    request: Request,
    auth_creds: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
    db: AsyncSession = Depends(get_db)
) -> AdminSession:
    # Tokens accepted strictly via Authorization: Bearer or X-Admin-Token header
    token = None
    if auth_creds:
        token = auth_creds.credentials
    elif request.headers.get("x-admin-token"):
        token = request.headers.get("x-admin-token")
    
    if not token or not is_valid_token(token) or await is_revoked(db, token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется авторизация администратора (Bearer Token отсутствует или недействителен)",
            headers={"WWW-Authenticate": "Bearer"}
        )

    session = get_admin_session(token)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Сессия администратора не найдена или истекла"
        )
    if session.role != "superadmin" and not session.username and not _is_dev_environment():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Войдите под своим логином")
    if session.role != "superadmin" and session.username:
        # Токен живёт 30 дней, поэтому увольнение и смена прав должны действовать сразу
        user = (await db.execute(select(
            AdminUser.is_active, AdminUser.role, AdminUser.permissions, AdminUser.sessions_from).where(
            AdminUser.username == session.username))).first()
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Учётная запись отключена")
        issued = (decode_admin_token(token) or {}).get("iat") or 0
        if user.sessions_from and issued < int(user.sessions_from.replace(tzinfo=timezone.utc).timestamp()):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Пароль изменён. Войдите ещё раз")
        session.role = user.role
        session.permissions = user.permissions or session.permissions
    return session
