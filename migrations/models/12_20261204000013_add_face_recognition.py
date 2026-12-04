from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS `karyawan_face_dataset` (
            `id_face` int(11) NOT NULL AUTO_INCREMENT,
            `id_karyawan` varchar(10) NOT NULL,
            `foto_path` varchar(255) NOT NULL,
            `pose_label` varchar(30) NOT NULL,
            `embedding` longtext NOT NULL,
            `model_name` varchar(50) NOT NULL DEFAULT 'buffalo_s',
            `status` enum('pending','approved','rejected') NOT NULL DEFAULT 'pending',
            `alasan_penolakan` varchar(255) DEFAULT NULL,
            `reviewed_by` varchar(100) DEFAULT NULL,
            `reviewed_at` datetime DEFAULT NULL,
            `created_at` datetime NOT NULL DEFAULT current_timestamp(),
            PRIMARY KEY (`id_face`),
            KEY `idx_face_karyawan_status` (`id_karyawan`, `status`),
            CONSTRAINT `fk_face_dataset_karyawan` FOREIGN KEY (`id_karyawan`) REFERENCES `karyawan` (`id_karyawan`) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

        ALTER TABLE `absensi`
            ADD COLUMN IF NOT EXISTS `face_score_checkin` float DEFAULT NULL,
            ADD COLUMN IF NOT EXISTS `face_score_checkout` float DEFAULT NULL,
            ADD COLUMN IF NOT EXISTS `face_status_checkin` varchar(30) DEFAULT NULL,
            ADD COLUMN IF NOT EXISTS `face_status_checkout` varchar(30) DEFAULT NULL,
            ADD COLUMN IF NOT EXISTS `approval_source` varchar(20) NOT NULL DEFAULT 'manual';

        ALTER TABLE `konfigurasi_aplikasi`
            ADD COLUMN IF NOT EXISTS `face_auto_approve_enabled` tinyint(1) NOT NULL DEFAULT 1,
            ADD COLUMN IF NOT EXISTS `face_similarity_threshold` float NOT NULL DEFAULT 0.60;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE `konfigurasi_aplikasi`
            DROP COLUMN IF EXISTS `face_auto_approve_enabled`,
            DROP COLUMN IF EXISTS `face_similarity_threshold`;

        ALTER TABLE `absensi`
            DROP COLUMN IF EXISTS `face_score_checkin`,
            DROP COLUMN IF EXISTS `face_score_checkout`,
            DROP COLUMN IF EXISTS `face_status_checkin`,
            DROP COLUMN IF EXISTS `face_status_checkout`,
            DROP COLUMN IF EXISTS `approval_source`;

        DROP TABLE IF EXISTS `karyawan_face_dataset`;
    """
