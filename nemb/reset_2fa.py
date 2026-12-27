"""Turn off two-factor login for an account whose device and recovery codes are lost."""
import asyncio
import sys

from api.cli.container import app_container
from api.services.crud.users import UserService


async def main(email):
    async with app_container() as container:
        users = await container.get(UserService)
        user = await users.get_or_none(None, email=email)
        if not user:
            sys.exit(f"User {email} not found")
        user.fido2_devices[:] = []
        if user.tfa_enabled:
            await users.disable_totp(user)
        await users.session.commit()
        await users.token_service.logout_all(user)
        await users.session.commit()
    print(f"Two-factor login of {email} is off. Log in and turn it on again.")


asyncio.run(main(sys.argv[1]))
