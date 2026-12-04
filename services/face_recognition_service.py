import asyncio
import json
import os
import threading

import cv2
import numpy as np

from app.models.karyawan_face_dataset import KaryawanFaceDataset

# Nama model InsightFace yang dipakai (default: buffalo_s yang ringan di CPU)
FACE_MODEL_NAME = os.getenv("INSIGHTFACE_MODEL_NAME", "buffalo_s")

# Cache model di memori agar tidak perlu load ulang setiap ada request absensi
_face_analyzer = None
_face_analyzer_lock = threading.Lock()


def get_face_analyzer():
  """Memuat model InsightFace sekali saja dan menyimpannya di memori."""
  global _face_analyzer
  if _face_analyzer is not None:
    return _face_analyzer

  with _face_analyzer_lock:
    if _face_analyzer is not None:
      return _face_analyzer

    from insightface.app import FaceAnalysis

    analyzer = FaceAnalysis(
      name=FACE_MODEL_NAME,
      providers=["CPUExecutionProvider"],
    )
    analyzer.prepare(ctx_id=-1, det_size=(640, 640))
    _face_analyzer = analyzer
    return _face_analyzer


def decode_image_from_bytes(image_bytes: bytes) -> np.ndarray:
  """Mengubah bytes file gambar menjadi array gambar OpenCV (BGR)."""
  if not image_bytes:
    raise ValueError("File gambar kosong")

  image_array = np.frombuffer(image_bytes, dtype=np.uint8)
  image_bgr = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
  if image_bgr is None:
    raise ValueError("Format gambar tidak valid atau rusak")

  return image_bgr


def extract_single_face_embedding(image_bytes: bytes) -> list[float]:
  """
  Mendeteksi wajah pada gambar dan mengekstrak vektor embedding-nya.
  Menolak gambar jika tidak ada wajah atau ada lebih dari 1 wajah.
  """
  # 1. Decode bytes menjadi gambar OpenCV
  image_bgr = decode_image_from_bytes(image_bytes)

  # 2. Jalankan deteksi wajah menggunakan InsightFace
  analyzer = get_face_analyzer()
  detected_faces = analyzer.get(image_bgr)

  # 3. Pastikan tepat ada 1 wajah di dalam foto
  if len(detected_faces) == 0:
    raise ValueError("Wajah tidak terdeteksi pada foto. Pastikan pencahayaan cukup.")

  if len(detected_faces) > 1:
    raise ValueError("Terdeteksi lebih dari satu wajah. Pastikan hanya wajah Anda di foto.")

  # 4. Ambil vektor embedding lalu ubah ke list Python agar mudah disimpan sebagai JSON string
  face = detected_faces[0]
  embedding_vector = face.normed_embedding
  if embedding_vector is None:
    embedding_vector = face.embedding

  return [float(value) for value in embedding_vector]


def calculate_cosine_similarity(
  embedding_a: list[float],
  embedding_b: list[float],
) -> float:
  """Menghitung tingkat kemiripan dua vektor wajah (0.0 sampai 1.0)."""
  vector_a = np.array(embedding_a, dtype=np.float32)
  vector_b = np.array(embedding_b, dtype=np.float32)

  norm_a = float(np.linalg.norm(vector_a))
  norm_b = float(np.linalg.norm(vector_b))
  if norm_a == 0.0 or norm_b == 0.0:
    return 0.0

  similarity = float(np.dot(vector_a, vector_b) / (norm_a * norm_b))
  return similarity


async def verify_employee_face(
  id_karyawan: str,
  image_bytes: bytes,
  threshold: float = 0.60,
) -> dict:
  """
  Mencocokkan foto absensi karyawan dengan dataset wajah yang sudah disetujui admin.
  Mengembalikan dict berisi status kecocokan, skor tertinggi, dan pesan.
  """
  # 1. Ambil dataset wajah milik karyawan yang sudah disetujui dan memakai model yang sama
  approved_datasets = await KaryawanFaceDataset.filter(
    karyawan_id=id_karyawan,
    status="approved",
    model_name=FACE_MODEL_NAME,
  ).all()

  if not approved_datasets:
    return {
      "is_matched": False,
      "score": None,
      "status": "no_dataset",
      "message": "Dataset wajah belum terdaftar atau belum disetujui admin",
    }

  # 2. Ekstrak embedding dari foto absensi di thread terpisah agar tidak memblokir event loop
  try:
    attendance_embedding = await asyncio.to_thread(extract_single_face_embedding, image_bytes)
  except ValueError as err:
    return {
      "is_matched": False,
      "score": None,
      "status": "no_face",
      "message": str(err),
    }

  # 3. Bandingkan foto absensi dengan seluruh foto dataset (3 foto) dan ambil skor tertinggi
  best_score = -1.0
  for dataset in approved_datasets:
    stored_embedding = json.loads(dataset.embedding)
    score = calculate_cosine_similarity(attendance_embedding, stored_embedding)
    if score > best_score:
      best_score = score

  rounded_score = round(best_score, 4)

  # 4. Tentukan apakah skor memenuhi threshold
  if best_score >= threshold:
    return {
      "is_matched": True,
      "score": rounded_score,
      "status": "matched",
      "message": "Wajah sesuai dengan dataset",
    }

  return {
    "is_matched": False,
    "score": rounded_score,
    "status": "mismatch",
    "message": "Wajah tidak sesuai dengan dataset",
  }
