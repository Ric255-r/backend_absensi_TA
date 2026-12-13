import os
import uuid
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")


def _now_jakarta() -> datetime:
  return datetime.now(JAKARTA_TZ).replace(tzinfo=None)

from fastapi import BackgroundTasks, HTTPException, UploadFile
from fastapi_jwt import JwtAuthorizationCredentials
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.core.config import get_upload_dir
from app.core.serializer import serialize_data
from app.models import (
  Absensi,
  HariLibur,
  JadwalKerja,
  JadwalMingguanKaryawan,
  Karyawan,
  KonfigurasiAplikasi,
)
from app.models.pengajuan_absen import PengajuanAbsen
from app.models.pengajuan_lembur import PengajuanLembur
from app.realtime.absensi_ws import absensi_connections, broadcast_json
from app.schemas.requests.absensi import CheckInRequest, CheckOutRequest
from services.face_recognition_service import verify_employee_face
from utils.fn_log_users import logger as logger_user

FOTO_CHECKIN = str(get_upload_dir("attendance", "checkin"))
FOTO_CHECKOUT = str(get_upload_dir("attendance", "checkout"))
STATUS_OK = "ok"
MESSAGE_ALREADY_CHECKIN = "Anda Sudah Checkin"
MESSAGE_ALREADY_CHECKOUT = "Anda Sudah CheckOut"
MESSAGE_NO_CHECKIN = "Belum Ada Checkin"
MESSAGE_NO_CHECKOUT = "Belum Ada Checkout"
MESSAGE_NO_CHECKIN_FOR_CHECKOUT = "Belum Ada Checkin"


def _day_bounds(dt: datetime) -> tuple[datetime, datetime]:
  start = datetime.combine(dt.date(), time.min)
  end = start + timedelta(days=1)
  return start, end


def _normalize_db_time(value) -> time:
  if isinstance(value, time):
    return value

  if isinstance(value, timedelta):
    total_seconds = int(value.total_seconds()) % (24 * 3600)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return time(hour=hours, minute=minutes, second=seconds)

  if isinstance(value, str):
    return time.fromisoformat(value)

  raise HTTPException(status_code=500, detail="Format waktu database tidak valid")


def _day_to_indo(day_name_en: str) -> str:
  mapping = {
    "Monday": "Senin",
    "Tuesday": "Selasa",
    "Wednesday": "Rabu",
    "Thursday": "Kamis",
    "Friday": "Jumat",
    "Saturday": "Sabtu",
    "Sunday": "Minggu",
  }
  return mapping.get(day_name_en, "Minggu")


def save_bytes_to_file(file_bytes: bytes, dest: str) -> None:
  with open(dest, "wb") as f:
    f.write(file_bytes)


async def get_attendance_data(
  user: JwtAuthorizationCredentials,
  month: str | None = None,
  year: str | None = None,
):
  logger_user.info(f"Karyawan: {user['nama_karyawan']} Mengakses Data Absensi")

  # Legacy behavior: tanpa month & year -> kembalikan 1 data absensi hari ini (dict)
  if not month and not year:
    day_start, day_end = _day_bounds(_now_jakarta())
    items = await Absensi.filter(
      karyawan_id=user["id_karyawan"],
      tanggal_absen__gte=day_start,
      tanggal_absen__lt=day_end,
    ).limit(1).values()
    item = items[0] if items else None
    return item

  # Legacy SQL butuh month + year; jika salah satu tidak ada, hasil effectively kosong.
  if not month or not year:
    return []

  absensi_records = await Absensi.filter(
    tanggal_absen__month=int(month),
    tanggal_absen__year=int(year),
    karyawan_id=user["id_karyawan"],
  ).values().order_by("tanggal_absen")

  report_data: list[dict] = []

  # Legacy behavior: LEFT JOIN pengajuan_absen berdasarkan rentang tanggal,
  # tanpa filter status pengajuan.
  for absensi in absensi_records:
    tgl_absen = absensi["tanggal_absen"].date()

    pengajuan_match = await PengajuanAbsen.filter(
      karyawan_id=user["id_karyawan"],
      status="approved",
      tanggal_mulai__lte=tgl_absen,
      tanggal_akhir__gte=tgl_absen,
    ).limit(1).values("keterangan", "foto_lampiran")
    pengajuan_match = pengajuan_match[0] if pengajuan_match else None

    row = dict(absensi)
    row["keterangan"] = pengajuan_match["keterangan"] if pengajuan_match else None
    row["foto_lampiran"] = (
      pengajuan_match["foto_lampiran"] if pengajuan_match else None
    )
    report_data.append(row)

  return report_data


async def validate_check_in_attendance(
  user: JwtAuthorizationCredentials,
) -> dict:
  now = _now_jakarta()
  day_start, day_end = _day_bounds(now)
  has_checkin = await Absensi.filter(
    karyawan_id=user["id_karyawan"],
    tanggal_absen__gte=day_start,
    tanggal_absen__lt=day_end,
    check_in__isnull=False,
  ).exists()

  in_pengajuan = await PengajuanAbsen.filter(
    Q(karyawan_id=user["id_karyawan"])
    & Q(tanggal_mulai__lte=now.date())
    & Q(tanggal_akhir__gte=now.date())
    & Q(status="approved")
  ).exists()

  if bool(has_checkin) or bool(in_pengajuan):
    raise HTTPException(
      status_code=403,
      detail=MESSAGE_ALREADY_CHECKIN,
    )

  return {"status": STATUS_OK, "message": MESSAGE_NO_CHECKIN}


async def validate_check_out_attendance(
  user: JwtAuthorizationCredentials,
) -> dict:
  now = _now_jakarta()
  day_start, day_end = _day_bounds(now)
  has_checkin = await Absensi.filter(
    karyawan_id=user["id_karyawan"],
    tanggal_absen__gte=day_start,
    tanggal_absen__lt=day_end,
    pengajuan="hadir",
    check_in__isnull=False,
  ).exists()

  has_check_out = await Absensi.filter(
    karyawan_id=user["id_karyawan"],
    tanggal_absen__gte=day_start,
    tanggal_absen__lt=day_end,
    check_out__isnull=False,
  ).exists()

  has_pengajuan = await PengajuanAbsen.filter(
    Q(karyawan_id=user["id_karyawan"])
    & Q(tanggal_mulai__lte=now.date())
    & Q(tanggal_akhir__gte=now.date())
    & Q(status="approved")
  ).exists()

  if bool(has_check_out) or bool(has_pengajuan):
    raise HTTPException(
      status_code=403,
      detail=MESSAGE_ALREADY_CHECKOUT,
    )

  if not has_checkin:
    raise HTTPException(
      status_code=404,
      detail=MESSAGE_NO_CHECKIN_FOR_CHECKOUT,
    )

  return {"status": STATUS_OK, "message": MESSAGE_NO_CHECKOUT}


async def _get_db_day_and_time() -> tuple[str, time]:
  now_jkt = _now_jakarta()
  return _day_to_indo(now_jkt.strftime("%A")), now_jkt.time()


async def _get_optional_shift_start_time(
  id_karyawan: str,
  day_name_indo: str,
) -> time | None:
  """Mengambil jam mulai shift karyawan; mengembalikan None jika hari libur/off."""
  weekly_schedule = await JadwalMingguanKaryawan.filter(
    karyawan_id=id_karyawan,
    hari=day_name_indo,
  ).limit(1)
  weekly_schedule = weekly_schedule[0] if weekly_schedule else None
  if not weekly_schedule:
    return None

  schedule = await JadwalKerja.filter(
    hari_dalam_seminggu=day_name_indo,
    nama_shift=weekly_schedule.kode_shift,
  ).limit(1)
  schedule = schedule[0] if schedule else None

  if not schedule or not schedule.shift_mulai:
    return None

  return _normalize_db_time(schedule.shift_mulai)


async def store_check_in_attendance(
  payload: CheckInRequest,
  photo: UploadFile,
  background_task: BackgroundTasks,
  user: JwtAuthorizationCredentials,
) -> dict:
  now = _now_jakarta()
  day_start, day_end = _day_bounds(now)

  has_checkin = await Absensi.filter(
    karyawan_id=user["id_karyawan"],
    tanggal_absen__gte=day_start,
    tanggal_absen__lt=day_end,
    check_in__isnull=False,
  ).exists()
  if has_checkin:
    raise HTTPException(status_code=403, detail=MESSAGE_ALREADY_CHECKIN)

  in_pengajuan = await PengajuanAbsen.filter(
    Q(karyawan_id=user["id_karyawan"])
    & Q(tanggal_mulai__lte=now.date())
    & Q(tanggal_akhir__gte=now.date())
    & Q(status="approved")
  ).exists()
  if in_pengajuan:
    raise HTTPException(status_code=403, detail=MESSAGE_ALREADY_CHECKIN)

  day_name_indo, db_now_time = await _get_db_day_and_time()

  config_rows = await KonfigurasiAplikasi.all().order_by("id_pengaturan").limit(1)
  config = config_rows[0] if config_rows else None
  if not config:
    raise HTTPException(status_code=500, detail="Konfigurasi aplikasi tidak ditemukan")

  is_holiday = await HariLibur.filter(tanggal=now.date()).exists()
  shift_mulai_time = await _get_optional_shift_start_time(
    id_karyawan=user["id_karyawan"],
    day_name_indo=day_name_indo,
  )
  is_off_day = is_holiday or (shift_mulai_time is None)
  is_lembur_libur = is_off_day

  if is_off_day:
    is_telat = 0
  else:
    batas_waktu_checkin = datetime.combine(now.date(), shift_mulai_time) + timedelta(
      minutes=config.toleransi_terlambat
    )
    waktu_checkin_sekarang = datetime.combine(now.date(), db_now_time)
    is_telat = 1 if waktu_checkin_sekarang > batas_waktu_checkin else 0

  approved_holiday_lembur = None
  if is_off_day:
    approved_holiday_lembur = await PengajuanLembur.filter(
      karyawan_id=user["id_karyawan"],
      tanggal=now.date(),
      jenis_lembur="lembur_libur",
      status="approved",
    ).first()

  # 1. Baca bytes foto agar bisa langsung diverifikasi oleh InsightFace
  photo_bytes = await photo.read()

  # 2. Jalankan verifikasi wajah jika fitur auto-approve aktif
  face_auto_enabled = bool(getattr(config, "face_auto_approve_enabled", True))
  face_threshold = float(getattr(config, "face_similarity_threshold", 0.60))

  if face_auto_enabled:
    face_result = await verify_employee_face(
      id_karyawan=user["id_karyawan"],
      image_bytes=photo_bytes,
      threshold=face_threshold,
    )
    face_score_checkin = face_result["score"]
    face_status_checkin = face_result["status"]
    if face_result["is_matched"]:
      status_absen = "approved"
      approval_source = "auto_face"
    else:
      status_absen = "pending"
      approval_source = "manual"
  else:
    face_score_checkin = None
    face_status_checkin = "disabled"
    status_absen = "pending"
    approval_source = "manual"

  # Opsi B: Jika check-in hari Minggu/libur tanpa izin lembur_libur approved, wajib review admin
  if is_off_day and not approved_holiday_lembur:
    status_absen = "pending"
    approval_source = "manual"

  # 3. Simpan data absensi ke database
  filename = f"{uuid.uuid4()}.jpg"
  file_location = os.path.join(FOTO_CHECKIN, filename)
  os.makedirs(FOTO_CHECKIN, exist_ok=True)

  async with in_transaction() as db:
    await Karyawan.filter(id_karyawan=user["id_karyawan"]).select_for_update().using_db(db).first()
    already_checked_in = await Absensi.filter(
      karyawan_id=user["id_karyawan"],
      tanggal_absen__gte=day_start,
      tanggal_absen__lt=day_end,
      check_in__isnull=False,
    ).using_db(db).exists()
    if already_checked_in:
      raise HTTPException(status_code=403, detail=MESSAGE_ALREADY_CHECKIN)

    created_absensi = await Absensi.create(
      karyawan_id=user["id_karyawan"],
      tanggal_absen=now,
      check_in=now,
      latitude_checkin=payload.latitude_checkin,
      longitude_checkin=payload.longitude_checkin,
      foto_checkin=filename,
      is_telat=is_telat,
      pengajuan=payload.pengajuan or "hadir",
      status_absen=status_absen,
      face_score_checkin=face_score_checkin,
      face_status_checkin=face_status_checkin,
      approval_source=approval_source,
      is_lembur_libur=is_lembur_libur,
      using_db=db,
    )

    # Jika masuk di hari libur/Minggu, catat atau tautkan record pengajuan_lembur (lembur_libur)
    if is_off_day:
      existing_lembur = await PengajuanLembur.filter(
        karyawan_id=user["id_karyawan"],
        tanggal=now.date(),
        jenis_lembur="lembur_libur",
        status__in=["pending", "approved"],
      ).using_db(db).first()

      if existing_lembur:
        await PengajuanLembur.filter(id_lembur=existing_lembur.id_lembur).using_db(db).update(
          id_absensi=created_absensi.id_absensi,
          jam_mulai=existing_lembur.jam_mulai or now.time(),
        )
      else:
        await PengajuanLembur.create(
          karyawan_id=user["id_karyawan"],
          id_absensi=created_absensi.id_absensi,
          tanggal=now.date(),
          jenis_lembur="lembur_libur",
          jam_mulai=now.time(),
          durasi_menit=0,
          keterangan="Check-in otomatis pada hari libur/Minggu",
          status="pending",
          using_db=db,
        )

  data_karyawan_rows = await Karyawan.filter(id_karyawan=user["id_karyawan"]).limit(1).values(
    "id_karyawan", "nama_karyawan"
  )
  data_karyawan = data_karyawan_rows[0] if data_karyawan_rows else None

  if data_karyawan:
    await broadcast_json(
      absensi_connections,
      {
        "message": f"Check in baru dari {data_karyawan['nama_karyawan']}",
        "status_absen": status_absen,
        "approval_source": approval_source,
        "data": serialize_data(data_karyawan),
      },
    )

  # 4. Simpan file foto ke storage di background
  background_task.add_task(save_bytes_to_file, photo_bytes, file_location)
  logger_user.info(f"Karyawan: {user['nama_karyawan']} Mengajukan Presensi Check In ({status_absen})")

  return {
    "status": STATUS_OK,
    "message": "Sukses Simpan Data",
    "status_absen": status_absen,
    "face_status": face_status_checkin,
    "face_score": face_score_checkin,
  }


async def store_check_out_attendance(
  payload: CheckOutRequest,
  photo: UploadFile,
  background_task: BackgroundTasks,
  user: JwtAuthorizationCredentials,
) -> dict:
  now = _now_jakarta()
  day_start, day_end = _day_bounds(now)

  # 1. Cari data absensi hadir hari ini (karyawan harus sudah check-in)
  absensi = await Absensi.filter(
    tanggal_absen__gte=day_start,
    tanggal_absen__lt=day_end,
    karyawan_id=user["id_karyawan"],
    pengajuan="hadir",
  ).first()
  if not absensi:
    raise HTTPException(status_code=404, detail=MESSAGE_NO_CHECKIN_FOR_CHECKOUT)
  if absensi.check_out is not None:
    raise HTTPException(status_code=403, detail=MESSAGE_ALREADY_CHECKOUT)

  # 2. Baca bytes foto checkout dan ambil konfigurasi face recognition
  photo_bytes = await photo.read()
  config_rows = await KonfigurasiAplikasi.all().order_by("id_pengaturan").limit(1)
  config = config_rows[0] if config_rows else None
  face_auto_enabled = bool(getattr(config, "face_auto_approve_enabled", True)) if config else True
  face_threshold = float(getattr(config, "face_similarity_threshold", 0.60)) if config else 0.60

  # 3. Verifikasi wajah checkout dan tentukan status akhir absensi
  if face_auto_enabled:
    face_result = await verify_employee_face(
      id_karyawan=user["id_karyawan"],
      image_bytes=photo_bytes,
      threshold=face_threshold,
    )
    face_score_checkout = face_result["score"]
    face_status_checkout = face_result["status"]
    if face_result["is_matched"]:
      new_status_absen = absensi.status_absen
      new_approval_source = absensi.approval_source
    elif absensi.status_absen == "approved":
      # Jika sebelumnya approved namun wajah checkout tidak cocok, turunkan ke pending agar dicek admin
      new_status_absen = "pending"
      new_approval_source = "manual"
    else:
      # Jangan menimpa status rejected atau pending yang sudah ada sebelumnya
      new_status_absen = absensi.status_absen
      new_approval_source = absensi.approval_source
  else:
    face_score_checkout = None
    face_status_checkout = "disabled"
    new_status_absen = absensi.status_absen
    new_approval_source = absensi.approval_source

  # 4. Update data checkout ke database
  filename = f"{uuid.uuid4()}.jpg"
  file_location = os.path.join(FOTO_CHECKOUT, filename)
  os.makedirs(FOTO_CHECKOUT, exist_ok=True)

  async with in_transaction() as db:
    locked_absensi = await Absensi.filter(
      id_absensi=absensi.id_absensi,
      check_out__isnull=True,
    ).select_for_update().using_db(db).first()
    if not locked_absensi:
      raise HTTPException(status_code=403, detail=MESSAGE_ALREADY_CHECKOUT)

    await Absensi.filter(id_absensi=absensi.id_absensi).using_db(db).update(
      check_out=now,
      latitude_checkout=payload.latitude_checkout,
      longitude_checkout=payload.longitude_checkout,
      foto_checkout=filename,
      face_score_checkout=face_score_checkout,
      face_status_checkout=face_status_checkout,
      status_absen=new_status_absen,
      approval_source=new_approval_source,
    )

    # Jika ini absensi lembur libur, perbarui jam_selesai dan durasi_menit secara otomatis
    if getattr(absensi, "is_lembur_libur", False):
      lembur_libur_row = await PengajuanLembur.filter(
        karyawan_id=user["id_karyawan"],
        tanggal=now.date(),
        jenis_lembur="lembur_libur",
        status__in=["pending", "approved"],
      ).using_db(db).first()

      if lembur_libur_row:
        durasi_aktual = (
          max(0, int((now - absensi.check_in).total_seconds() // 60))
          if absensi.check_in
          else 0
        )
        await PengajuanLembur.filter(id_lembur=lembur_libur_row.id_lembur).using_db(db).update(
          id_absensi=absensi.id_absensi,
          jam_selesai=now.time(),
          durasi_menit=durasi_aktual,
        )

  data_karyawan_rows = await Karyawan.filter(id_karyawan=user["id_karyawan"]).limit(1).values(
    "id_karyawan", "nama_karyawan"
  )
  data_karyawan = data_karyawan_rows[0] if data_karyawan_rows else None

  if data_karyawan:
    await broadcast_json(
      absensi_connections,
      {
        "message": f"Absen checkout baru dari {data_karyawan['nama_karyawan']}",
        "status_absen": new_status_absen,
        "approval_source": new_approval_source,
        "data": serialize_data(data_karyawan),
      },
    )

  # 5. Simpan file foto checkout di background
  background_task.add_task(save_bytes_to_file, photo_bytes, file_location)
  logger_user.info(f"Karyawan: {user['nama_karyawan']} Mengajukan Presensi Check Out ({new_status_absen})")

  return {
    "status": STATUS_OK,
    "message": "Sukses Update Data Absensi",
    "status_absen": new_status_absen,
    "face_status": face_status_checkout,
    "face_score": face_score_checkout,
  }
