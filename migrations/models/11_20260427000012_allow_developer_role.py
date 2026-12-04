from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE `akun`
        MODIFY COLUMN `roles` varchar(50) NOT NULL DEFAULT 'karyawan';
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE `akun`
        MODIFY COLUMN `roles` enum('admin','owner','karyawan') NOT NULL;
    """
