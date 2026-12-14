"""Users and passwords."""
from werkzeug.security import check_password_hash, generate_password_hash

from cleanlines.database.models import User

MIN_PASSWORD_LENGTH = 10

# Checked when the email is unknown, so that case takes as long as a wrong password.
# Otherwise the response time would reveal which emails have accounts.
_UNUSED_HASH = generate_password_hash("not a real password")


def create_user(email: str, name: str, password: str) -> User:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    return User(email=email.strip().lower(), name=name, password_hash=generate_password_hash(password))


def password_matches(user: User | None, password: str) -> bool:
    matches = check_password_hash(user.password_hash if user else _UNUSED_HASH, password)
    return user is not None and matches
