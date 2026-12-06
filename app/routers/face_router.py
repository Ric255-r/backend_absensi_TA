import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi_jwt import JwtAuthorizationCredentials

from app.controllers import face_controller
from app.dependencies import require_active_subscription

router = APIRouter(prefix="/face", tags=["Face Recognition"])


@router.get("/status")
async def get_my_face_status(
  user: JwtAuthorizationCredentials = Depends(require_active_subscription),
):
  try:
    return await face_controller.get_employee_face_status(user=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(
      content={"status": "error", "message": f"Koneksi Error {str(e)}"},
      status_code=500,
    )


@router.post("/register")
async def register_my_face_dataset(
  request: Request,
  photos: list[UploadFile] = File(...),
  user: JwtAuthorizationCredentials = Depends(require_active_subscription),
):
  try:
    form = await request.form()
    raw_labels = [
      str(item) for item in form.getlist("pose_labels") if str(item).strip()
    ]
    pose_labels = raw_labels if raw_labels else None

    return await face_controller.register_employee_face_dataset(
      photos=photos,
      pose_labels=pose_labels,
      user=user,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(
      content={"status": "error", "message": f"Koneksi Error {str(e)}"},
      status_code=500,
    )


@router.get("/foto/{filename}")
def get_face_dataset_photo(filename: str):
  safe_filename = os.path.basename(filename)
  if safe_filename != filename:
    raise HTTPException(status_code=400, detail="Nama file tidak valid")

  img_path = os.path.join(face_controller.FACE_DATASET_DIR, safe_filename)
  if not os.path.isfile(img_path):
    raise HTTPException(status_code=404, detail="File foto dataset tidak ditemukan")

  return FileResponse(img_path, media_type="image/jpeg")
