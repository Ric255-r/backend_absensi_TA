import asyncio
import json
import os
import uuid
from datetime import datetime

from fastapi import HTTPException, UploadFile
from fastapi_jwt import JwtAuthorizationCredentials
from tortoise.transactions import in_transaction

from app.core.audit import get_actor_payload, log_audit
from app.core.config import get_upload_dir
from app.models.karyawan import Karyawan
from app.models.karyawan_face_dataset import KaryawanFaceDataset
from services.face_recognition_service import (
  FACE_MODEL_NAME,
  calculate_cosine_similarity,
  extract_single_face_embedding,
)

FACE_DATASET_DIR = str(get_upload_dir("face_dataset"))
DEFAULT_POSE_LABELS = ["depan", "kiri", "kanan"]
REQUIRED_PHOTO_COUNT = 3
SAME_PERSON_REGISTRATION_THRESHOLD = 0.45


def _remove_face_files(datasets: list[KaryawanFaceDataset]) -> None:
  """Menghapus file foto dataset wajah dari folder storage."""
  for dataset in datasets:
    file_path = os.path.join(FACE_DATASET_DIR, os.path.basename(dataset.foto_path))
    if os.path.isfile(file_path):
      try:
        os.remove(file_path)
      except OSError:
        pass


async def get_employee_face_status(user: JwtAuthorizationCredentials) -> dict:
  """Mengambil status pendaftaran wajah karyawan untuk keperluan reminder di mobile."""
  id_karyawan = user["id_karyawan"]

  # 1. Ambil seluruh baris dataset milik karyawan
  datasets = (
    await KaryawanFaceDataset.filter(karyawan_id=id_karyawan).order_by("id_face").all()
  )

  # 2. Jika belum ada data sama sekali, beri tahu mobile untuk menampilkan reminder
  if not datasets:
    return {
      "status": "not_registered",
      "is_registered": False,
      "is_approved": False,
      "needs_reminder": True,
      "photo_count": 0,
      "alasan_penolakan": None,
      "photos": [],
    }

  # 3. Tentukan status keseluruhan berdasarkan status foto yang tersimpan
  statuses = {item.status for item in datasets}
  if "approved" in statuses:
    overall_status = "approved"
    is_approved = True
    needs_reminder = False
    alasan_penolakan = None
  elif "pending" in statuses:
    overall_status = "pending"
    is_approved = False
    needs_reminder = False
    alasan_penolakan = None
  else:
    overall_status = "rejected"
    is_approved = False
    needs_reminder = True
    alasan_penolakan = datasets[0].alasan_penolakan

  # 4. Susun daftar foto untuk ditampilkan ke user
  photos = [
    {
      "id_face": item.id_face,
      "pose_label": item.pose_label,
      "foto_path": item.foto_path,
      "status": item.status,
    }
    for item in datasets
  ]

  return {
    "status": overall_status,
    "is_registered": True,
    "is_approved": is_approved,
    "needs_reminder": needs_reminder,
    "photo_count": len(datasets),
    "alasan_penolakan": alasan_penolakan,
    "photos": photos,
  }


async def register_employee_face_dataset(
  photos: list[UploadFile],
  pose_labels: list[str] | None,
  user: JwtAuthorizationCredentials,
) -> dict:
  # print("SUBJECT:", user.subject)
  # print("ALL:", vars(user))  # menampilkan subject dan jti

  """
  Mendaftarkan 3 foto dataset wajah karyawan (depan, kiri, kanan).
  Setiap foto divalidasi mengandung tepat 1 wajah dan diekstrak embedding-nya.
  """
  id_karyawan = (
    user.get("id_karyawan") if isinstance(user, dict) else user["id_karyawan"]
  )
  if not id_karyawan:
    raise HTTPException(
      status_code=400,
      detail="Akun Anda tidak terhubung dengan data karyawan (id_karyawan kosong).",
    )

  karyawan = await Karyawan.filter(id_karyawan=id_karyawan).first()
  if not karyawan:
    raise HTTPException(
      status_code=404,
      detail="Data karyawan tidak ditemukan.",
    )

  # 1. Validasi jumlah foto wajib tepat 3
  if len(photos) != REQUIRED_PHOTO_COUNT:
    raise HTTPException(
      status_code=422,
      detail=f"Wajib mengunggah tepat {REQUIRED_PHOTO_COUNT} foto wajah (depan, kiri, kanan)",
    )

  # 2. Cek apakah karyawan sudah punya dataset yang disetujui atau sedang menunggu review
  existing_datasets = await KaryawanFaceDataset.filter(karyawan_id=id_karyawan).all()
  existing_statuses = {item.status for item in existing_datasets}

  if "approved" in existing_statuses:
    raise HTTPException(
      status_code=400,
      detail="Dataset wajah sudah disetujui. Hubungi admin jika ingin reset dataset.",
    )

  if "pending" in existing_statuses:
    raise HTTPException(
      status_code=400,
      detail="Dataset wajah Anda sedang menunggu persetujuan admin.",
    )

  # 3. Siapkan label pose untuk masing-masing foto
  labels = (
    pose_labels
    if pose_labels and len(pose_labels) == REQUIRED_PHOTO_COUNT
    else DEFAULT_POSE_LABELS
  )

  # 4. Ekstrak embedding untuk ketiga foto sebelum menulis file dan database
  prepared_items: list[dict] = []
  for index, photo in enumerate(photos):
    pose_label = labels[index]
    image_bytes = await photo.read()

    try:
      embedding = await asyncio.to_thread(extract_single_face_embedding, image_bytes)
    except ValueError as err:
      raise HTTPException(
        status_code=422,
        detail=f"Foto ke-{index + 1} ({pose_label}): {err}",
      ) from err

    filename = f"{id_karyawan}_{pose_label}_{uuid.uuid4().hex[:10]}.jpg"
    prepared_items.append(
      {
        "pose_label": pose_label,
        "filename": filename,
        "image_bytes": image_bytes,
        "embedding": embedding,
        "embedding_json": json.dumps(embedding),
      }
    )

  # 4b. Pastikan foto ke-2 dan ke-3 adalah wajah orang yang sama dengan foto ke-1 (depan)
  reference_embedding = prepared_items[0]["embedding"]
  for index in range(1, len(prepared_items)):
    item = prepared_items[index]
    similarity = calculate_cosine_similarity(reference_embedding, item["embedding"])
    if similarity < SAME_PERSON_REGISTRATION_THRESHOLD:
      raise HTTPException(
        status_code=422,
        detail=(
          f"Foto ke-{index + 1} ({item['pose_label']}) tidak cocok dengan foto pertama "
          "(depan). Pastikan ketiga foto adalah wajah orang yang sama."
        ),
      )

  # 5. Kunci baris karyawan, re-cek status, lalu tulis file & DB secara aman dari race condition
  async with in_transaction() as db:
    await (
      Karyawan.filter(id_karyawan=id_karyawan).select_for_update().using_db(db).first()
    )
    latest_datasets = (
      await KaryawanFaceDataset.filter(karyawan_id=id_karyawan).using_db(db).all()
    )
    latest_statuses = {item.status for item in latest_datasets}
    if "approved" in latest_statuses:
      raise HTTPException(
        status_code=400,
        detail="Dataset wajah sudah disetujui. Hubungi admin jika ingin reset dataset.",
      )
    if "pending" in latest_statuses:
      raise HTTPException(
        status_code=400,
        detail="Dataset wajah Anda sedang menunggu persetujuan admin.",
      )

    os.makedirs(FACE_DATASET_DIR, exist_ok=True)
    for item in prepared_items:
      dest_path = os.path.join(FACE_DATASET_DIR, item["filename"])
      with open(dest_path, "wb") as file_obj:
        file_obj.write(item["image_bytes"])

    _remove_face_files(latest_datasets)

    if latest_datasets:
      await KaryawanFaceDataset.filter(karyawan_id=id_karyawan).using_db(db).delete()

    for item in prepared_items:
      await KaryawanFaceDataset.create(
        karyawan_id=id_karyawan,
        foto_path=item["filename"],
        pose_label=item["pose_label"],
        embedding=item["embedding_json"],
        model_name=FACE_MODEL_NAME,
        status="pending",
        using_db=db,
      )

  return {
    "status": "ok",
    "message": "Berhasil mendaftarkan 3 foto wajah. Menunggu persetujuan admin.",
  }


async def get_all_face_datasets_for_admin(
  status_filter: str | None = None,
) -> list[dict]:
  """Mengambil daftar dataset wajah seluruh karyawan untuk halaman review admin."""
  query = KaryawanFaceDataset.all()
  if status_filter:
    query = query.filter(status=status_filter)

  rows = await query.order_by("-created_at", "id_face").values(
    "id_face",
    "karyawan_id",
    "foto_path",
    "pose_label",
    "model_name",
    "status",
    "alasan_penolakan",
    "reviewed_by",
    "reviewed_at",
    "created_at",
    "karyawan__nama_karyawan",
    "karyawan__departemen__nama_departemen",
  )

  grouped: dict[str, dict] = {}
  for row in rows:
    id_karyawan = row["karyawan_id"]
    if id_karyawan not in grouped:
      grouped[id_karyawan] = {
        "id_karyawan": id_karyawan,
        "nama_karyawan": row["karyawan__nama_karyawan"],
        "nama_departemen": row["karyawan__departemen__nama_departemen"],
        "status": row["status"],
        "alasan_penolakan": row["alasan_penolakan"],
        "reviewed_by": row["reviewed_by"],
        "reviewed_at": row["reviewed_at"],
        "created_at": row["created_at"],
        "photos": [],
      }

    grouped[id_karyawan]["photos"].append(
      {
        "id_face": row["id_face"],
        "pose_label": row["pose_label"],
        "foto_path": row["foto_path"],
        "status": row["status"],
      }
    )

  return list(grouped.values())


async def review_employee_face_dataset(
  id_karyawan: str,
  status: str,
  alasan_penolakan: str | None,
  actor: JwtAuthorizationCredentials | dict | None = None,
) -> dict:
  """Menyetujui (approve) atau menolak (reject) dataset wajah milik seorang karyawan."""
  # 1. Validasi status dan alasan penolakan
  if status not in ("approved", "rejected"):
    raise HTTPException(
      status_code=400, detail="Status harus 'approved' atau 'rejected'"
    )

  if status == "rejected" and not (alasan_penolakan or "").strip():
    raise HTTPException(
      status_code=400,
      detail="Alasan penolakan wajib diisi jika menolak dataset wajah",
    )

  # 2. Pastikan dataset wajah karyawan tersedia
  datasets = await KaryawanFaceDataset.filter(karyawan_id=id_karyawan).all()
  if not datasets:
    raise HTTPException(
      status_code=404, detail="Dataset wajah karyawan tidak ditemukan"
    )

  # 3. Update status seluruh foto dataset karyawan dalam satu transaksi
  actor_payload = get_actor_payload(actor)
  reviewer_username = actor_payload.get("username")
  now = datetime.now()
  clean_reason = (
    alasan_penolakan.strip() if status == "rejected" and alasan_penolakan else None
  )

  async with in_transaction() as db:
    await (
      KaryawanFaceDataset.filter(karyawan_id=id_karyawan)
      .using_db(db)
      .update(
        status=status,
        alasan_penolakan=clean_reason,
        reviewed_by=reviewer_username,
        reviewed_at=now,
      )
    )

  # 4. Catat ke audit log admin
  await log_audit(
    actor=actor,
    action="approve" if status == "approved" else "reject",
    table_name="karyawan_face_dataset",
    record_id=id_karyawan,
    after_data={
      "id_karyawan": id_karyawan,
      "status": status,
      "alasan_penolakan": clean_reason,
    },
  )

  return {
    "status": "ok",
    "message": f"Dataset wajah karyawan {id_karyawan} berhasil di-{status}",
  }


async def delete_employee_face_dataset(
  id_karyawan: str,
  actor: JwtAuthorizationCredentials | dict | None = None,
) -> dict:
  """Mereset/menghapus dataset wajah karyawan agar karyawan dapat mendaftar ulang."""
  # 1. Ambil dataset milik karyawan
  datasets = await KaryawanFaceDataset.filter(karyawan_id=id_karyawan).all()
  if not datasets:
    raise HTTPException(
      status_code=404, detail="Dataset wajah karyawan tidak ditemukan"
    )

  # 2. Hapus file fisik dan baris database
  _remove_face_files(datasets)
  await KaryawanFaceDataset.filter(karyawan_id=id_karyawan).delete()

  # 3. Catat ke audit log admin
  await log_audit(
    actor=actor,
    action="delete",
    table_name="karyawan_face_dataset",
    record_id=id_karyawan,
    before_data={"id_karyawan": id_karyawan, "photo_count": len(datasets)},
  )

  return {
    "status": "ok",
    "message": f"Dataset wajah karyawan {id_karyawan} berhasil direset",
  }
