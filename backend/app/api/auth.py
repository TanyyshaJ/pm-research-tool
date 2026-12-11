from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session
from app.models import Membership, User, Workspace
from app.samples import add_sample_reports
from app.schemas import LoginIn, SignupIn, TokenOut
from app.security import Principal, current_principal, hash_password, issue_token, verify_password
from app.usage import usage_summary

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/signup", response_model=TokenOut)
def signup(body: SignupIn, session: Session = Depends(get_session)) -> TokenOut:
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a valid email")
    if session.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    workspace = Workspace(
        name=body.workspace_name.strip() or f"{body.name.strip() or email.split('@')[0]}'s workspace",
        monthly_budget_usd=settings.default_monthly_budget_usd,
    )
    session.add_all([user, workspace])
    session.flush()
    session.add(Membership(user_id=user.id, workspace_id=workspace.id, role="owner"))
    if settings.sample_reports:
        add_sample_reports(session, workspace.id, user.id)
    session.commit()
    return TokenOut(token=issue_token(user.id, workspace.id), user_id=user.id, workspace_id=workspace.id)


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, session: Session = Depends(get_session)) -> TokenOut:
    user = session.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    membership = session.scalar(select(Membership).where(Membership.user_id == user.id))
    if membership is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No workspace for this account")
    return TokenOut(
        token=issue_token(user.id, membership.workspace_id),
        user_id=user.id,
        workspace_id=membership.workspace_id,
    )


@router.get("/me")
def me(p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> dict:
    workspace = session.get(Workspace, p.workspace_id)
    return {
        "user": {"id": p.user.id, "email": p.user.email, "name": p.user.name},
        "workspace": {"id": workspace.id, "name": workspace.name, "plan": workspace.plan, "role": p.role},
        "usage": usage_summary(session, workspace),
        "live_model": settings.llm_backend == "anthropic",
    }
