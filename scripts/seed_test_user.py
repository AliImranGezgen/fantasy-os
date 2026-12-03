"""Synthetic account for disposable development/CI browser tests only.
Run with the backend interpreter; never use on a production database.
"""
from app.config import get_settings
from app.db import session_factory
from app.models import User
from app.security import password_hasher
from sqlalchemy import select

if get_settings().environment not in {"development", "test"}:
    raise SystemExit("Refusing to seed production")
with session_factory() as db:
    if db.scalar(select(User).where(User.email == "author@example.com")):
        raise SystemExit("Test account already exists; no change made")
    db.add(User(email="author@example.com", display_name="Deneme Yazarı",
                password_hash=password_hasher.hash("synthetic-browser-password")))
    db.commit()
print("Synthetic test account created; remove the disposable database after testing.")
