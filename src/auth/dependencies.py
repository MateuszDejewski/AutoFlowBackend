#Responsible for handling JWT token decoding and authentication dependencies, including retrieving the current authenticated actor and enforcing role-based access control

import uuid
from collections.abc import Callable
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import ActorRole, decode_token
from src.customers.models import Customer
from src.db.session import get_db
from src.users.models import User

bearer_scheme = HTTPBearer(auto_error=True)

@dataclass(frozen=True)
class AuthenticatedActor:
    id: uuid.UUID
    role: ActorRole
    user: User | None = None
    customer: Customer | None = None

async def get_current_actor(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme), db: AsyncSession = Depends(get_db)) -> AuthenticatedActor:
    try:
        payload = decode_token(credentials.credentials)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token.") from exc

    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type.")

    try:
        actor_id = uuid.UUID(payload["sub"])
        token_role = ActorRole(payload["role"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token payload.") from exc

    if token_role == ActorRole.CUSTOMER:
        customer = await db.get(Customer, actor_id)
        
        if customer is None or not customer.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found or inactive.")
        
        return AuthenticatedActor(id=customer.id, role=ActorRole.CUSTOMER, customer=customer)

    user = await db.get(User, actor_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found or inactive.")
        
    return AuthenticatedActor(id=user.id, role=ActorRole(user.role.value), user=user)

def require_roles(*allowed_roles: ActorRole) -> Callable:
    async def role_checker(actor: AuthenticatedActor = Depends(get_current_actor)) -> AuthenticatedActor:
        if actor.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
        
        return actor

    return role_checker