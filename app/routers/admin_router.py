from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi_jwt import JwtAuthorizationCredentials

from app.controllers import admin_controller, face_controller, lembur_controller
from app.core.audit import enable_audit, set_audit_actor
from app.core.roles import ADMIN_ROLES, normalize_role
from app.dependencies import require_active_admin_subscription
from app.schemas.requests.admin import (
  AkunCreateRequest,
  AkunUpdateRequest,
  DepartemenCreateRequest,
  FaceDatasetReviewRequest,
  HariLiburCreateRequest,
  HariLiburUpdateRequest,
  JadwalUpdateRequest,
  KaryawanCreateRequest,
  KaryawanUpdateRequest,
  KonfigurasiUpdateRequest,
  LemburAssignRequest,
  LemburReviewRequest,
  UpdatePengajuanRequest,
  UpdateStatusAbsensiRequest,
)
from app.schemas.responses import (
  APIMessage,
  AkunItemResponse,
  DataDashboardResponse,
  DepartemenItemResponse,
  HariLiburResponse,
  JadwalItemResponse,
  KaryawanItemResponse,
  KonfigurasiItemResponse,
  PengajuanItemResponse,
)
from app.schemas.responses.admin import (
  DashboardAbsensiItemResponse,
  JadwalMingguanKaryawanItemResponse,
)


async def verify_jwt_admin(
  user: JwtAuthorizationCredentials = Depends(require_active_admin_subscription),
):
  payload = user.subject if hasattr(user, "subject") else user
  if normalize_role(payload.get("roles")) not in ADMIN_ROLES:
    raise HTTPException(status_code=403, detail="Akses admin dibatasi")

  enable_audit(True)
  set_audit_actor(user)
  return user


router = APIRouter(
  prefix="/admin",
  tags=["Admin"],
  dependencies=[Depends(verify_jwt_admin)],
)


@router.post("/regis_karyawan", response_model=APIMessage)
async def regis_karyawan(payload: KaryawanCreateRequest):
  try:
    return await admin_controller.regis_karyawan(payload)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(
      content={"status": "error", "message": str(e)},
      status_code=500,
    )


@router.post("/regis_akun", response_model=APIMessage)
async def regis_akun(payload: AkunCreateRequest):
  try:
    return await admin_controller.regis_akun(payload)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(
      content={"status": "error", "message": str(e)},
      status_code=500,
    )


@router.post("/regis_departemen", response_model=APIMessage)
async def regis_departemen(payload: DepartemenCreateRequest):
  try:
    return await admin_controller.regis_departemen(payload)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(
      content={"status": "error", "message": str(e)},
      status_code=500,
    )


@router.post("/hari_libur", response_model=APIMessage)
async def regis_hari_libur(payload: HariLiburCreateRequest):
  try:
    return await admin_controller.regis_hari_libur(payload)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_absensi", response_model=list[DashboardAbsensiItemResponse])
async def get_absensi(
  tanggal_absen: str | None = Query(None),
  tgl: str | None = Query(None),
):
  try:
    return await admin_controller.get_absensi(tanggal_absen or tgl)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get(
  "/get_karyawan",
  response_model=KaryawanItemResponse | list[KaryawanItemResponse] | None,
)
async def get_karyawan(id_karyawan: str | None = Query(None)):
  try:
    return await admin_controller.get_karyawan(id_karyawan=id_karyawan)
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_akun", response_model=list[AkunItemResponse])
async def get_akun():
  try:
    return await admin_controller.get_akun()
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_exists_akun", response_model=list[AkunItemResponse])
async def get_exists_akun(username: str):
  try:
    return await admin_controller.get_akun(username=username)
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_departemen", response_model=list[DepartemenItemResponse])
async def get_departemen():
  try:
    return await admin_controller.get_departemen()
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_jadwal", response_model=list[JadwalItemResponse])
async def get_jadwal():
  try:
    return await admin_controller.get_jadwal()
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get(
  "/get_jadwal_karyawan",
  response_model=list[JadwalMingguanKaryawanItemResponse],
)
async def get_jadwal_karyawan(id_karyawan: str):
  try:
    return await admin_controller.get_jadwal_karyawan(id_karyawan=id_karyawan)
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_konfigurasi", response_model=KonfigurasiItemResponse | None)
async def get_konfigurasi():
  try:
    return await admin_controller.get_konfigurasi()
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_data_dashboard", response_model=DataDashboardResponse)
async def get_data_dashboard(tgl: str | None = Query(None)):
  try:
    return await admin_controller.get_data_dashboard(tgl=tgl)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_analytics")
async def get_analytics(
  start_date: str | None = Query(None),
  end_date: str | None = Query(None),
):
  try:
    return await admin_controller.get_analytics(
      start_date=start_date,
      end_date=end_date,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/analytics/employee/{id_karyawan}")
async def get_employee_attendance_analytics(
  id_karyawan: str,
  start_date: str | None = Query(None),
  end_date: str | None = Query(None),
):
  try:
    return await admin_controller.get_employee_attendance_analytics(
      id_karyawan=id_karyawan,
      start_date=start_date,
      end_date=end_date,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/audit-logs")
async def get_audit_logs(
  actor: str | None = Query(None),
  action: str | None = Query(None),
  table_name: str | None = Query(None),
  start_date: str | None = Query(None),
  end_date: str | None = Query(None),
  page: int = Query(1, ge=1),
  per_page: int = Query(25, ge=1, le=100),
):
  try:
    return await admin_controller.get_audit_logs(
      actor=actor,
      action=action,
      table_name=table_name,
      start_date=start_date,
      end_date=end_date,
      page=page,
      per_page=per_page,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/audit-logs/export")
async def export_audit_logs(
  actor: str | None = Query(None),
  action: str | None = Query(None),
  table_name: str | None = Query(None),
  start_date: str | None = Query(None),
  end_date: str | None = Query(None),
):
  try:
    return await admin_controller.export_audit_logs_csv(
      actor=actor,
      action=action,
      table_name=table_name,
      start_date=start_date,
      end_date=end_date,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/get_pengajuan", response_model=list[PengajuanItemResponse])
async def get_pengajuan(tgl: str | None = Query(None)):
  try:
    return await admin_controller.get_pengajuan(tgl=tgl)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/hari_libur", response_model=list[HariLiburResponse])
async def get_hari_libur():
  try:
    return await admin_controller.get_hari_libur()
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/export_excel")
async def export_excel(
  start_date: str | None = Query(None),
  end_date: str | None = Query(None),
):
  try:
    return await admin_controller.export_excel(start_date=start_date, end_date=end_date)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/update_karyawan", response_model=APIMessage)
async def update_karyawan(
  payload: KaryawanUpdateRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.update_karyawan(payload, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/update_akun", response_model=APIMessage)
async def update_akun(
  username: str,
  payload: AkunUpdateRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.update_akun(username, payload, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/update_konfigurasi", response_model=APIMessage)
async def update_konfigurasi(
  payload: KonfigurasiUpdateRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.update_konfigurasi(payload, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/update_jadwal/{id_jadwal}", response_model=APIMessage)
async def update_jadwal(
  id_jadwal: int,
  payload: JadwalUpdateRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.update_jadwal(id_jadwal, payload, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/hari_libur/{id_libur}", response_model=APIMessage)
async def update_hari_libur(
  id_libur: int,
  payload: HariLiburUpdateRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.update_hari_libur(id_libur, payload, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/unbind_device/{username}", response_model=APIMessage)
async def unbind_device(
  username: str,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.unbind_device(username, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/update_status_absensi", response_model=APIMessage)
async def update_status_absensi(
  payload: UpdateStatusAbsensiRequest,
  is_bulk: bool = Query(False),
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.update_status_absensi(
      payload, actor=user, is_bulk=is_bulk
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/update_pengajuan", response_model=APIMessage)
async def update_pengajuan(
  payload: UpdatePengajuanRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.update_pengajuan(payload, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.delete("/delete_karyawan/{id_karyawan}", response_model=APIMessage)
async def delete_karyawan(
  id_karyawan: str,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.delete_karyawan(id_karyawan, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.delete("/delete_akun/{username}", response_model=APIMessage)
async def delete_akun(
  username: str,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.delete_akun(username, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.delete("/delete_departemen/{id_departemen}", response_model=APIMessage)
async def delete_departemen(
  id_departemen: int,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.delete_departemen(id_departemen, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.delete("/hari_libur/{id_libur}", response_model=APIMessage)
async def delete_hari_libur(
  id_libur: int,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await admin_controller.delete_hari_libur(id_libur, actor=user)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/face_datasets")
async def get_face_datasets(
  status: str | None = Query(None),
):
  try:
    return await face_controller.get_all_face_datasets_for_admin(status_filter=status)
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/face_datasets/{id_karyawan}/review", response_model=APIMessage)
async def review_face_dataset(
  id_karyawan: str,
  payload: FaceDatasetReviewRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await face_controller.review_employee_face_dataset(
      id_karyawan=id_karyawan,
      status=payload.status,
      alasan_penolakan=payload.alasan_penolakan,
      actor=user,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.delete("/face_datasets/{id_karyawan}", response_model=APIMessage)
async def delete_face_dataset(
  id_karyawan: str,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await face_controller.delete_employee_face_dataset(
      id_karyawan=id_karyawan,
      actor=user,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.get("/lembur")
async def get_admin_lembur(
  status: str | None = Query(None),
  jenis_lembur: str | None = Query(None),
):
  try:
    return await lembur_controller.get_all_lembur_for_admin(
      status_filter=status,
      jenis_filter=jenis_lembur,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.put("/lembur/{id_lembur}/review", response_model=APIMessage)
async def review_admin_lembur(
  id_lembur: int,
  payload: LemburReviewRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await lembur_controller.review_lembur_by_admin(
      id_lembur=id_lembur,
      status=payload.status,
      alasan_penolakan=payload.alasan_penolakan,
      actor=user,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)


@router.post("/lembur/assign", response_model=APIMessage)
async def assign_admin_lembur_libur(
  payload: LemburAssignRequest,
  user: JwtAuthorizationCredentials = Depends(verify_jwt_admin),
):
  try:
    return await lembur_controller.assign_holiday_overtime_by_admin(
      id_karyawan=payload.id_karyawan,
      tanggal_str=payload.tanggal,
      keterangan=payload.keterangan,
      jam_mulai_str=payload.jam_mulai,
      jam_selesai_str=payload.jam_selesai,
      actor=user,
    )
  except HTTPException as e:
    return JSONResponse(
      content={"status": "error", "message": e.detail},
      status_code=e.status_code,
    )
  except Exception as e:
    return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)
