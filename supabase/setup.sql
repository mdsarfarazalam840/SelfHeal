-- SelfHeal operational read model.
-- Run once in the Supabase SQL editor (or: supabase db execute -f supabase/setup.sql).
--
-- Idempotency contract: every event write is a function whose INSERT ends in
--   ON CONFLICT (event_id) DO NOTHING
-- so a redelivered Kafka event can never create a second row.

create extension if not exists pgcrypto;
-- Supabase installs pgvector into the "extensions" schema, not "public". Every
-- function below therefore pins search_path explicitly; the vector-typed
-- functions must include "extensions" or the body cannot resolve vector(384)
-- or the <=> operator (error 42704: type "vector" does not exist).
create extension if not exists vector;

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------

create table if not exists public.incident_read_model (
    event_id        uuid primary key,
    incident_id     text not null,
    service         text not null,
    severity        text not null,
    title           text not null,
    environment     text not null,
    detected_at     timestamptz not null,
    triage_summary  text,
    runbook_slug    text,
    plan_id         text,
    created_at      timestamptz not null default now()
);

create index if not exists incident_read_model_incident_id_idx
    on public.incident_read_model (incident_id);
create index if not exists incident_read_model_detected_at_idx
    on public.incident_read_model (detected_at desc);

create table if not exists public.decision_read_model (
    event_id        uuid primary key,
    decision_id     text not null,
    plan_id         text not null,
    incident_id     text not null,
    environment     text not null,
    action          text not null,
    target          text not null,
    approved        boolean not null default false,
    allowed         boolean not null default false,
    reason          text not null,
    policy_version  text not null,
    decided_at      timestamptz not null,
    rationale       text,
    runbook_slug    text,
    created_at      timestamptz not null default now()
);

create index if not exists decision_read_model_incident_id_idx
    on public.decision_read_model (incident_id);
create index if not exists decision_read_model_denied_idx
    on public.decision_read_model (environment, target) where allowed = false;

create table if not exists public.remediation_read_model (
    event_id        uuid primary key,
    remediation_id  text not null,
    decision_id     text not null,
    incident_id     text not null,
    environment     text not null,
    action          text not null,
    target          text not null,
    status          text not null,
    details         text,
    external_url    text,
    started_at      timestamptz not null,
    completed_at    timestamptz not null,
    created_at      timestamptz not null default now()
);

create index if not exists remediation_read_model_incident_id_idx
    on public.remediation_read_model (incident_id);
create index if not exists remediation_read_model_completed_at_idx
    on public.remediation_read_model (completed_at desc);

create table if not exists public.runbooks (
    id          uuid primary key default gen_random_uuid(),
    slug        text not null unique,
    title       text not null,
    service     text not null default '*',
    environment text not null default '*',
    content     text not null,
    embedding   vector(384),
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

create index if not exists runbooks_embedding_idx
    on public.runbooks using hnsw (embedding vector_cosine_ops);

-- The dashboard never talks to Postgres directly. RLS on, no policies, service
-- role bypasses it. This blocks anon/authenticated access by default.
alter table public.incident_read_model enable row level security;
alter table public.decision_read_model enable row level security;
alter table public.remediation_read_model enable row level security;
alter table public.runbooks enable row level security;

-- ---------------------------------------------------------------------------
-- Idempotent writers (called through PostgREST RPC)
-- ---------------------------------------------------------------------------

create or replace function public.write_incident_read_model(p jsonb)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.incident_read_model (
        event_id, incident_id, service, severity, title, environment,
        detected_at, triage_summary, runbook_slug, plan_id
    )
    values (
        (p ->> 'event_id')::uuid,
        p ->> 'incident_id',
        p ->> 'service',
        p ->> 'severity',
        p ->> 'title',
        p ->> 'environment',
        to_timestamp((p ->> 'detected_at')::bigint / 1000.0),
        nullif(p ->> 'triage_summary', ''),
        nullif(p ->> 'runbook_slug', ''),
        nullif(p ->> 'plan_id', '')
    )
    on conflict (event_id) do nothing;
end;
$$;

create or replace function public.write_decision_read_model(p jsonb)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.decision_read_model (
        event_id, decision_id, plan_id, incident_id, environment, action, target,
        approved, allowed, reason, policy_version, decided_at, rationale, runbook_slug
    )
    values (
        (p ->> 'event_id')::uuid,
        p ->> 'decision_id',
        p ->> 'plan_id',
        p ->> 'incident_id',
        p ->> 'environment',
        p ->> 'action',
        p ->> 'target',
        coalesce((p ->> 'approved')::boolean, false),
        coalesce((p ->> 'allowed')::boolean, false),
        p ->> 'reason',
        p ->> 'policy_version',
        to_timestamp((p ->> 'decided_at')::bigint / 1000.0),
        nullif(p ->> 'rationale', ''),
        nullif(p ->> 'runbook_slug', '')
    )
    on conflict (event_id) do nothing;
end;
$$;

create or replace function public.write_remediation_read_model(p jsonb)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.remediation_read_model (
        event_id, remediation_id, decision_id, incident_id, environment, action,
        target, status, details, external_url, started_at, completed_at
    )
    values (
        (p ->> 'event_id')::uuid,
        p ->> 'remediation_id',
        p ->> 'decision_id',
        p ->> 'incident_id',
        p ->> 'environment',
        p ->> 'action',
        p ->> 'target',
        p ->> 'status',
        nullif(p ->> 'details', ''),
        nullif(p ->> 'external_url', ''),
        to_timestamp((p ->> 'started_at')::bigint / 1000.0),
        to_timestamp((p ->> 'completed_at')::bigint / 1000.0)
    )
    on conflict (event_id) do nothing;
end;
$$;

-- ---------------------------------------------------------------------------
-- Runbook retrieval for the triage agent
-- ---------------------------------------------------------------------------

create or replace function public.match_runbooks(
    query_embedding text,
    match_count int default 3,
    filter_service text default null
)
returns table (
    id uuid,
    slug text,
    title text,
    content text,
    similarity double precision
)
language sql
stable
security definer
-- "extensions" is required: pgvector lives there on Supabase, and the body is
-- parsed with this search_path, so public alone fails with 42704.
set search_path = public, extensions
as $$
    select
        r.id,
        r.slug,
        r.title,
        r.content,
        1 - (r.embedding <=> query_embedding::vector(384)) as similarity
    from public.runbooks r
    where r.embedding is not null
      and (filter_service is null or r.service = filter_service or r.service = '*')
    order by r.embedding <=> query_embedding::vector(384)
    limit least(coalesce(match_count, 3), 10);
$$;

-- ---------------------------------------------------------------------------
-- Privileges: service role only
-- ---------------------------------------------------------------------------

revoke all on function public.write_incident_read_model(jsonb) from public, anon, authenticated;
revoke all on function public.write_decision_read_model(jsonb) from public, anon, authenticated;
revoke all on function public.write_remediation_read_model(jsonb) from public, anon, authenticated;
revoke all on function public.match_runbooks(text, int, text) from public, anon, authenticated;

grant execute on function public.write_incident_read_model(jsonb) to service_role;
grant execute on function public.write_decision_read_model(jsonb) to service_role;
grant execute on function public.write_remediation_read_model(jsonb) to service_role;
grant execute on function public.match_runbooks(text, int, text) to service_role;

grant all on public.incident_read_model to service_role;
grant all on public.decision_read_model to service_role;
grant all on public.remediation_read_model to service_role;
grant all on public.runbooks to service_role;

-- PostgREST caches function signatures. Reload it so the RPC writers are visible
-- immediately; without this the first call can still return PGRST202.
notify pgrst, 'reload schema';
