-- Run this SQL once in Supabase SQL Editor.
create extension if not exists pgcrypto;

create table if not exists public.splus_accounts (
  id uuid primary key default gen_random_uuid(),
  owner_id text not null,
  phone text not null,
  display_name text,
  remote_user_id text,
  session_ciphertext text not null,
  status text not null default 'active',
  last_backup_at timestamptz,
  last_error text,
  created_at timestamptz not null default now()
);
create index if not exists splus_accounts_owner_idx on public.splus_accounts(owner_id);

create table if not exists public.splus_login_challenges (
  id uuid primary key,
  owner_id text not null,
  phone text not null,
  phone_code_hash_ciphertext text not null,
  session_ciphertext text not null,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);

create table if not exists public.splus_contacts (
  id bigserial primary key,
  account_id uuid not null references public.splus_accounts(id) on delete cascade,
  remote_id text not null,
  first_name text,
  last_name text,
  username text,
  phone text,
  updated_at timestamptz not null default now(),
  unique(account_id, remote_id)
);

create table if not exists public.splus_chats (
  id bigserial primary key,
  account_id uuid not null references public.splus_accounts(id) on delete cascade,
  remote_id text not null,
  title text,
  chat_type text not null default 'private',
  username text,
  phone text,
  last_message_at timestamptz,
  updated_at timestamptz not null default now(),
  unique(account_id, remote_id)
);

create table if not exists public.splus_messages (
  id bigserial primary key,
  account_id uuid not null references public.splus_accounts(id) on delete cascade,
  chat_id text not null,
  remote_id text not null,
  sender_id text,
  message_text text,
  sent_at timestamptz,
  is_outgoing boolean not null default false,
  reply_to_id text,
  media_type text,
  created_at timestamptz not null default now(),
  unique(account_id, chat_id, remote_id)
);
create index if not exists splus_messages_chat_date_idx on public.splus_messages(account_id, chat_id, sent_at);

create table if not exists public.splus_backups (
  id bigserial primary key,
  account_id uuid not null references public.splus_accounts(id) on delete cascade,
  started_at timestamptz not null,
  finished_at timestamptz,
  status text not null,
  contacts_count integer not null default 0,
  chats_count integer not null default 0,
  messages_count integer not null default 0,
  error_message text
);

-- Backend uses the Supabase service-role key. Do not expose it to browsers.
-- Enable RLS and leave client roles without table policies; all access stays server-side.
alter table public.splus_accounts enable row level security;
alter table public.splus_login_challenges enable row level security;
alter table public.splus_contacts enable row level security;
alter table public.splus_chats enable row level security;
alter table public.splus_messages enable row level security;
alter table public.splus_backups enable row level security;
