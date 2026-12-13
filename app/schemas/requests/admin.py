from typing import Literal

from pydantic import BaseModel, Field


class KaryawanCreateRequest(BaseModel):
  id_karyawan: str
  nama_karyawan: str
  email_karyawan: str | None = None
  nomor_hp: str | None = None
  tanggal_rekrut: str | None = None
  status: str = "aktif"
  id_departemen: int
  posisi: str | None = None


class AkunCreateRequest(BaseModel):
  username: str
  passwd: str
  roles: str = "karyawan"
  id_karyawan: str
  status: str = "aktif"


class DepartemenCreateRequest(BaseModel):
  nama_departemen: str


class KaryawanUpdateRequest(BaseModel):
  id_karyawan: str
  nama_karyawan: str
  email_karyawan: str | None = None
  nomor_hp: str | None = None
  tanggal_rekrut: str | None = None
  status: str
  id_departemen: int
  posisi: str | None = None


class AkunUpdateRequest(BaseModel):
  passwd: str
  roles: str
  id_karyawan: str
  status: bool


class KonfigurasiUpdateRequest(BaseModel):
  id_pengaturan: int
  toleransi_terlambat: int
  maks_hari_cuti: int
  face_auto_approve_enabled: bool = True
  face_similarity_threshold: float = Field(default=0.60, ge=0.30, le=0.95)
  min_durasi_lembur_menit: int = Field(default=30, ge=0, le=480)


class FaceDatasetReviewRequest(BaseModel):
  status: Literal["approved", "rejected"]
  alasan_penolakan: str | None = None


class LemburReviewRequest(BaseModel):
  status: Literal["approved", "rejected"]
  alasan_penolakan: str | None = None


class LemburAssignRequest(BaseModel):
  id_karyawan: str
  tanggal: str
  keterangan: str
  jam_mulai: str | None = None
  jam_selesai: str | None = None


class JadwalUpdateRequest(BaseModel):
  shift_mulai: str | None = None
  shift_selesai: str | None = None


class HariLiburCreateRequest(BaseModel):
  tanggal: str
  keterangan: str
  tipe: Literal["libur_nasional", "cuti_bersama"]


class HariLiburUpdateRequest(BaseModel):
  tanggal: str
  keterangan: str
  tipe: Literal["libur_nasional", "cuti_bersama"]


class UpdateStatusAbsensiRequest(BaseModel):
  status_absen: str | None = None
  alasan_penolakan: str | None = None
  id_karyawan: str | None = None
  id_absensi: int | None = None
  updated_bulk_data: list[dict] | None = None


class UpdatePengajuanRequest(BaseModel):
  id_pengajuan: int
  id_karyawan: str
  status: str
  tipe_pengajuan: str
  tanggal_mulai: str
  tanggal_akhir: str
  alasan_penolakan: str | None = None


class SubscriptionCreateRequest(BaseModel):
  plan_name: str = "default"
  start_at: str
  end_at: str
  notes: str | None = None


class SubscriptionExtendRequest(BaseModel):
  end_at: str
  notes: str | None = None


class SubscriptionExpireRequest(BaseModel):
  notes: str | None = None
