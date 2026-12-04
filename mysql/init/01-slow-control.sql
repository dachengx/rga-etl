-- Runs only when the MySQL data volume is initialized for the first time. The rga database and
-- rga_user are created from MYSQL_DATABASE and MYSQL_USER in docker-compose.yml; this adds the
-- slow control database next to it. On an existing volume, run these lines once as root.
CREATE DATABASE IF NOT EXISTS slow_control;
GRANT ALL PRIVILEGES ON slow_control.* TO 'rga_user'@'%';
