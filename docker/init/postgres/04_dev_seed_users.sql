-- dev-пользователь backend'а, в прод не катить
-- пароль: tap-dev-password
INSERT INTO users (tenant_id, email, password_hash)
VALUES (
    'default',
    'admin@tap.local',
    '$2b$12$yACMNxREYaerTt9hzkjnIuFtqKTnPUx7vD9cMEjis8smvt.tsgv6W'
)
ON CONFLICT DO NOTHING;
