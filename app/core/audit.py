from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, ClassVar

from fastapi_jwt import JwtAuthorizationCredentials
from tortoise.models import Model

# ContextVar menyimpan state audit khusus untuk 1 request async yang sedang berjalan,
# sehingga data antar-user yang mengakses API bersamaan tidak akan saling tertukar.
_audit_actor_ctx: ContextVar[JwtAuthorizationCredentials | dict | None] = ContextVar(
  "audit_actor_ctx",
  default=None,
)
_audit_enabled_ctx: ContextVar[bool] = ContextVar("audit_enabled_ctx", default=False)
_audit_action_ctx: ContextVar[str | None] = ContextVar("audit_action_ctx", default=None)
_audit_metadata_ctx: ContextVar[dict | None] = ContextVar(
  "audit_metadata_ctx",
  default=None,
)
_audit_request_ctx: ContextVar[dict | None] = ContextVar(
  "audit_request_ctx",
  default=None,
)


def _normalize_value(value: Any) -> Any:
  """Ubah tipe data Python (Decimal, datetime, dll.) agar aman disimpan sebagai JSON."""
  if value is None:
    return None
  if isinstance(value, (str, int, float, bool)):
    return value
  if isinstance(value, Decimal):
    return float(value)
  if isinstance(value, (datetime, date, time)):
    return value.isoformat()
  if isinstance(value, dict):
    result = {}
    for key, item in value.items():
      result[str(key)] = _normalize_value(item)
    return result
  if isinstance(value, (list, tuple, set)):
    return [_normalize_value(item) for item in value]
  return str(value)


def _remove_excluded_fields(
  row: dict | None,
  exclude_fields: set[str],
) -> dict | None:
  """Hapus kolom sensitif/besar (seperti password atau embedding) dari data audit."""
  if row is None:
    return None
  if not exclude_fields:
    return dict(row)

  cleaned = {}
  for key, value in row.items():
    if key not in exclude_fields:
      cleaned[key] = value
  return cleaned


def _get_changed_fields(
  before_row: dict | None,
  after_row: dict | None,
) -> tuple[dict, dict]:
  """Bandingkan data lama dan baru, lalu kembalikan hanya kolom yang berubah."""
  before_data = before_row or {}
  after_data = after_row or {}

  before_diff = {}
  after_diff = {}

  all_keys = set(before_data.keys()) | set(after_data.keys())
  for key in sorted(all_keys):
    old_value = before_data.get(key)
    new_value = after_data.get(key)
    if old_value != new_value:
      before_diff[key] = old_value
      after_diff[key] = new_value

  return before_diff, after_diff


def _extract_request_info(scope: dict) -> dict:
  """Ambil informasi dasar HTTP (IP, User-Agent, method, path) dari ASGI scope."""
  headers = {}
  for raw_name, raw_value in scope.get("headers", []):
    name = raw_name.decode("latin1").lower()
    value = raw_value.decode("latin1")
    headers[name] = value

  forwarded_for = headers.get("x-forwarded-for")
  if forwarded_for:
    ip_address = forwarded_for.split(",")[0].strip()
  else:
    client = scope.get("client")
    ip_address = client[0] if client else None

  return {
    "ip_address": ip_address,
    "user_agent": headers.get("user-agent"),
    "method": scope.get("method"),
    "path": scope.get("path"),
  }


class AuditContextMiddleware:
  """Middleware ASGI untuk merekam info HTTP request dan mereset context audit di akhir request."""

  def __init__(self, app):
    self.app = app

  async def __call__(self, scope, receive, send):
    # Lewati langsung jika bukan request HTTP (misalnya WebSocket atau lifespan).
    if scope.get("type") != "http":
      await self.app(scope, receive, send)
      return

    # Inisialisasi ulang seluruh state audit untuk request baru.
    token_enabled = _audit_enabled_ctx.set(False)
    token_actor = _audit_actor_ctx.set(None)
    token_action = _audit_action_ctx.set(None)
    token_metadata = _audit_metadata_ctx.set(None)
    token_request = _audit_request_ctx.set(_extract_request_info(scope))

    try:
      await self.app(scope, receive, send)
    finally:
      # Pastikan state selalu bersih kembali setelah request selesai.
      _audit_request_ctx.reset(token_request)
      _audit_metadata_ctx.reset(token_metadata)
      _audit_action_ctx.reset(token_action)
      _audit_actor_ctx.reset(token_actor)
      _audit_enabled_ctx.reset(token_enabled)


def get_actor_payload(actor: JwtAuthorizationCredentials | dict | None) -> dict:
  if actor is None:
    return {}
  payload = actor.subject if hasattr(actor, "subject") else actor
  if not isinstance(payload, dict):
    return {}
  return payload


def set_audit_actor(actor: JwtAuthorizationCredentials | dict | None) -> None:
  _audit_actor_ctx.set(actor)


def get_current_audit_actor() -> JwtAuthorizationCredentials | dict | None:
  return _audit_actor_ctx.get()


def enable_audit(enabled: bool = True) -> None:
  _audit_enabled_ctx.set(enabled)


def is_audit_enabled() -> bool:
  return _audit_enabled_ctx.get()


def set_audit_request_context(request_info: dict | None) -> None:
  _audit_request_ctx.set(request_info)


def get_current_audit_request_context() -> dict | None:
  return _audit_request_ctx.get()


@contextmanager
def audit_action(action: str | None, metadata: dict | None = None):
  """Atur nama aksi dan metadata custom sementara selama blok `with` berjalan."""
  token_action = _audit_action_ctx.set(action)
  token_metadata = _audit_metadata_ctx.set(metadata)
  try:
    yield
  finally:
    _audit_action_ctx.reset(token_action)
    _audit_metadata_ctx.reset(token_metadata)


def get_current_audit_action() -> str | None:
  return _audit_action_ctx.get()


def get_current_audit_metadata() -> dict | None:
  return _audit_metadata_ctx.get()


async def log_audit(
  *,
  actor: JwtAuthorizationCredentials | dict | None,
  action: str,
  table_name: str,
  record_id: str | int | None = None,
  before_data: dict | list | None = None,
  after_data: dict | list | None = None,
  metadata: dict | None = None,
) -> None:
  from app.models.audit_log import AuditLog

  payload = get_actor_payload(actor)

  # Gabungkan konteks HTTP otomatis (metadata.request) dengan metadata custom jika ada.
  merged_metadata: dict[str, Any] = {}
  request_ctx = get_current_audit_request_context()
  if request_ctx:
    merged_metadata["request"] = request_ctx
  if metadata:
    merged_metadata.update(metadata)

  await AuditLog.create(
    actor_username=payload.get("username"),
    actor_id_karyawan=payload.get("id_karyawan"),
    actor_role=payload.get("roles"),
    action=action,
    table_name=table_name,
    record_id=str(record_id) if record_id is not None else None,
    before_data=_normalize_value(before_data),
    after_data=_normalize_value(after_data),
    metadata=_normalize_value(merged_metadata) if merged_metadata else None,
  )


class AuditableModel(Model):
  """Base model Tortoise yang otomatis mencatat create, edit (diff-only), dan delete ke audit_log."""

  # Override di model turunan untuk menyembunyikan kolom tertentu, contoh:
  # audit_exclude = {"passwd"}
  audit_exclude: ClassVar[set[str]] = set()

  class Meta:
    abstract = True

  async def save(self, *args, **kwargs) -> None:
    if not is_audit_enabled():
      await super().save(*args, **kwargs)
      return

    pk_attr = self._meta.pk_attr
    pk_value = getattr(self, pk_attr, None)
    before_row = None
    is_existing = bool(self._saved_in_db and pk_value is not None)

    if is_existing:
      before_items = (
        await self.__class__.filter(**{pk_attr: pk_value}).limit(1).values()
      )
      before_row = before_items[0] if before_items else None

    await super().save(*args, **kwargs)

    new_pk = getattr(self, pk_attr, None)
    after_items = await self.__class__.filter(**{pk_attr: new_pk}).limit(1).values()
    after_row = after_items[0] if after_items else None

    exclude_fields = set(self.audit_exclude)
    before_clean = _remove_excluded_fields(_normalize_value(before_row), exclude_fields)
    after_clean = _remove_excluded_fields(_normalize_value(after_row), exclude_fields)

    if is_existing:
      before_payload, after_payload = _get_changed_fields(before_clean, after_clean)
      # Jika tidak ada kolom yang berubah (atau hanya kolom di audit_exclude),
      # lewati pencatatan audit agar log tidak penuh dengan data kosong.
      if not before_payload and not after_payload:
        return
      default_action = "edit"
    else:
      before_payload = None
      after_payload = after_clean
      default_action = "create"

    action = get_current_audit_action() or default_action
    await log_audit(
      actor=get_current_audit_actor(),
      action=action,
      table_name=self._meta.db_table,
      record_id=new_pk,
      before_data=before_payload,
      after_data=after_payload,
      metadata=get_current_audit_metadata(),
    )

  async def delete(self, *args, **kwargs) -> None:
    if not is_audit_enabled():
      await super().delete(*args, **kwargs)
      return

    pk_attr = self._meta.pk_attr
    pk_value = getattr(self, pk_attr, None)
    before_items = await self.__class__.filter(**{pk_attr: pk_value}).limit(1).values()
    before_row = before_items[0] if before_items else None

    await super().delete(*args, **kwargs)

    exclude_fields = set(self.audit_exclude)
    before_payload = _remove_excluded_fields(
      _normalize_value(before_row),
      exclude_fields,
    )

    action = get_current_audit_action() or "delete"
    await log_audit(
      actor=get_current_audit_actor(),
      action=action,
      table_name=self._meta.db_table,
      record_id=pk_value,
      before_data=before_payload,
      after_data=None,
      metadata=get_current_audit_metadata(),
    )
