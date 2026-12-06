import json
from fastapi import WebSocket

# Shared websocket connections for admin realtime updates.
absensi_connections: list[WebSocket] = []

# Ini dari User ke Admin
admin_to_user_conn: list[WebSocket] = []


async def broadcast_json(connections: list[WebSocket], payload: dict | str) -> None:
  """Kirim pesan JSON ke seluruh koneksi WebSocket aktif dan bersihkan socket yang terputus."""
  message = payload if isinstance(payload, str) else json.dumps(payload)
  for ws_con in list(connections):
    try:
      await ws_con.send_text(message)
    except Exception:
      if ws_con in connections:
        connections.remove(ws_con)

