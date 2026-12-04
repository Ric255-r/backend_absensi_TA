ROLE_ADMIN = "admin"
ROLE_OWNER = "owner"
ROLE_KARYAWAN = "karyawan"
ROLE_DEVELOPER = "developer"

ADMIN_ROLES = {ROLE_ADMIN, ROLE_OWNER}
ADMIN_LOGIN_ROLES = {ROLE_ADMIN, ROLE_OWNER, ROLE_DEVELOPER}
SUBSCRIPTION_ADMIN_ROLES = {ROLE_DEVELOPER}


def normalize_role(role: str | None) -> str:
  return str(role or "").strip().lower()


def get_actor_role(actor) -> str:
  if not actor:
    return ""
  subject = actor.subject if hasattr(actor, "subject") else actor
  return normalize_role(subject.get("roles"))
