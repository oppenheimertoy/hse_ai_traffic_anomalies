-- backend control plane: пользовательские токены, загрузки, эксперименты

CREATE TABLE IF NOT EXISTS api_tokens (
    token_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id BIGINT NOT NULL REFERENCES users (user_id),
    token TEXT NOT NULL UNIQUE,
    name TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS analyzed_files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id BIGINT NOT NULL REFERENCES users (user_id),
    file_url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing', 'done', 'error')),
    result JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS analyzed_files_user_idx
    ON analyzed_files (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS experiments (
    experiment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'baseline'
        CHECK (status IN ('baseline', 'attack', 'done')),
    router_interfaces TEXT [] NOT NULL DEFAULT '{}',
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS experiment_phases (
    phase_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    experiment_id UUID NOT NULL REFERENCES experiments (experiment_id),
    kind TEXT NOT NULL CHECK (
        kind IN (
            'baseline', 'portscan', 'syn_flood', 'udp_flood',
            'dns_tunnel', 'beacon', 'other'
        )
    ),
    note TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS experiment_phases_exp_idx
    ON experiment_phases (experiment_id, started_at);
