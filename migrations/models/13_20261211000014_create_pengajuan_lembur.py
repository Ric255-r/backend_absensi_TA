from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS `pengajuan_lembur` (
            `id_lembur` int(11) NOT NULL AUTO_INCREMENT,
            `id_karyawan` varchar(10) NOT NULL,
            `id_absensi` int(11) DEFAULT NULL,
            `tanggal` date NOT NULL,
            `jenis_lembur` enum('lembur_biasa','lembur_libur') NOT NULL DEFAULT 'lembur_biasa',
            `jam_mulai` time DEFAULT NULL,
            `jam_selesai` time DEFAULT NULL,
            `durasi_menit` int(11) NOT NULL DEFAULT 0,
            `keterangan` text NOT NULL,
            `foto_lampiran` varchar(255) DEFAULT NULL,
            `status` enum('pending','approved','rejected') NOT NULL DEFAULT 'pending',
            `alasan_penolakan` text DEFAULT NULL,
            `reviewed_by` varchar(100) DEFAULT NULL,
            `reviewed_at` datetime DEFAULT NULL,
            `created_at` datetime NOT NULL DEFAULT current_timestamp(),
            PRIMARY KEY (`id_lembur`),
            KEY `idx_lembur_karyawan_tanggal` (`id_karyawan`, `tanggal`, `jenis_lembur`),
            CONSTRAINT `fk_pengajuan_lembur_karyawan` FOREIGN KEY (`id_karyawan`) REFERENCES `karyawan` (`id_karyawan`) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

        ALTER TABLE `absensi`
            ADD COLUMN IF NOT EXISTS `is_lembur_libur` tinyint(1) NOT NULL DEFAULT 0;

        ALTER TABLE `konfigurasi_aplikasi`
            ADD COLUMN IF NOT EXISTS `min_durasi_lembur_menit` int(11) NOT NULL DEFAULT 30;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE `konfigurasi_aplikasi`
            DROP COLUMN IF EXISTS `min_durasi_lembur_menit`;

        ALTER TABLE `absensi`
            DROP COLUMN IF EXISTS `is_lembur_libur`;

        DROP TABLE IF EXISTS `pengajuan_lembur`;
    """
