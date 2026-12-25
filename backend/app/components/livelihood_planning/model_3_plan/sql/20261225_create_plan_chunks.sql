create extension if not exists vector;

create table if not exists public.plan_chunks (
    chunk_id text primary key,
    plan_id text,
    section text,
    text text,
    district text,
    sector text,
    char_count int,
    embedding vector(768),
    fts tsvector generated always as (to_tsvector('english', text)) stored,
    created_at timestamptz default now()
);
create index if not exists plan_chunks_embedding_hnsw
    on public.plan_chunks using hnsw (embedding vector_cosine_ops);
create index if not exists plan_chunks_fts_gin on public.plan_chunks using gin (fts);
create index if not exists plan_chunks_plan_id on public.plan_chunks (plan_id);
alter table public.plan_chunks enable row level security;
