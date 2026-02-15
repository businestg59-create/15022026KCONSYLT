create extension if not exists vector;

create table if not exists connections (
    business_connection_id text primary key,
    owner_user_id bigint not null,
    owner_user_chat_id bigint,
    can_reply boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists clients (
    business_connection_id text not null,
    client_chat_id bigint not null,
    first_seen_at timestamptz not null default now(),
    last_seen_at timestamptz not null default now(),
    username text,
    full_name text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (business_connection_id, client_chat_id)
);

create table if not exists leads (
    business_connection_id text not null,
    client_chat_id bigint not null,
    step integer not null default 0,
    need text,
    task_brief text,
    budget text,
    deadline text,
    contact_method text,
    phone text,
    call_time text,
    summary_json text,
    escalation_open boolean not null default false,
    escalation_last_at timestamptz,
    last_client_message text,
    last_client_at timestamptz,
    last_client_message_id bigint,
    last_update_id bigint,
    rag_sources_json text,
    urgency text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (business_connection_id, client_chat_id)
);

create table if not exists settings (
    key text primary key,
    value text not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists escalations (
    business_connection_id text not null,
    client_chat_id bigint not null,
    escalation_open boolean not null default false,
    last_alert_at timestamptz,
    reason text,
    urgency text,
    last_message text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (business_connection_id, client_chat_id)
);

create table if not exists processed_updates (
    update_id bigint primary key,
    created_at timestamptz not null default now()
);

alter table leads add column if not exists last_client_message_id bigint;
alter table leads add column if not exists last_update_id bigint;
alter table leads add column if not exists last_client_at timestamptz;
alter table leads add column if not exists task_brief text;

create index if not exists idx_clients_bcid_chat on clients (business_connection_id, client_chat_id);
create index if not exists idx_leads_bcid_chat on leads (business_connection_id, client_chat_id);
create index if not exists idx_escalations_bcid_chat on escalations (business_connection_id, client_chat_id);
create index if not exists idx_leads_escalation_open on leads (escalation_open);
create index if not exists idx_leads_last_msg on leads (business_connection_id, client_chat_id, last_client_message_id);
create index if not exists idx_processed_updates_created on processed_updates (created_at);

create table if not exists kb_chunks (
    id text primary key,
    source_url text,
    title text,
    content text not null,
    embedding vector(1536) not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_kb_chunks_embedding
    on kb_chunks
    using ivfflat (embedding vector_cosine_ops)
    with (lists = 100);

create or replace function kb_chunks_search(
    query_embedding vector(1536),
    match_count integer default 6
)
returns table (
    id text,
    source_url text,
    title text,
    content text,
    score double precision
)
language sql
as $$
    select
        kb.id,
        kb.source_url,
        kb.title,
        kb.content,
        1 - (kb.embedding <=> query_embedding) as score
    from kb_chunks kb
    order by kb.embedding <=> query_embedding
    limit greatest(match_count, 1);
$$;
