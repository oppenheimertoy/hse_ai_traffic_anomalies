CREATE TABLE IF NOT EXISTS tenants (
    tenant_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    config JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- edge-сенсоры (zeek) и netflow-экспортеры; для zeek идентификация по mTLS CN,
-- для netflow — по адресу экспортера (sampler_address)
CREATE TABLE IF NOT EXISTS sensors (
    sensor_cn TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    kind TEXT NOT NULL DEFAULT 'zeek' CHECK (kind IN ('zeek', 'netflow')),
    source_addr INET,
    enabled BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS sensors_source_addr_idx
    ON sensors (source_addr) WHERE kind = 'netflow';

CREATE TABLE IF NOT EXISTS assets (
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    host_ip INET NOT NULL,
    mac TEXT,
    vendor TEXT,
    role TEXT,
    network_zone TEXT,
    first_seen TIMESTAMPTZ NOT NULL,
    last_seen TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, host_ip)
);

-- задел под следующие этапы (control plane)
CREATE TABLE IF NOT EXISTS users (
    user_id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS retrain_jobs (
    job_id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    status TEXT NOT NULL DEFAULT 'pending',
    trigger TEXT NOT NULL DEFAULT 'cron',
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    details JSONB NOT NULL DEFAULT '{}'
);
