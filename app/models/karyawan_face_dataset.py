from tortoise import fields
from app.core.audit import AuditableModel


class KaryawanFaceDataset(AuditableModel):
  id_face = fields.IntField(pk=True)
  id_karyawan = fields.CharField(max_length=20)
  karyawan = fields.ForeignKeyField(
    "models.Karyawan",
    related_name="face_datasets",
    source_field="id_karyawan",
    on_delete=fields.CASCADE,
  )
  foto_path = fields.CharField(max_length=255)
  pose_label = fields.CharField(max_length=30)
  embedding = fields.TextField()
  model_name = fields.CharField(max_length=50, default="buffalo_s")
  status = fields.CharField(max_length=20, default="pending")
  alasan_penolakan = fields.CharField(max_length=255, null=True)
  reviewed_by = fields.CharField(max_length=100, null=True)
  reviewed_at = fields.DatetimeField(null=True)
  created_at = fields.DatetimeField(auto_now_add=True)

  class Meta:
    table = "karyawan_face_dataset"
