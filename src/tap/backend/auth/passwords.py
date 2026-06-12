import asyncio

import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


async def verify_password_async(password: str, password_hash: str) -> bool:
    # bcrypt намеренно медленный — не блокируем event loop
    return await asyncio.to_thread(verify_password, password, password_hash)
