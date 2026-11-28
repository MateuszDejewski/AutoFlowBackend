#Responsible for seeding the database with an initial admin user if it doesn't already exist

import asyncio

from sqlalchemy import select
from src.core.config import settings
from src.core.security import hash_password
from src.db.session import AsyncSessionLocal
from src.users.models import User, UserRole

async def seed_admin() -> None:
    email = settings.system_admin_email.strip().lower()
    async with AsyncSessionLocal() as session:
        existing = await session.scalar(select(User).where(User.email == email))
        if existing is not None:
            print(f"Admin account '{email}' already exists.")
            return

        admin = User(
            first_name="System",
            last_name="Admin",
            email=email,
            password_hash=hash_password(settings.system_admin_password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        print(f"Created initial admin account '{email}'.")

if __name__ == "__main__":
    asyncio.run(seed_admin())