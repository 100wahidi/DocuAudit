from typing import Annotated
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from modules.core.dependencies import get_db
from modules.authentication.service import (
    get_password_hash,
    _create_token
)
from .models import User
from .schema import  Token, UserCreate, UserRead


router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/sign_up", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def sign_up(
    payload: UserCreate,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> UserRead:
    result = await session.execute(select(User).where(User.name == payload.name))
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already exists.",
        )

    user = User(
        id=uuid4(),
        name=payload.name,
        email=payload.email,
        password_hash=get_password_hash(payload.password),
        is_active=True,
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already exists.",
        ) from exc

    await session.refresh(user)
    return UserRead.model_validate(user)








@router.post("/login", response_model=Token)
async def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Token:
    return await _create_token(form_data.username, form_data.password, session)
