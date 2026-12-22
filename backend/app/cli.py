import argparse
import asyncio
from getpass import getpass

from sqlalchemy import select

from backend.app.core.database import SessionFactory
from backend.app.db.models import Role, User, UserRole
from backend.app.security import hash_password


async def create_admin() -> None:
    username = input("Admin username: ").strip()
    display_name = input("Display name: ").strip() or username
    password = getpass("Password (minimum 14 characters): ")
    confirmation = getpass("Repeat password: ")
    if len(password) < 14:
        raise SystemExit("Password must be at least 14 characters.")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    async with SessionFactory() as session:
        if await session.scalar(select(User.id).where(User.username == username)):
            raise SystemExit("That username already exists.")
        role = await session.scalar(select(Role).where(Role.code == "admin"))
        if role is None:
            raise SystemExit("Roles are missing. Apply database migrations first.")
        user = User(username=username, display_name=display_name, password_hash=hash_password(password))
        session.add(user)
        await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))
        await session.commit()
    print(f"Administrator '{username}' created.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sadko Infrastructure administration")
    parser.add_argument("command", choices=["create-admin"])
    args = parser.parse_args()
    if args.command == "create-admin":
        asyncio.run(create_admin())


if __name__ == "__main__":
    main()
