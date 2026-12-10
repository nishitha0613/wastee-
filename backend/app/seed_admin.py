"""Dedicated script to safely initialize or seed an administrator account.

Usage:
    python -m app.seed_admin

Environment Variables Required (from .env or process environment):
    ADMIN_NAME (default: "System Administrator")
    ADMIN_EMAIL (required, valid email address)
    ADMIN_PASSWORD (required, >= 10 chars with uppercase, lowercase, digit, and special symbol)
"""
import os
import re
import sys
from typing import Optional, Tuple

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.models.user import User, UserRole
from app.utils.security import get_password_hash

EMAIL_REGEX = re.compile(r"^[\w\.-]+@[\w\.-]+\.\w+$")


def validate_admin_credentials(
    email: Optional[str],
    password: Optional[str],
) -> Tuple[str, str]:
    """Validate required admin seed email and strong password requirements."""
    clean_email = (email or "").strip().lower()
    if not clean_email or not EMAIL_REGEX.match(clean_email):
        raise ValueError(
            "ADMIN_EMAIL must be set to a valid email address in the environment or .env file."
        )

    if not password:
        raise ValueError(
            "ADMIN_PASSWORD must be set in the environment or .env file."
        )

    errors = []
    if len(password) < 10:
        errors.append("at least 10 characters")
    if not any(c.isupper() for c in password):
        errors.append("at least one uppercase letter")
    if not any(c.islower() for c in password):
        errors.append("at least one lowercase letter")
    if not any(c.isdigit() for c in password):
        errors.append("at least one digit")
    if not any(not c.isalnum() and not c.isspace() for c in password):
        errors.append("at least one special symbol")

    if errors:
        raise ValueError(
            "ADMIN_PASSWORD is too weak; it must contain " + ", ".join(errors) + "."
        )

    return clean_email, password


def seed_admin() -> None:
    get_settings.cache_clear()
    settings = get_settings()

    admin_name = (os.getenv("ADMIN_NAME") or settings.ADMIN_NAME or "System Administrator").strip()
    raw_email = os.getenv("ADMIN_EMAIL") or settings.ADMIN_EMAIL
    raw_password = os.getenv("ADMIN_PASSWORD") or settings.ADMIN_PASSWORD

    try:
        admin_email, admin_password = validate_admin_credentials(raw_email, raw_password)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)

    # Ensure tables exist
    init_db()

    db = SessionLocal()
    try:
        existing_user = db.query(User).filter(User.email == admin_email).first()
        if existing_user:
            changed = False
            if existing_user.role != UserRole.ADMIN.value:
                print(
                    f"[WARNING] User '{admin_email}' exists with role '{existing_user.role}'. "
                    "Promoting to admin..."
                )
                existing_user.role = UserRole.ADMIN.value
                changed = True
            if not existing_user.is_active:
                existing_user.is_active = True
                changed = True
            if changed:
                db.commit()
                print(f"[SUCCESS] User '{admin_email}' updated to active admin.")
            else:
                print(f"[INFO] Admin account '{admin_email}' already exists. No changes made.")
            return

        password_hash = get_password_hash(admin_password)

        admin = User(
            name=admin_name,
            email=admin_email,
            password_hash=password_hash,
            role=UserRole.ADMIN.value,
            is_active=True,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

        print("[SUCCESS] Administrator account created successfully:")
        print(f"  ID:    {admin.id}")
        print(f"  Name:  {admin.name}")
        print(f"  Email: {admin.email}")
        print(f"  Role:  {admin.role}")
        print("  (Password hash stored securely via bcrypt)")

    finally:
        db.close()


if __name__ == "__main__":
    seed_admin()
