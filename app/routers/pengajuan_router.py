import os
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi_jwt import JwtAuthorizationCredentials

from app.controllers import pengajuan_controller
from app.dependencies import require_active_subscription

router = APIRouter(prefix="/absen_tidakhadir", tags=["Pengajuan Tidak Hadir"])


@router.get("/foto_tidakhadir/{filename}")
def get_foto_tidakhadir(filename: str):
  safe_filename = os.path.basename(filename)
  if safe_filename != filename:
    raise HTTPException(status_code=400, detail="Nama file tidak valid")

  primary_path = os.path.join(pengajuan_controller.FOTO_TIDAK_HADIR, safe_filename)
  if os.path.isfile(primary_path):
    return FileResponse(primary_path, media_type="image/png")

  legacy_path = os.path.join(pengajuan_controller.LEGACY_FOTO_TIDAK_HADIR, safe_filename)
  if os.path.isfile(legacy_path):
    return FileResponse(legacy_path, media_type="image/png")

  raise HTTPException(status_code=404, detail="File lampiran tidak ditemukan")


@router.get("/")
async def get_my_pengajuan(
  month: Optional[str] = Query(None),
  year: Optional[str] = Query(None),
  user: JwtAuthorizationCredentials = Depends(require_active_subscription),
):
  try:
    return await pengajuan_controller.get_pengajuan_list(
      user=user,
      month=month,
      year=year,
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


@router.post("/store_data")
async def store_pengajuan(
  request: Request,
  background_tasks: BackgroundTasks,
  user: JwtAuthorizationCredentials = Depends(require_active_subscription),
):
  try:
    form = await request.form()
    return await pengajuan_controller.store_pengajuan_tidakhadir(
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


@router.get("/summary_cuti")
async def get_summary_cuti(
  user: JwtAuthorizationCredentials = Depends(require_active_subscription),
):
  try:
    summary = await pengajuan_controller.get_cuti_summary_for_employee(
      id_karyawan=user["id_karyawan"],
      tahan_pending=True,
    )
    return {"status": "success", "data": summary}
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
