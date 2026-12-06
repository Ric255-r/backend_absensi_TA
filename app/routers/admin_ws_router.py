from authlib.jose.errors import JoseError
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi_jwt.jwt_backends.abstract_backend import BackendException

from app.core.roles import ADMIN_ROLES, normalize_role
from app.realtime.absensi_ws import absensi_connections, admin_to_user_conn
from jwt_auth import access_security

router = APIRouter(prefix="/admin", tags=["AdminWS"])


def _extract_ws_subject(websocket: WebSocket) -> dict | None:
  token = websocket.query_params.get("token")
  if not token:
    auth_header = websocket.headers.get("authorization")
    if auth_header:
      token = auth_header
  if not token:
    token = websocket.cookies.get("access_token_cookie")
  if not token:
    return None

  try:
    normalized = access_security._normalize_token(token)
    payload = access_security.jwt_backend.decode(normalized, access_security.secret_key)
    subject = payload.get("subject") if isinstance(payload, dict) else None
    return subject if isinstance(subject, dict) else payload
  except (BackendException, JoseError, Exception):
    return None


@router.websocket("/ws-absensi")
async def ws_absensi(websocket: WebSocket):
  subject = _extract_ws_subject(websocket)
  if not subject or normalize_role(subject.get("roles")) not in ADMIN_ROLES:
    await websocket.close(code=1008)
    return

  await websocket.accept()
  absensi_connections.append(websocket)

  try:
    while True:
      await websocket.receive_text()
  except (WebSocketDisconnect, Exception):
    if websocket in absensi_connections:
      absensi_connections.remove(websocket)


@router.websocket("/ws-user")
async def ws_absen_user(websocket: WebSocket):
  subject = _extract_ws_subject(websocket)
  if not subject:
    await websocket.close(code=1008)
    return

  await websocket.accept()
  admin_to_user_conn.append(websocket)

  try:
    while True:
      await websocket.receive_text()
  except (WebSocketDisconnect, Exception):
    if websocket in admin_to_user_conn:
      admin_to_user_conn.remove(websocket)
