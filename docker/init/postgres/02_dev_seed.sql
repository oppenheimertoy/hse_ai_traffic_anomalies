-- dev-данные, в прод не катить
INSERT INTO tenants (tenant_id, name)
VALUES ('default', 'Dev tenant')
ON CONFLICT DO NOTHING;

INSERT INTO sensors (sensor_cn, tenant_id, kind, source_addr)
VALUES
    ('dev-sensor-01', 'default', 'zeek', NULL),
    ('dev-mikrotik-01', 'default', 'netflow', '192.168.88.1')
ON CONFLICT DO NOTHING;

