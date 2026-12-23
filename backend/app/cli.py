"""Commands: migrate, create-user, demo, openapi."""

import argparse
import getpass
import json
import os
import secrets
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from .config import ROOT
from .db import SessionLocal
from .importer.files import read_file
from .importer.service import import_files
from .models import User
from .security import audit, passwords


def migrate() -> None:
    config = Config()
    config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    command.upgrade(config, "head")


def save_user(db, username: str, full_name: str, password: str) -> User:
    if len(password) < 10:
        sys.exit("Use a password of at least 10 characters.")
    username = username.strip().lower()
    user = db.scalar(select(User).where(User.username == username))
    if not user:
        user = User(username=username)
        db.add(user)
    user.full_name, user.password_hash, user.is_active = full_name, passwords.hash(password), True
    db.flush()
    return user


def create_user(username: str, full_name: str) -> None:
    password = os.environ.get("NEW_USER_PASSWORD") or getpass.getpass("Password: ")
    with SessionLocal() as db:
        save_user(db, username, full_name, password)
        db.commit()
    print(f"{username} can sign in.")


def demo() -> None:
    """First run only: make two users with random passwords and import the sample files."""
    migrate()
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            return
        password = secrets.token_urlsafe(9)
        user = save_user(db, "analyst", "Alex Analyst", password)
        save_user(db, "analyst2", "Sam Second", password)
        files = [read_file(p.name, p.read_bytes()) for p in sorted((ROOT / "data").glob("*.csv"))]
        batch = import_files(db, files, user)
        audit(db, user, "files_imported", batch.id, files=[f.name for f in files])
        db.commit()
    print("\n  Sample data loaded.")
    print("  Sign in as:  analyst  (or analyst2, to see two people at work)")
    print(f"  Password:    {password}")
    print("  Shown only once. Delete claims.db to start over.\n")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the database")
    commands.add_parser("demo", help="set up an empty database with the sample data")
    commands.add_parser("openapi", help="print the API description")
    new_user = commands.add_parser("create-user", help="add a user, or reset their password")
    new_user.add_argument("username")
    new_user.add_argument("full_name")
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
    elif args.command == "demo":
        demo()
    elif args.command == "create-user":
        create_user(args.username, args.full_name)
    elif args.command == "openapi":
        from .main import app

        print(json.dumps(app.openapi()))


if __name__ == "__main__":
    main()
