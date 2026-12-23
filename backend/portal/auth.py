"""Works out who is calling, using the token claims API Gateway passes to us.

API Gateway has already checked the token's signature, expiry, issuer and
audience before Lambda runs. This code only reads the verified claims.
"""

from dataclasses import dataclass

from portal.responses import ApiError

ADMIN_GROUP = "admins"


@dataclass(frozen=True)
class User:
    id: str
    email: str
    is_admin: bool


def _parse_groups(raw) -> set[str]:
    # HTTP APIs turn a list claim into a string such as "[admins staff]".
    if isinstance(raw, list):
        return set(raw)
    return set((raw or "").strip("[]").replace(",", " ").split())


def current_user(event: dict) -> User:
    try:
        claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
        return User(
            id=claims["sub"],
            email=claims["email"],
            is_admin=ADMIN_GROUP in _parse_groups(claims.get("cognito:groups")),
        )
    except KeyError:
        raise ApiError(401, "You need to sign in.") from None


def require_admin(user: User) -> None:
    if not user.is_admin:
        raise ApiError(403, "Only admissions staff can do this.")
