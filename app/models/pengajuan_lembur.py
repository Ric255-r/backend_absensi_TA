from tortoise import fields
from app.core.audit import AuditableModel


class PengajuanLembur(AuditableModel):
  id_lembur = fields.IntField(pk=True)
  id_karyawan = fields.CharField(max_length=20)
  karyawan = fields.ForeignKeyField(
    "models.Karyawan",
    related_name="lembur_list",
    source_field="id_karyawan",
    on_delete=fields.CASCADE,
  )
  id_absensi = fields.IntField(null=True)
  tanggal = fields.DateField()
  jenis_lembur = fields.CharField(max_length=20, default="lembur_biasa")
  jam_mulai = fields.TimeField(null=True)
  jam_selesai = fields.TimeField(null=True)
  durasi_menit = fields.IntField(default=0)
  keterangan = fields.TextField()
  foto_lampiran = fields.CharField(max_length=255, null=True)
  status = fields.CharField(max_length=20, default="pending")
  alasan_penolakan = fields.TextField(null=True)
  reviewed_by = fields.CharField(max_length=100, null=True)
  reviewed_at = fields.DatetimeField(null=True)
  created_at = fields.DatetimeField(auto_now_add=True)

  class Meta:
    table = "pengajuan_lembur"
