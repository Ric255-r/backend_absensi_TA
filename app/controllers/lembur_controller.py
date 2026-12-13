import json
import os
import uuid
from datetime import date, datetime, time, timedelta

from fastapi import BackgroundTasks, HTTPException
from fastapi_jwt import JwtAuthorizationCredentials
from starlette.datastructures import UploadFile
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.core.audit import get_actor_payload, log_audit
from app.core.config import get_upload_dir
from app.models import (
  Absensi,
  Karyawan,
  KonfigurasiAplikasi,
  PengajuanAbsen,
  PengajuanLembur,
)
from app.realtime.absensi_ws import absensi_connections, admin_to_user_conn

FOTO_LEMBUR_DIR = str(get_upload_dir("attendance", "lembur"))
VALID_JENIS_LEMBUR = ("lembur_biasa", "lembur_libur")


def _save_bytes_to_file(file_bytes: bytes, dest_path: str) -> None:
  os.makedirs(os.path.dirname(dest_path), exist_ok=True)
  with open(dest_path, "wb") as file_obj:
    file_obj.write(file_bytes)


def _normalize_time_value(value) -> time | None:
  """Mengubah nilai TIME / timedelta / string HH:MM(:SS) menjadi objek time."""
  if value is None or value == "":
    return None
  if isinstance(value, time):
    return value
  if isinstance(value, timedelta):
    total_seconds = int(value.total_seconds()) % (24 * 3600)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return time(hour=hours, minute=minutes, second=seconds)
  if isinstance(value, str):
    raw = value.strip()
    if len(raw) == 5:
      raw = f"{raw}:00"
    return time.fromisoformat(raw)
  raise ValueError("Format jam tidak valid")


def calculate_overtime_minutes(jam_mulai: time, jam_selesai: time) -> int:
  """Menghitung selisih durasi lembur dalam menit."""
  base_day = date(2000, 1, 1)
  start_dt = datetime.combine(base_day, jam_mulai)
  end_dt = datetime.combine(base_day, jam_selesai)
  if end_dt <= start_dt:
    return 0
  return int((end_dt - start_dt).total_seconds() // 60)


def _format_time_str(value) -> str | None:
  normalized = _normalize_time_value(value)
  if not normalized:
    return None
  return normalized.strftime("%H:%M")


async def _get_min_overtime_minutes() -> int:
  config_rows = await KonfigurasiAplikasi.all().order_by("id_pengaturan").limit(1)
  config = config_rows[0] if config_rows else None
  return int(getattr(config, "min_durasi_lembur_menit", 30)) if config else 30


async def get_employee_lembur_list(
  user: JwtAuthorizationCredentials,
  month: str | None = None,
  year: str | None = None,
  jenis_lembur: str | None = None,
) -> dict:
  """Mengambil riwayat pengajuan lembur milik karyawan beserta batas minimal durasi."""
  id_karyawan = user["id_karyawan"]
  min_durasi_menit = await _get_min_overtime_minutes()

  query = PengajuanLembur.filter(karyawan_id=id_karyawan)
  if month:
    query = query.filter(tanggal__month=int(month))
  if year:
    query = query.filter(tanggal__year=int(year))
  if jenis_lembur in VALID_JENIS_LEMBUR:
    query = query.filter(jenis_lembur=jenis_lembur)

  rows = await query.order_by("-tanggal", "-id_lembur").values()

  items: list[dict] = []
  for row in rows:
    items.append(
      {
        "id_lembur": row["id_lembur"],
        "id_karyawan": row["id_karyawan"],
        "id_absensi": row["id_absensi"],
        "tanggal": row["tanggal"].isoformat() if isinstance(row["tanggal"], (date, datetime)) else row["tanggal"],
        "jenis_lembur": row["jenis_lembur"],
        "jam_mulai": _format_time_str(row["jam_mulai"]),
        "jam_selesai": _format_time_str(row["jam_selesai"]),
        "durasi_menit": row["durasi_menit"],
        "keterangan": row["keterangan"],
        "foto_lampiran": row["foto_lampiran"],
        "status": row["status"],
        "alasan_penolakan": row["alasan_penolakan"],
        "reviewed_by": row["reviewed_by"],
        "reviewed_at": row["reviewed_at"].isoformat() if row["reviewed_at"] else None,
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
      }
    )

  return {
    "status": "ok",
    "min_durasi_lembur_menit": min_durasi_menit,
    "data": items,
  }


async def store_employee_lembur(
  form_data: dict,
  background_tasks: BackgroundTasks,
  user: JwtAuthorizationCredentials,
) -> dict:
  """Menyimpan pengajuan lembur biasa atau lembur libur dari aplikasi mobile."""
  id_karyawan = user["id_karyawan"]

  # 1. Validasi jenis lembur, tanggal, dan keterangan
  jenis_lembur = str(form_data.get("jenis_lembur") or "").strip().lower()
  if jenis_lembur not in VALID_JENIS_LEMBUR:
    raise HTTPException(
      status_code=400,
      detail="jenis_lembur harus 'lembur_biasa' atau 'lembur_libur'",
    )

  tanggal_str = str(form_data.get("tanggal") or "").strip()
  if not tanggal_str:
    raise HTTPException(status_code=400, detail="tanggal wajib diisi (YYYY-MM-DD)")

  try:
    target_date = date.fromisoformat(tanggal_str)
  except ValueError as exc:
    raise HTTPException(status_code=400, detail="Format tanggal harus YYYY-MM-DD") from exc

  keterangan = str(form_data.get("keterangan") or "").strip()
  if not keterangan:
    raise HTTPException(status_code=400, detail="keterangan lembur wajib diisi")

  # 2. Validasi jam mulai & jam selesai
  try:
    jam_mulai = _normalize_time_value(form_data.get("jam_mulai"))
    jam_selesai = _normalize_time_value(form_data.get("jam_selesai"))
  except ValueError as exc:
    raise HTTPException(status_code=400, detail="Format jam harus HH:MM atau HH:MM:SS") from exc

  if not jam_mulai or not jam_selesai:
    raise HTTPException(status_code=400, detail="jam_mulai dan jam_selesai wajib diisi")

  durasi_menit = calculate_overtime_minutes(jam_mulai, jam_selesai)
  if durasi_menit <= 0:
    raise HTTPException(status_code=400, detail="jam_selesai harus lebih besar dari jam_mulai")

  # 3. Validasi minimal durasi lembur biasa dari tabel konfigurasi_aplikasi
  if jenis_lembur == "lembur_biasa":
    min_durasi_menit = await _get_min_overtime_minutes()
    if durasi_menit < min_durasi_menit:
      raise HTTPException(
        status_code=400,
        detail=(
          f"Durasi lembur ({durasi_menit} menit) kurang dari batas minimal "
          f"{min_durasi_menit} menit."
        ),
      )

  # 4. Pastikan karyawan tidak sedang cuti/izin/sakit yang sudah disetujui di tanggal tersebut
  has_approved_leave = await PengajuanAbsen.filter(
    Q(karyawan_id=id_karyawan)
    & Q(tanggal_mulai__lte=target_date)
    & Q(tanggal_akhir__gte=target_date)
    & Q(status="approved")
  ).exists()
  if has_approved_leave:
    raise HTTPException(
      status_code=400,
      detail="Tidak dapat mengajukan lembur pada tanggal cuti/izin/sakit yang sudah disetujui.",
    )

  # 5. Cegah duplikasi pengajuan aktif (pending/approved) untuk jenis & tanggal yang sama
  existing_active = await PengajuanLembur.filter(
    karyawan_id=id_karyawan,
    tanggal=target_date,
    jenis_lembur=jenis_lembur,
    status__in=["pending", "approved"],
  ).exists()
  if existing_active:
    raise HTTPException(
      status_code=400,
      detail="Anda sudah memiliki pengajuan lembur aktif pada tanggal tersebut.",
    )

  # 6. Tautkan dengan absensi hari tersebut jika sudah ada
  day_start = datetime.combine(target_date, time.min)
  day_end = day_start + timedelta(days=1)
  absensi_match = await Absensi.filter(
    karyawan_id=id_karyawan,
    tanggal_absen__gte=day_start,
    tanggal_absen__lt=day_end,
    pengajuan="hadir",
  ).first()

  # 7. Simpan foto lampiran jika ada
  foto_lampiran = form_data.get("foto_lampiran")
  filename = None
  if isinstance(foto_lampiran, UploadFile):
    photo_bytes = await foto_lampiran.read()
    if photo_bytes:
      filename = f"{uuid.uuid4()}.jpg"
      dest_path = os.path.join(FOTO_LEMBUR_DIR, filename)
      background_tasks.add_task(_save_bytes_to_file, photo_bytes, dest_path)

  # 8. Simpan ke database
  created = await PengajuanLembur.create(
    karyawan_id=id_karyawan,
    id_absensi=absensi_match.id_absensi if absensi_match else None,
    tanggal=target_date,
    jenis_lembur=jenis_lembur,
    jam_mulai=jam_mulai,
    jam_selesai=jam_selesai,
    durasi_menit=durasi_menit,
    keterangan=keterangan,
    foto_lampiran=filename,
    status="pending",
  )

  # 9. Broadcast WebSocket ke dashboard admin
  karyawan_row = await Karyawan.filter(id_karyawan=id_karyawan).limit(1).values("nama_karyawan")
  nama_karyawan = karyawan_row[0]["nama_karyawan"] if karyawan_row else id_karyawan
  label_jenis = "Lembur Libur" if jenis_lembur == "lembur_libur" else "Lembur Biasa"

  ws_payload = json.dumps(
    {
      "event": "lembur_created",
      "message": f"{nama_karyawan} mengajukan {label_jenis} ({target_date.isoformat()})",
      "effective_date": target_date.isoformat(),
      "payload": {
        "id_lembur": created.id_lembur,
        "id_karyawan": id_karyawan,
        "nama_karyawan": nama_karyawan,
        "jenis_lembur": jenis_lembur,
        "tanggal": target_date.isoformat(),
        "durasi_menit": durasi_menit,
        "status": "pending",
      },
    }
  )
  for ws_con in list(absensi_connections):
    try:
      await ws_con.send_text(ws_payload)
    except Exception:
      if ws_con in absensi_connections:
        absensi_connections.remove(ws_con)

  return {
    "status": "ok",
    "message": "Pengajuan lembur berhasil dikirim",
    "id_lembur": created.id_lembur,
    "durasi_menit": durasi_menit,
  }


async def get_all_lembur_for_admin(
  status_filter: str | None = None,
  jenis_filter: str | None = None,
) -> list[dict]:
  """Mengambil seluruh pengajuan lembur karyawan beserta data absensi aktual sebagai pembanding."""
  query = PengajuanLembur.all()
  if status_filter:
    query = query.filter(status=status_filter)
  if jenis_filter in VALID_JENIS_LEMBUR:
    query = query.filter(jenis_lembur=jenis_filter)

  rows = await query.order_by("-tanggal", "-id_lembur").values(
    "id_lembur",
    "id_karyawan",
    "id_absensi",
    "tanggal",
    "jenis_lembur",
    "jam_mulai",
    "jam_selesai",
    "durasi_menit",
    "keterangan",
    "foto_lampiran",
    "status",
    "alasan_penolakan",
    "reviewed_by",
    "reviewed_at",
    "created_at",
    "karyawan__nama_karyawan",
    "karyawan__departemen__nama_departemen",
  )

  # Ambil data absensi aktual untuk seluruh tanggal terkait agar admin bisa membandingkan jam pulang
  result: list[dict] = []
  for row in rows:
    tgl = row["tanggal"]
    day_start = datetime.combine(tgl, time.min)
    day_end = day_start + timedelta(days=1)

    absensi_row = await Absensi.filter(
      karyawan_id=row["id_karyawan"],
      tanggal_absen__gte=day_start,
      tanggal_absen__lt=day_end,
      pengajuan="hadir",
    ).limit(1).values("id_absensi", "check_in", "check_out", "status_absen")
    actual = absensi_row[0] if absensi_row else None

    result.append(
      {
        "id_lembur": row["id_lembur"],
        "id_karyawan": row["id_karyawan"],
        "nama_karyawan": row["karyawan__nama_karyawan"],
        "nama_departemen": row["karyawan__departemen__nama_departemen"],
        "id_absensi": row["id_absensi"] or (actual["id_absensi"] if actual else None),
        "tanggal": tgl.isoformat() if isinstance(tgl, (date, datetime)) else tgl,
        "jenis_lembur": row["jenis_lembur"],
        "jam_mulai": _format_time_str(row["jam_mulai"]),
        "jam_selesai": _format_time_str(row["jam_selesai"]),
        "durasi_menit": row["durasi_menit"],
        "keterangan": row["keterangan"],
        "foto_lampiran": row["foto_lampiran"],
        "status": row["status"],
        "alasan_penolakan": row["alasan_penolakan"],
        "reviewed_by": row["reviewed_by"],
        "reviewed_at": row["reviewed_at"].isoformat() if row["reviewed_at"] else None,
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "actual_check_in": actual["check_in"].isoformat() if actual and actual["check_in"] else None,
        "actual_check_out": actual["check_out"].isoformat() if actual and actual["check_out"] else None,
        "actual_status_absen": actual["status_absen"] if actual else None,
      }
    )

  return result


async def review_lembur_by_admin(
  id_lembur: int,
  status: str,
  alasan_penolakan: str | None,
  actor: JwtAuthorizationCredentials | dict | None = None,
) -> dict:
  """Menyetujui atau menolak pengajuan lembur karyawan oleh admin."""
  if status not in ("approved", "rejected"):
    raise HTTPException(status_code=400, detail="Status harus 'approved' atau 'rejected'")

  if status == "rejected" and not (alasan_penolakan or "").strip():
    raise HTTPException(
      status_code=400,
      detail="Alasan penolakan wajib diisi jika menolak pengajuan lembur",
    )

  lembur = await PengajuanLembur.filter(id_lembur=id_lembur).first()
  if not lembur:
    raise HTTPException(status_code=404, detail="Data pengajuan lembur tidak ditemukan")

  before_data = {
    "id_lembur": lembur.id_lembur,
    "id_karyawan": lembur.id_karyawan,
    "status": lembur.status,
    "jenis_lembur": lembur.jenis_lembur,
  }

  actor_payload = get_actor_payload(actor)
  reviewer_username = actor_payload.get("username")
  now = datetime.now()
  clean_reason = alasan_penolakan.strip() if status == "rejected" and alasan_penolakan else None

  async with in_transaction() as db:
    await PengajuanLembur.filter(id_lembur=id_lembur).using_db(db).update(
      status=status,
      alasan_penolakan=clean_reason,
      reviewed_by=reviewer_username,
      reviewed_at=now,
    )

    # Jika lembur_libur disetujui dan sudah ada absensi pending pada tanggal itu, sinkronkan ke approved
    if lembur.jenis_lembur == "lembur_libur" and status == "approved" and lembur.id_absensi:
      await Absensi.filter(
        id_absensi=lembur.id_absensi,
        status_absen="pending",
      ).using_db(db).update(
        status_absen="approved",
        approval_source="manual",
      )

  await log_audit(
    actor=actor,
    action="approve" if status == "approved" else "reject",
    table_name="pengajuan_lembur",
    record_id=id_lembur,
    before_data=before_data,
    after_data={
      "id_lembur": id_lembur,
      "status": status,
      "alasan_penolakan": clean_reason,
    },
  )

  # Notifikasi WebSocket ke user
  for ws_con in list(admin_to_user_conn):
    try:
      await ws_con.send_text(
        json.dumps(
          {
            "id_karyawan": lembur.id_karyawan,
            "status": status,
            "message": f"Pengajuan lembur Anda telah di-{status}",
          }
        )
      )
    except Exception:
      if ws_con in admin_to_user_conn:
        admin_to_user_conn.remove(ws_con)

  return {"status": "ok", "message": f"Pengajuan lembur berhasil di-{status}"}


async def assign_holiday_overtime_by_admin(
  id_karyawan: str,
  tanggal_str: str,
  keterangan: str,
  jam_mulai_str: str | None = None,
  jam_selesai_str: str | None = None,
  actor: JwtAuthorizationCredentials | dict | None = None,
) -> dict:
  """Admin/Owner menugaskan lembur_libur (langsung approved) untuk karyawan pada hari libur/Minggu."""
  karyawan_exists = await Karyawan.filter(id_karyawan=id_karyawan).exists()
  if not karyawan_exists:
    raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan")

  try:
    target_date = date.fromisoformat(tanggal_str.strip())
  except ValueError as exc:
    raise HTTPException(status_code=400, detail="Format tanggal harus YYYY-MM-DD") from exc

  try:
    jam_mulai = _normalize_time_value(jam_mulai_str) if jam_mulai_str else None
    jam_selesai = _normalize_time_value(jam_selesai_str) if jam_selesai_str else None
  except ValueError as exc:
    raise HTTPException(status_code=400, detail="Format jam harus HH:MM") from exc

  durasi_menit = (
    calculate_overtime_minutes(jam_mulai, jam_selesai)
    if jam_mulai and jam_selesai
    else 0
  )

  actor_payload = get_actor_payload(actor)
  reviewer_username = actor_payload.get("username")
  now = datetime.now()

  existing = await PengajuanLembur.filter(
    karyawan_id=id_karyawan,
    tanggal=target_date,
    jenis_lembur="lembur_libur",
  ).first()

  if existing:
    await PengajuanLembur.filter(id_lembur=existing.id_lembur).update(
      jam_mulai=jam_mulai or existing.jam_mulai,
      jam_selesai=jam_selesai or existing.jam_selesai,
      durasi_menit=durasi_menit or existing.durasi_menit,
      keterangan=keterangan.strip(),
      status="approved",
      alasan_penolakan=None,
      reviewed_by=reviewer_username,
      reviewed_at=now,
    )
    record_id = existing.id_lembur
  else:
    created = await PengajuanLembur.create(
      karyawan_id=id_karyawan,
      tanggal=target_date,
      jenis_lembur="lembur_libur",
      jam_mulai=jam_mulai,
      jam_selesai=jam_selesai,
      durasi_menit=durasi_menit,
      keterangan=keterangan.strip(),
      status="approved",
      reviewed_by=reviewer_username,
      reviewed_at=now,
    )
    record_id = created.id_lembur

  await log_audit(
    actor=actor,
    action="approve",
    table_name="pengajuan_lembur",
    record_id=record_id,
    after_data={
      "id_karyawan": id_karyawan,
      "tanggal": target_date.isoformat(),
      "jenis_lembur": "lembur_libur",
      "status": "approved",
      "assigned_by": reviewer_username,
    },
  )

  return {"status": "ok", "message": f"Penugasan lembur libur untuk {id_karyawan} berhasil disimpan"}
