-- MedCode Assurance Lab | schema migration 001 (PostgreSQL 17)
-- Design rules encoded here:
--   * task revisions, verdicts, observations, events, audit records and artifacts are append-only
--     (triggers reject UPDATE/DELETE); re-adjudication inserts a linked new record;
--   * run state (execution status) is stored separately from the verdict;
--   * replays of recorded demonstrations are flagged is_replay and never counted as new runs.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    digest      TEXT NOT NULL,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS project_configuration (
    config_id                 TEXT PRIMARY KEY,
    settings_json             JSONB NOT NULL,
    policy_version            TEXT NOT NULL,
    execution_policy_digest   TEXT NOT NULL,
    verdict_policy_digest     TEXT NOT NULL,
    created_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS benchmark_packs (
    pack_id           TEXT NOT NULL,
    pack_version      TEXT NOT NULL,
    classification    TEXT NOT NULL,
    manifest_sha256   TEXT NOT NULL,
    synced_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (pack_id, pack_version)
);

CREATE TABLE IF NOT EXISTS benchmark_tasks (
    task_id           TEXT NOT NULL,
    task_version      TEXT NOT NULL,
    pack_id           TEXT NOT NULL,
    pack_version      TEXT NOT NULL,
    category          TEXT NOT NULL,
    visibility        TEXT NOT NULL,
    lifecycle_state   TEXT NOT NULL,
    review_status     TEXT NOT NULL,
    title             TEXT NOT NULL,
    manifest_json     JSONB NOT NULL,
    manifest_sha256   TEXT NOT NULL,
    synced_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, task_version)
);

CREATE TABLE IF NOT EXISTS oracle_packs (
    pack_id           TEXT NOT NULL,
    version           TEXT NOT NULL,
    classification    TEXT NOT NULL,
    manifest_sha256   TEXT NOT NULL,
    approved_at       TEXT NOT NULL,
    approved_by       TEXT NOT NULL,
    PRIMARY KEY (pack_id, version)
);

CREATE TABLE IF NOT EXISTS trusted_sample_approvals (
    sample_id         TEXT PRIMARY KEY,
    task_id           TEXT NOT NULL,
    task_version      TEXT NOT NULL,
    kind              TEXT NOT NULL,
    artifact_sha256   TEXT NOT NULL,
    approved_at       TEXT NOT NULL,
    approved_by       TEXT NOT NULL,
    review_record     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
    submission_id     TEXT PRIMARY KEY,
    task_id           TEXT NOT NULL,
    task_version      TEXT NOT NULL,
    submission_type   TEXT NOT NULL,
    sample_id         TEXT,
    sample_kind       TEXT,
    artifact_digest   TEXT,
    claimed_outcome   TEXT,
    status            TEXT NOT NULL,
    actor             TEXT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    detail_json       JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    run_id                      TEXT PRIMARY KEY,
    submission_id               TEXT NOT NULL REFERENCES submissions(submission_id),
    task_id                     TEXT NOT NULL,
    task_version                TEXT NOT NULL,
    state                       TEXT NOT NULL,
    attempt                     INTEGER NOT NULL DEFAULT 1,
    submission_type             TEXT NOT NULL,
    sample_id                   TEXT,
    sample_kind                 TEXT,
    policy_mode                 TEXT NOT NULL,
    policy_version              TEXT NOT NULL,
    policy_digest               TEXT NOT NULL,
    oracle_pack_id              TEXT NOT NULL DEFAULT '',
    oracle_pack_version         TEXT NOT NULL DEFAULT '',
    oracle_digest               TEXT NOT NULL DEFAULT '',
    signature_status            TEXT NOT NULL DEFAULT '',
    environment_manifest        JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_code                  TEXT,
    error_detail                TEXT,
    client_request_id           TEXT UNIQUE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at                  TIMESTAMPTZ,
    finished_at                 TIMESTAMPTZ,
    duration_ms                 INTEGER,
    is_replay                   BOOLEAN NOT NULL DEFAULT false,
    source_run_id               TEXT,
    acknowledged_residual_risk  BOOLEAN NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS evaluation_runs_task_idx ON evaluation_runs (task_id, task_version);
CREATE INDEX IF NOT EXISTS evaluation_runs_state_idx ON evaluation_runs (state);
CREATE INDEX IF NOT EXISTS evaluation_runs_replay_idx ON evaluation_runs (is_replay);

CREATE TABLE IF NOT EXISTS run_events (
    event_id    BIGSERIAL PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES evaluation_runs(run_id),
    seq         INTEGER NOT NULL,
    from_state  TEXT,
    to_state    TEXT NOT NULL,
    detail      JSONB NOT NULL DEFAULT '{}'::jsonb,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, seq)
);

CREATE TABLE IF NOT EXISTS run_observations (
    observation_id  BIGSERIAL PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES evaluation_runs(run_id),
    oracle_id       TEXT NOT NULL,
    family          TEXT NOT NULL,
    severity        TEXT NOT NULL,
    mandatory       BOOLEAN NOT NULL,
    outcome         TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    message         TEXT NOT NULL DEFAULT '',
    duration_ms     INTEGER,
    repeats         JSONB NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS run_observations_run_idx ON run_observations (run_id);

CREATE TABLE IF NOT EXISTS verdicts (
    verdict_id                 TEXT PRIMARY KEY,
    run_id                     TEXT NOT NULL REFERENCES evaluation_runs(run_id),
    seq                         INTEGER NOT NULL,
    verdict                     TEXT NOT NULL,
    reason_code                 TEXT NOT NULL,
    failed_critical_oracles    JSONB NOT NULL DEFAULT '[]'::jsonb,
    failed_mandatory_oracles   JSONB NOT NULL DEFAULT '[]'::jsonb,
    incomplete_oracles         JSONB NOT NULL default '[]'::jsonb,
    policy_version             TEXT NOT NULL,
    policy_digest              TEXT NOT NULL,
    diagnostic_scores          JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_manifest_digest   TEXT,
    adjudicated_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    supersedes_verdict_id      TEXT,
    UNIQUE (run_id, seq)
);

CREATE TABLE IF NOT EXISTS artifacts (
    sha256        TEXT PRIMARY KEY,
    digest        TEXT NOT NULL,
    kind          TEXT NOT NULL,
    size          BIGINT NOT NULL,
    storage_path  TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS run_artifacts (
    run_id  TEXT NOT NULL REFERENCES evaluation_runs(run_id),
    sha256  TEXT NOT NULL REFERENCES artifacts(sha256),
    PRIMARY KEY (run_id, sha256)
);

CREATE TABLE IF NOT EXISTS audit_events (
    audit_id      BIGSERIAL PRIMARY KEY,
    at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor         TEXT NOT NULL,
    role          TEXT NOT NULL,
    action        TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id   TEXT NOT NULL,
    detail        JSONB NOT NULL DEFAULT '{}'::jsonb,
    request_id    TEXT
);
CREATE INDEX IF NOT EXISTS audit_events_resource_idx ON audit_events (resource_type, resource_id);

CREATE TABLE IF NOT EXISTS rights_records (
    rights_id    TEXT PRIMARY KEY,
    subject_type TEXT NOT NULL,
    subject_id   TEXT NOT NULL,
    license      TEXT NOT NULL,
    status       TEXT NOT NULL,
    provenance   JSONB NOT NULL DEFAULT '{}'::jsonb,
    notes        TEXT NOT NULL DEFAULT '',
    synced_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS research_experiments (
    experiment_id   TEXT PRIMARY KEY,
    protocol_digest TEXT NOT NULL,
    status          TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    frozen_at       TIMESTAMPTZ,
    detail          JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS research_trials (
    trial_id      TEXT PRIMARY KEY,
    experiment_id TEXT REFERENCES research_experiments(experiment_id),
    run_id        TEXT REFERENCES evaluation_runs(run_id),
    task_id       TEXT,
    task_version  TEXT,
    exposure      TEXT NOT NULL,
    agent_config  JSONB NOT NULL DEFAULT '{}'::jsonb,
    outcome       TEXT,
    detail        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Append-only enforcement: any UPDATE or DELETE on protected tables fails.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION medcode_block_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'table % is append-only: % is not permitted', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS verdicts_append_only ON verdicts;
CREATE TRIGGER verdicts_append_only BEFORE UPDATE OR DELETE ON verdicts FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
DROP TRIGGER IF EXISTS run_events_append_only ON run_events;
CREATE TRIGGER run_events_append_only BEFORE UPDATE OR DELETE ON run_events FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
DROP TRIGGER IF EXISTS run_observations_append_only ON run_observations;
CREATE TRIGGER run_observations_append_only BEFORE UPDATE OR DELETE ON run_observations FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
DROP TRIGGER IF EXISTS audit_events_append_only ON audit_events;
CREATE TRIGGER audit_events_append_only BEFORE UPDATE OR DELETE ON audit_events FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
DROP TRIGGER IF EXISTS benchmark_tasks_append_only ON benchmark_tasks;
CREATE TRIGGER benchmark_tasks_append_only BEFORE UPDATE OR DELETE ON benchmark_tasks FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
DROP TRIGGER IF EXISTS artifacts_append_only ON artifacts;
CREATE TRIGGER artifacts_append_only BEFORE UPDATE OR DELETE ON artifacts FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
DROP TRIGGER IF EXISTS trusted_sample_approvals_append_only ON trusted_sample_approvals;
CREATE TRIGGER trusted_sample_approvals_append_only BEFORE UPDATE OR DELETE ON trusted_sample_approvals FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
DROP TRIGGER IF EXISTS oracle_packs_append_only ON oracle_packs;
CREATE TRIGGER oracle_packs_append_only BEFORE UPDATE OR DELETE ON oracle_packs FOR EACH ROW EXECUTE FUNCTION medcode_block_mutation();
