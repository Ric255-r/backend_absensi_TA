from tortoise import fields
from app.core.audit import AuditableModel


class KonfigurasiAplikasi(AuditableModel):
  id_pengaturan = fields.IntField(pk=True)
  toleransi_terlambat = fields.IntField(default=0)
  maks_hari_cuti = fields.IntField(default=12)
  face_auto_approve_enabled = fields.BooleanField(default=True)
  face_similarity_threshold = fields.FloatField(default=0.60)
  min_durasi_lembur_menit = fields.IntField(default=30)

  class Meta:
    table = "konfigurasi_aplikasi"

