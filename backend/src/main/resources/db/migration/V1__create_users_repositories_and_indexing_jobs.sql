CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL,
    display_name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_users_email_not_blank CHECK (btrim(email) <> ''),
    CONSTRAINT ck_users_display_name_not_blank CHECK (btrim(display_name) <> '')
);

CREATE UNIQUE INDEX ux_users_email_lower ON users (lower(email));

CREATE TABLE repositories (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id uuid NOT NULL,
    name text NOT NULL,
    full_name text NOT NULL,
    clone_url text NOT NULL,
    default_branch text,
    last_indexed_revision text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_repositories_owner
        FOREIGN KEY (owner_user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT uq_repositories_id_owner UNIQUE (id, owner_user_id),
    CONSTRAINT uq_repositories_owner_full_name UNIQUE (owner_user_id, full_name),
    CONSTRAINT ck_repositories_name_not_blank CHECK (btrim(name) <> ''),
    CONSTRAINT ck_repositories_full_name_not_blank CHECK (btrim(full_name) <> ''),
    CONSTRAINT ck_repositories_clone_url_not_blank CHECK (btrim(clone_url) <> '')
);

CREATE INDEX idx_repositories_owner ON repositories (owner_user_id);

CREATE TABLE indexing_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    job_type text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key text,
    attempt_count integer NOT NULL DEFAULT 0,
    max_attempts integer NOT NULL DEFAULT 5,
    available_at timestamptz NOT NULL DEFAULT now(),
    claimed_by text,
    claim_token uuid,
    lease_expires_at timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz,
    CONSTRAINT fk_indexing_jobs_repository
        FOREIGN KEY (repository_id) REFERENCES repositories (id) ON DELETE CASCADE,
    CONSTRAINT ck_indexing_jobs_type
        CHECK (job_type IN ('repository_index', 'question_answer')),
    CONSTRAINT ck_indexing_jobs_status
        CHECK (status IN ('queued', 'processing', 'retry_wait', 'succeeded', 'failed', 'cancelled')),
    CONSTRAINT ck_indexing_jobs_payload_object
        CHECK (jsonb_typeof(payload) = 'object'),
    CONSTRAINT ck_indexing_jobs_attempt_count CHECK (attempt_count >= 0),
    CONSTRAINT ck_indexing_jobs_max_attempts CHECK (max_attempts > 0),
    CONSTRAINT ck_indexing_jobs_idempotency_key
        CHECK (idempotency_key IS NULL OR btrim(idempotency_key) <> '')
);

CREATE INDEX idx_indexing_jobs_repository_created
    ON indexing_jobs (repository_id, created_at DESC);

CREATE INDEX idx_indexing_jobs_available
    ON indexing_jobs (available_at, created_at)
    WHERE status IN ('queued', 'retry_wait');

CREATE INDEX idx_indexing_jobs_expired_lease
    ON indexing_jobs (lease_expires_at)
    WHERE status = 'processing';

CREATE UNIQUE INDEX ux_indexing_jobs_idempotency
    ON indexing_jobs (repository_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
