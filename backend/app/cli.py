import argparse
import getpass

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.db import session_factory
from app.models import User
from app.security import password_hasher


def main() -> None:
    parser = argparse.ArgumentParser(description="Fantasy OS operator tools")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--display-name", required=True)
    args = parser.parse_args()
    email = str(TypeAdapter(EmailStr).validate_python(args.email)).casefold()
    if not 1 <= len(args.display_name.strip()) <= 80:
        parser.error("Display name must contain 1–80 characters")
    password = getpass.getpass("Password (12–128 characters): ")
    if not 12 <= len(password) <= 128:
        parser.error("Password must contain 12–128 characters")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match")
    with session_factory() as db:
        if db.scalar(select(User).where(User.email == email)):
            parser.error("User already exists; no change made")
        db.add(
            User(
                email=email,
                display_name=args.display_name.strip(),
                password_hash=password_hasher.hash(password),
            )
        )
        db.commit()
    print("User created.")


if __name__ == "__main__":
    main()
