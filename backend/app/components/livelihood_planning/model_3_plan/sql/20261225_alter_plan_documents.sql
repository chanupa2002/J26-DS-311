-- Required upload metadata; apply manually before building/running the upload.
-- Existing status and data columns store validation status and clean JSON.
alter table public.plan_documents
    add column if not exists sector text,
    add column if not exists data_layer text not null default 'observed',
    add column if not exists accepted_source_errors jsonb not null default '[]'::jsonb;
