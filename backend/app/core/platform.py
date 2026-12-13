"""Platform-level (cross-tenant) administrator helpers.

A platform administrator is a global operator who can manage tenants, plans
and subscriptions. Bootstrap is environment-driven so no tenant-scoped role can
grant itself control-plane access.
"""

from app.core.config import settings


def platform_admin_emails() -> set[str]:
    return {
        item.strip().lower()
        for item in (settings.platform_admin_emails or "").split(",")
        if item.strip()
    }


def is_platform_admin(user) -> bool:
    if user is None:
        return False
    return (user.email or "").strip().lower() in platform_admin_emails()
