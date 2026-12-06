from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import limits
from app.config import settings
from app.db import get_db
from app.models import User
from app.schemas import AuthResponse, Credentials, ErrorOut, UserOut
from app.security import COOKIE_NAME, create_token, current_user, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])

# Hashing a dummy keeps "unknown email" as slow as "wrong password", so timing
# does not reveal which emails are registered.
_DUMMY_HASH = hash_password("timing-equaliser")


def _logged_in(response: Response, user: User) -> AuthResponse:
    token = create_token(user.id)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.token_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    return AuthResponse(user=UserOut.model_validate(user), access_token=token)


@router.post(
    "/signup",
    status_code=status.HTTP_201_CREATED,
    response_model=AuthResponse,
    responses={
        409: {"model": ErrorOut, "description": "Email already registered"},
        429: {"model": ErrorOut, "description": "Too many signups from this IP"},
    },
)
def signup(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    """Create an account and log in (sets the session cookie). Limited to 5 signups per IP per hour."""
    ip = limits.client_ip(request)
    limits.check_signup(db, ip)
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        limits.record(db, "signup", ip)  # flushes the user too, so a duplicate email fails here
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    return _logged_in(response, user)


@router.post(
    "/login",
    response_model=AuthResponse,
    responses={
        401: {"model": ErrorOut, "description": "Wrong email or password"},
        429: {"model": ErrorOut, "description": "Too many failed logins for this IP or email"},
    },
)
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    """Log in with email and password (sets the session cookie).

    After 10 failed attempts in 15 minutes, from one IP or for one email, further attempts get 429.
    """
    ip = limits.client_ip(request)
    limits.check_login(db, ip, body.email)
    user = db.scalar(select(User).where(User.email == body.email))
    # Hashing a dummy for unknown emails keeps both failure paths equally slow.
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH) and user is not None
    if not ok:
        limits.record_login_failure(db, ip, body.email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    return _logged_in(response, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response):
    """Clear the session cookie."""
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=settings.cookie_secure, samesite="lax")


@router.get("/me", response_model=UserOut, responses={401: {"model": ErrorOut}})
def me(user: User = Depends(current_user)):
    """The logged-in user."""
    return user
