create table if not exists public.plan_documents (
    plan_id text primary key,
    livelihood text,
    district text,
    status text not null,
    quality jsonb not null default '{}'::jsonb,
    data jsonb not null,
    created_at timestamptz not null default now()
);

alter table public.plan_documents enable row level security;
