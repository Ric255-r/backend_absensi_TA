import asyncio
import hashlib
import os
from datetime import date

from tortoise import Tortoise

from app.core.database import TORTOISE_ORM
from app.core.roles import ROLE_DEVELOPER
from app.models import Akun, Departemen, Karyawan

DEFAULT_USERNAME = "developer"
DEFAULT_EMPLOYEE_ID = "DEV001"
DEFAULT_PASSWORD = "developer123"


async def seed_developer_account() -> None:
  username = os.getenv("DEVELOPER_USERNAME", DEFAULT_USERNAME)
  employee_id = os.getenv("DEVELOPER_EMPLOYEE_ID", DEFAULT_EMPLOYEE_ID)
  password = os.getenv("DEVELOPER_PASSWORD", DEFAULT_PASSWORD)

  department = await Departemen.filter(nama_departemen="System").first()
  if not department:
    department = await Departemen.create(nama_departemen="System")

  existing_account_for_employee = await Akun.filter(karyawan_id=employee_id).first()
  if existing_account_for_employee and existing_account_for_employee.username != username:
    raise RuntimeError(
      f"ID karyawan {employee_id} sudah dipakai akun "
      f"{existing_account_for_employee.username}."
    )

  await Karyawan.update_or_create(
    defaults={
      "nama_karyawan": "Developer System",
      "email_karyawan": os.getenv("DEVELOPER_EMAIL", "developer@system.local"),
      "nomor_hp": os.getenv("DEVELOPER_PHONE", "0000000000"),
      "foto_profile": "",
      "tanggal_rekrut": date.today(),
      "status": "aktif",
      "departemen_id": department.id_departemen,
      "posisi": "Developer",
    },
    id_karyawan=employee_id,
  )

  await Akun.update_or_create(
    defaults={
      "passwd": hashlib.md5(password.encode()).hexdigest(),
      "roles": ROLE_DEVELOPER,
      "karyawan_id": employee_id,
      "device_id": None,
      "status": "aktif",
    },
    username=username,
  )

  print(f"Akun developer siap digunakan: username={username}, id_karyawan={employee_id}")
  if password == DEFAULT_PASSWORD:
    print("Password default: developer123. Segera ganti lewat environment DEVELOPER_PASSWORD.")


async def main() -> None:
  await Tortoise.init(config=TORTOISE_ORM)
  try:
    await seed_developer_account()
  finally:
    await Tortoise.close_connections()


if __name__ == "__main__":
  asyncio.run(main())
