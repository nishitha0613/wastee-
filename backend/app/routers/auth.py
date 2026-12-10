import logging
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.user import (
    UserRegister,
    UserLogin,
    UserResponse,
    TokenResponse,
    ChangePasswordRequest,
)
from app.utils.security import (
    get_password_hash,
    verify_password,
    create_access_token,
)
from app.utils.dependencies import get_current_user, get_current_admin
from app.utils.rate_limit import limiter

logger = logging.getLogger("app.routers.auth")

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    description="Registers a regular user with role 'user'. Storing passwords as salted bcrypt hashes.",
)
def register(
    user_in: UserRegister,
    db: Session = Depends(get_db),
):
    existing_user = db.query(User).filter(User.email == user_in.email).first()
    if existing_user:
        logger.warning("Registration failed: email already registered.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists.",
        )

    hashed_password = get_password_hash(user_in.password)
    new_user = User(
        name=user_in.name,
        email=user_in.email,
        password_hash=hashed_password,
        role=UserRole.USER.value,
        is_active=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    logger.info("User registered successfully (id=%s, role=%s)", new_user.id, new_user.role)
    return new_user


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate and receive JWT token",
    description="Authenticates user credentials with rate limiting (5/min) and returns a signed JWT bearer token.",
)
@limiter.limit("5/minute")
def login(
    request: Request,
    credentials: UserLogin,
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.email == credentials.email).first()
    if not user or not verify_password(credentials.password, user.password_hash):
        logger.warning("Failed login attempt from IP=%s", request.client.host if request.client else "unknown")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        logger.warning("Deactivated account login blocked (user_id=%s)", user.id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact an administrator.",
        )

    logger.info("User authenticated successfully (id=%s, role=%s)", user.id, user.role)

    token_payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
    }
    access_token = create_access_token(data=token_payload)

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user,
    }


@router.post(
    "/change-password",
    summary="Change authenticated user's password",
    description="Verifies current password and updates to a new salted bcrypt hash.",
)
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current password.",
        )

    current_user.password_hash = get_password_hash(payload.new_password)
    db.commit()
    logger.info("Password updated for user id=%s", current_user.id)
    return {"message": "Password updated successfully."}


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current authenticated user",
    description="Requires a valid JWT Bearer token and returns authenticated user profile.",
)
def get_me(
    current_user: User = Depends(get_current_user),
):
    return current_user


@router.get(
    "/admin-only",
    summary="Test admin role authorization",
    description="Protected endpoint accessible only by users with the 'admin' role.",
)
def admin_only_check(
    current_admin: User = Depends(get_current_admin),
):
    return {
        "message": "Admin authorization verified successfully.",
        "admin": {
            "id": current_admin.id,
            "name": current_admin.name,
            "email": current_admin.email,
            "role": current_admin.role,
        },
    }
