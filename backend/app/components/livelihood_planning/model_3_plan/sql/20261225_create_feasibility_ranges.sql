create table if not exists public.feasibility_ranges (
    group_type text not null,
    group_key text not null,
    metric text not null,
    sector text not null default '',
    n integer not null,
    q1 double precision,
    median double precision,
    q3 double precision,
    lower_fence double precision,
    upper_fence double precision,
    median_ci_low double precision,
    median_ci_high double precision,
    shrunk_value double precision,
    status text not null,
    source text not null default 'computed' check (source in ('computed', 'edited')),
    updated_at timestamptz not null default now(),
    edited_by text,
    edited_at timestamptz,
    primary key (group_type, group_key, metric, sector)
);
alter table public.feasibility_ranges enable row level security;