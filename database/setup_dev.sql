-- Local development setup. From the repository root, as a MySQL administrator:
--   mysql -u root -p --default-character-set=utf8mb4 -e "source database/setup_dev.sql"
-- Stops if the mednav database already exists, so it never erases data.

CREATE DATABASE mednav CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS mednav_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

USE mednav;
source database/schema.sql
source database/seed.sql

-- Development password, the same as in .env.example.
CREATE USER IF NOT EXISTS 'mednav'@'localhost' IDENTIFIED BY 'change-me';
GRANT SELECT, INSERT, UPDATE ON mednav.users TO 'mednav'@'localhost';
GRANT SELECT, INSERT, DELETE ON mednav.user_sessions TO 'mednav'@'localhost';
GRANT SELECT, INSERT, UPDATE ON mednav.missions TO 'mednav'@'localhost';
GRANT SELECT, INSERT, UPDATE ON mednav.mission_steps TO 'mednav'@'localhost';
GRANT SELECT, INSERT ON mednav.mission_events TO 'mednav'@'localhost';
GRANT ALL ON mednav_test.* TO 'mednav'@'localhost';
