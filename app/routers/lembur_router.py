import os
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi_jwt import JwtAuthorizationCredentials

from app.controllers import lembur_controller
from app.dependencies import require_active_subscription

router = APIRouter(prefix="/lembur", tags=["Pengajuan Lembur"])


@router.get("/foto/{filename}")
def get_foto_lembur(filename: str):
  safe_filename = os.path.basename(filename)
  if safe_filename != filename:
    raise HTTPException(status_code=400, detail="Nama file tidak valid")

  img_path = os.path.join(lembur_controller.FOTO_LEMBUR_DIR, safe_filename)
  if not os.path.isfile(img_path):
    raise HTTPException(status_code=404, detail="File lampiran lembur tidak ditemukan")

  return FileResponse(img_path, media_type="image/jpeg")


@router.get("/")
async def get_my_lembur(
  month: Optional[str] = Query(None),
  year: Optional[str] = Query(None),
  jenis_lembur: Optional[str] = Query(None),
  user: JwtAuthorizationCredentials = Depends(require_active_subscription),
):
  try:
    return await lembur_controller.get_employee_lembur_list(
      user=user,
      month=month,
      year=year,
      jenis_lembur=jenis_lembur,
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


@router.post("/store")
async def store_my_lembur(
  request: Request,
  background_tasks: BackgroundTasks,
  user: JwtAuthorizationCredentials = Depends(require_active_subscription),
):
  try:
    form = await request.form()
    return await lembur_controller.store_employee_lembur(
      form_data=dict(form),
      background_tasks=background_tasks,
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
