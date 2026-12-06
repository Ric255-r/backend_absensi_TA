import json
import os
import uuid
from datetime import date, datetime, time, timedelta

from fastapi import BackgroundTasks, HTTPException
from fastapi_jwt import JwtAuthorizationCredentials
from starlette.datastructures import UploadFile
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.core.config import BASE_DIR, get_upload_dir
from app.models import (
  Absensi,
  HariLibur,
  Karyawan,
  KonfigurasiAplikasi,
  PengajuanAbsen,
)
from app.realtime.absensi_ws import absensi_connections, broadcast_json

FOTO_TIDAK_HADIR = str(get_upload_dir("attendance", "tidak_hadir"))
LEGACY_FOTO_TIDAK_HADIR = str(BASE_DIR / "api_legacy" / "images" / "tidak_hadir")
TIPE_CUTI = ("liburan", "cuti")
PENGAJUAN_TIDAKHADIR = ("liburan", "cuti", "cuti_bersama", "sakit", "izin")


def _save_bytes_to_file(file_bytes: bytes, dest_path: str) -> None:
  os.makedirs(os.path.dirname(dest_path), exist_ok=True)
  with open(dest_path, "wb") as file_obj:
    file_obj.write(file_bytes)


def _count_working_days(
  start_date: date,
  end_date: date,
  holiday_dates: set[date],
) -> int:
  """Menghitung jumlah hari kerja (tidak termasuk Minggu dan hari libur)."""
  if end_date < start_date:
    return 0

  total_days = 0
  current = start_date
  while current <= end_date:
    if current.weekday() != 6 and current not in holiday_dates:
      total_days += 1
    current += timedelta(days=1)
  return total_days


async def get_pengajuan_list(
  user: JwtAuthorizationCredentials,
  month: str | None = None,
  year: str | None = None,
) -> list[dict]:
  """Mengambil riwayat pengajuan ketidakhadiran karyawan yang sedang login."""
  id_karyawan = user["id_karyawan"]

  # 1. Jika tanpa filter bulan & tahun, kembalikan seluruh pengajuan karyawan
  if not month and not year:
    rows = (
      await PengajuanAbsen.filter(karyawan_id=id_karyawan)
      .order_by("-tanggal_mulai")
      .values()
    )
    for row in rows:
      if isinstance(row.get("tanggal_mulai"), (date, datetime)):
        row["tanggal_mulai"] = row["tanggal_mulai"].isoformat()
      if isinstance(row.get("tanggal_akhir"), (date, datetime)):
        row["tanggal_akhir"] = row["tanggal_akhir"].isoformat()
    return rows

  # 2. Jika ada filter bulan & tahun, kembalikan format yang sesuai kalender/list mobile
  month_int = int(month) if month else date.today().month
  year_int = int(year) if year else date.today().year

  rows = (
    await PengajuanAbsen.filter(
      karyawan_id=id_karyawan,
      tipe_pengajuan__in=list(PENGAJUAN_TIDAKHADIR),
    )
    .filter(
      (Q(tanggal_mulai__month=month_int) & Q(tanggal_mulai__year=year_int))
      | (Q(tanggal_akhir__month=month_int) & Q(tanggal_akhir__year=year_int))
    )
    .order_by("-tanggal_mulai")
    .values(
      "tipe_pengajuan",
      "tanggal_mulai",
      "tanggal_akhir",
      "status",
      "foto_lampiran",
      "keterangan",
      "alasan_penolakan",
    )
  )

  result: list[dict] = []
  for item in rows:
    tgl_start = item["tanggal_mulai"]
    tgl_end = item["tanggal_akhir"]
    result.append(
      {
        "tipe": item["tipe_pengajuan"],
        "tgl_start": tgl_start.isoformat() if isinstance(tgl_start, (date, datetime)) else tgl_start,
        "tgl_end": tgl_end.isoformat() if isinstance(tgl_end, (date, datetime)) else tgl_end,
        "status": item["status"],
        "foto_lampiran": item["foto_lampiran"],
        "keterangan": item["keterangan"],
        "alasan_penolakan": item["alasan_penolakan"],
      }
    )
  return result


async def get_cuti_summary_for_employee(
  id_karyawan: str,
  tahan_pending: bool = True,
  year: int | None = None,
) -> dict:
  """Menghitung kuota cuti tahun tertentu (mengecualikan hari Minggu & hari libur)."""
  tahun_ini = year or date.today().year
  start_tahun_ini = date(tahun_ini, 1, 1)
  end_tahun_ini = date(tahun_ini, 12, 31)

  # 1. Ambil konfigurasi maksimal hari cuti
  config_rows = await KonfigurasiAplikasi.all().order_by("id_pengaturan").limit(1)
  config = config_rows[0] if config_rows else None
  maks_hari_cuti = config.maks_hari_cuti if config else 12

  # 2. Ambil daftar hari libur & cuti bersama di tahun berjalan
  holiday_rows = await HariLibur.filter(
    tanggal__gte=start_tahun_ini,
    tanggal__lte=end_tahun_ini,
  ).values("tanggal", "tipe")
  holiday_dates = {row["tanggal"] for row in holiday_rows}
  potongan_cuti_bersama = sum(
    1
    for row in holiday_rows
    if row["tipe"] == "cuti_bersama" and row["tanggal"].weekday() != 6
  )
  jatah_awal = maks_hari_cuti
  kuota_efektif = max(0, jatah_awal - potongan_cuti_bersama)

  # 3. Ambil semua pengajuan cuti yang approved/pending dan tumpang tindih dengan tahun ini
  pengajuan_rows = await PengajuanAbsen.filter(
    karyawan_id=id_karyawan,
    status__in=["approved", "pending"],
    tipe_pengajuan__in=list(TIPE_CUTI),
    tanggal_mulai__lte=end_tahun_ini,
    tanggal_akhir__gte=start_tahun_ini,
  ).values("status", "tanggal_mulai", "tanggal_akhir")

  # 4. Hitung jumlah hari kerja yang terpakai
  hari_approved = 0
  hari_pending = 0
  for item in pengajuan_rows:
    overlap_start = max(item["tanggal_mulai"], start_tahun_ini)
    overlap_end = min(item["tanggal_akhir"], end_tahun_ini)
    jumlah_hari = _count_working_days(overlap_start, overlap_end, holiday_dates)

    if item["status"] == "approved":
      hari_approved += jumlah_hari
    elif item["status"] == "pending":
      hari_pending += jumlah_hari

  sisa_tanpa_pending = max(0, kuota_efektif - hari_approved)
  total_terpakai = hari_approved + (hari_pending if tahan_pending else 0)
  sisa_dengan_pending = max(0, kuota_efektif - total_terpakai)

  return {
    "maks_hari_cuti": maks_hari_cuti,
    "jatah_awal": jatah_awal,
    "potongan_cuti_bersama": potongan_cuti_bersama,
    "kuota_efektif": kuota_efektif,
    "hari_approved": hari_approved,
    "hari_pending": hari_pending,
    "sisa_tanpa_pending": sisa_tanpa_pending,
    "sisa_dengan_pending": sisa_dengan_pending,
  }


async def store_pengajuan_tidakhadir(
  form_data: dict,
  background_tasks: BackgroundTasks,
  user: JwtAuthorizationCredentials,
) -> dict:
  """Menyimpan pengajuan cuti/izin/sakit karyawan dengan validasi kuota & override absensi."""
  id_karyawan = user["id_karyawan"]

  # 1. Validasi field dasar wajib
  tipe_pengajuan = (form_data.get("tipe_pengajuan") or "").strip().lower()
  if not tipe_pengajuan:
    raise HTTPException(status_code=400, detail="tipe_pengajuan wajib diisi")
  if tipe_pengajuan not in {"sakit", "izin", "cuti"}:
    raise HTTPException(
      status_code=400,
      detail="tipe_pengajuan tidak valid. Gunakan: sakit, izin, atau cuti.",
    )

  tanggal_mulai_str = str(form_data.get("tanggal_mulai") or "").strip()
  tanggal_akhir_str = str(form_data.get("tanggal_akhir") or "").strip()
  if not tanggal_mulai_str or not tanggal_akhir_str:
    raise HTTPException(status_code=400, detail="tanggal_mulai dan tanggal_akhir wajib diisi")

  try:
    tanggal_mulai = date.fromisoformat(tanggal_mulai_str)
    tanggal_akhir = date.fromisoformat(tanggal_akhir_str)
  except ValueError as exc:
    raise HTTPException(status_code=400, detail="Format tanggal harus YYYY-MM-DD") from exc

  if tanggal_akhir < tanggal_mulai:
    raise HTTPException(
      status_code=400,
      detail="Tanggal akhir tidak boleh sebelum tanggal mulai.",
    )

  # 2. Validasi kuota cuti tahunan untuk seluruh tahun pada rentang pengajuan
  if tipe_pengajuan in TIPE_CUTI:
    for target_year in range(tanggal_mulai.year, tanggal_akhir.year + 1):
      start_tahun = date(target_year, 1, 1)
      end_tahun = date(target_year, 12, 31)
      overlap_start = max(tanggal_mulai, start_tahun)
      overlap_end = min(tanggal_akhir, end_tahun)

      holiday_rows = await HariLibur.filter(
        tanggal__gte=overlap_start,
        tanggal__lte=overlap_end,
      ).values_list("tanggal", flat=True)
      hari_diajukan = _count_working_days(overlap_start, overlap_end, set(holiday_rows))

      if hari_diajukan > 0:
        ringkasan = await get_cuti_summary_for_employee(
          id_karyawan,
          tahan_pending=True,
          year=target_year,
        )
        sisa_kuota = ringkasan["sisa_dengan_pending"]
        if hari_diajukan > sisa_kuota:
          raise HTTPException(
            status_code=400,
            detail=(
              f"Pengajuan {hari_diajukan} hari pada tahun {target_year} "
              f"melebihi sisa kuota {sisa_kuota} hari."
            ),
          )

  # 3. Cek apakah karyawan sudah check-in hari ini saat hari ini masuk rentang pengajuan
  today = date.today()
  day_start = datetime.combine(today, time.min)
  day_end = day_start + timedelta(days=1)

  existing_absen_today = None
  if tanggal_mulai <= today <= tanggal_akhir:
    existing_absen_today = await Absensi.filter(
      karyawan_id=id_karyawan,
      tanggal_absen__gte=day_start,
      tanggal_absen__lt=day_end,
    ).first()

  is_confirmed_raw = form_data.get("is_confirmed")
  is_confirmed = str(is_confirmed_raw).strip().lower() in ("true", "1", "yes")

  if existing_absen_today and not is_confirmed:
    raise HTTPException(
      status_code=400,
      detail="Anda sudah melakukan absen hari ini, Anda Yakin ingin Mengoverride?",
    )

  # 4. Siapkan foto lampiran jika ada
  foto_lampiran = form_data.get("foto_lampiran")
  filename = ""
  if isinstance(foto_lampiran, UploadFile):
    photo_bytes = await foto_lampiran.read()
    if photo_bytes:
      filename = f"{uuid.uuid4()}.png"
      dest_path = os.path.join(FOTO_TIDAK_HADIR, filename)
      background_tasks.add_task(_save_bytes_to_file, photo_bytes, dest_path)

  keterangan = str(form_data.get("keterangan") or "")

  # 5. Tolak jika bertumpukan dengan pengajuan approved/pending, lalu simpan pengajuan baru
  async with in_transaction() as db:
    overlapping_pengajuan = await PengajuanAbsen.filter(
      karyawan_id=id_karyawan,
      status__in=["approved", "pending"],
      tanggal_mulai__lte=tanggal_akhir,
      tanggal_akhir__gte=tanggal_mulai,
    ).select_for_update().using_db(db).first()

    if overlapping_pengajuan:
      raise HTTPException(
        status_code=409,
        detail=(
          f"Sudah ada pengajuan ({overlapping_pengajuan.status}) pada rentang "
          f"{overlapping_pengajuan.tanggal_mulai.isoformat()} s/d "
          f"{overlapping_pengajuan.tanggal_akhir.isoformat()}."
        ),
      )

    if existing_absen_today and is_confirmed:
      await Absensi.filter(id_absensi=existing_absen_today.id_absensi).using_db(db).update(
        pengajuan=tipe_pengajuan,
        status_absen="pending",
        approval_source="manual",
      )

    created = await PengajuanAbsen.create(
      karyawan_id=id_karyawan,
      tipe_pengajuan=tipe_pengajuan,
      tanggal_mulai=tanggal_mulai,
      tanggal_akhir=tanggal_akhir,
      foto_lampiran=filename,
      keterangan=keterangan,
      status="pending",
      using_db=db,
    )
    pengajuan_id = created.id_pengajuan
    saved_lampiran = filename

  # 6. Kirim notifikasi WebSocket ke dashboard admin
  karyawan_row = await Karyawan.filter(id_karyawan=id_karyawan).limit(1).values("nama_karyawan")
  nama_karyawan = karyawan_row[0]["nama_karyawan"] if karyawan_row else id_karyawan

  ws_payload = json.dumps(
    {
      "event": "pengajuan_created",
      "message": f"{nama_karyawan} membuat pengajuan {tipe_pengajuan}",
      "effective_date": tanggal_mulai.isoformat(),
      "payload": {
        "id_pengajuan": pengajuan_id,
        "nama_karyawan": nama_karyawan,
        "tipe_pengajuan": tipe_pengajuan,
        "tanggal_mulai": tanggal_mulai.isoformat(),
        "tanggal_akhir": tanggal_akhir.isoformat(),
        "lampiran": saved_lampiran,
        "keterangan": keterangan,
        "status": "pending",
      },
    }
  )
  await broadcast_json(absensi_connections, ws_payload)

  return {"Sukses": "Pengajuan di Minta"}
