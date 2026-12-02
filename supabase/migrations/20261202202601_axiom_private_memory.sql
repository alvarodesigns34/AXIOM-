create table public.axiom_members (
  user_id uuid primary key references auth.users(id) on delete cascade,
  sync_revision bigint not null default 0,
  external_enabled boolean not null default false,
  budget_microusd integer not null default 0 check (budget_microusd between 0 and 10000000),
  reserved_microusd bigint not null default 0 check (reserved_microusd >= 0),
  spent_microusd bigint not null default 0 check (spent_microusd >= 0)
);

create table public.axiom_records (
  user_id uuid not null references public.axiom_members(user_id) on delete cascade,
  id text not null check (length(id) between 1 and 100),
  revision bigint not null,
  data jsonb check (data is null or (jsonb_typeof(data) = 'object' and octet_length(data::text) <= 46000)),
  primary key (user_id,id)
);
create unique index axiom_records_cursor on public.axiom_records(user_id,revision);

create table public.axiom_sync_ids (
  user_id uuid not null references public.axiom_members(user_id) on delete cascade,
  operation uuid not null,
  revision bigint not null,
  primary key(user_id,operation)
);

create table public.axiom_mistral_usage (
  user_id uuid not null references public.axiom_members(user_id) on delete cascade,
  request_hash text not null check (request_hash ~ '^[0-9a-f]{64}$'),
  model text not null check (model in ('ministral-8b-2512','ministral-14b-2512')),
  created_at timestamptz not null default now(),
  reservation integer not null,
  status text not null default 'reserved' check (status in ('reserved','done','uncertain')),
  total_microusd integer,
  input_tokens integer,
  output_tokens integer,
  response jsonb,
  cache_hits integer not null default 0,
  primary key(user_id,request_hash)
);
create index axiom_usage_recent on public.axiom_mistral_usage(user_id,created_at desc);

alter table public.axiom_members enable row level security;
alter table public.axiom_records enable row level security;
alter table public.axiom_sync_ids enable row level security;
alter table public.axiom_mistral_usage enable row level security;

revoke all on public.axiom_members, public.axiom_records, public.axiom_sync_ids,
  public.axiom_mistral_usage from public, anon, authenticated;
grant select (user_id, external_enabled, budget_microusd, reserved_microusd, spent_microusd)
  on public.axiom_members to authenticated;
grant select on public.axiom_records to authenticated;
grant select (user_id, request_hash, model, created_at, reservation, status, total_microusd, input_tokens, output_tokens, cache_hits)
  on public.axiom_mistral_usage to authenticated;

create policy axiom_member_select on public.axiom_members for select to authenticated
  using ((select auth.uid()) = user_id);
create policy axiom_record_select on public.axiom_records for select to authenticated
  using ((select auth.uid()) = user_id);
create policy axiom_usage_select on public.axiom_mistral_usage for select to authenticated
  using ((select auth.uid()) = user_id);

create function public.axiom_push(items jsonb) returns bigint
language plpgsql security definer set search_path = ''
as $$
declare
  owner_id uuid := auth.uid();
  cursor_at bigint;
  previous bigint;
  item jsonb;
  record_id text;
begin
  if owner_id is null or items is null or jsonb_typeof(items) <> 'array' or jsonb_array_length(items) > 20
    or octet_length(items::text) > 750000 then raise exception 'invalid batch'; end if;
  select sync_revision into cursor_at from public.axiom_members where user_id=owner_id for update;
  if not found then raise exception 'access denied' using errcode = '42501'; end if;
  for item in select value from jsonb_array_elements(items) loop
    record_id := item->>'id';
    if record_id is null or length(record_id) not between 1 and 100 or not (item ? 'data')
      then raise exception 'invalid record'; end if;
    insert into public.axiom_sync_ids(user_id,operation,revision)
      values(owner_id,(item->>'operation')::uuid,cursor_at+1)
      on conflict do nothing;
    if not found then continue; end if;
    if cursor_at >= 30000 then raise exception 'sync operation limit reached'; end if;
    select revision into previous from public.axiom_records where user_id=owner_id and id=record_id;
    if coalesce(previous,0) <> coalesce((item->>'base')::bigint,0) then
      raise exception 'sync revision conflict' using errcode = '40001';
    end if;
    cursor_at := cursor_at + 1;
    insert into public.axiom_records(user_id,id,revision,data)
      values(owner_id,record_id,cursor_at,nullif(item->'data','null'::jsonb))
      on conflict(user_id,id) do update set revision=excluded.revision,data=excluded.data;
  end loop;
  update public.axiom_members set sync_revision=cursor_at where user_id=owner_id;
  return cursor_at;
end $$;
revoke all on function public.axiom_push(jsonb) from public, anon, authenticated;
grant execute on function public.axiom_push(jsonb) to authenticated;

create function public.axiom_reserve(owner_id uuid, fingerprint text, selected_model text) returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
  member public.axiom_members;
  existing public.axiom_mistral_usage;
  maximum integer := case selected_model when 'ministral-8b-2512' then 42000 when 'ministral-14b-2512' then 55000 end;
  expired bigint;
begin
  if maximum is null then return jsonb_build_object('status','disabled'); end if;
  select * into member from public.axiom_members where user_id=owner_id for update;
  if not found or not member.external_enabled then return jsonb_build_object('status','disabled'); end if;
  with stale as (
    update public.axiom_mistral_usage set status='uncertain'
      where user_id=owner_id and status='reserved' and created_at < now() - interval '2 minutes'
      returning reservation
  ) select coalesce(sum(reservation),0) into expired from stale;
  if expired > 0 then
    update public.axiom_members set reserved_microusd=reserved_microusd-expired, spent_microusd=spent_microusd+expired
      where user_id=owner_id returning * into member;
  end if;
  select * into existing from public.axiom_mistral_usage where user_id=owner_id and request_hash=fingerprint;
  if found then
    if existing.status='done' and existing.response is not null then
      update public.axiom_mistral_usage set cache_hits=cache_hits+1
        where user_id=owner_id and request_hash=fingerprint;
      return jsonb_build_object('status','cached','answer',existing.response);
    end if;
    return jsonb_build_object('status',existing.status);
  end if;
  if member.spent_microusd + member.reserved_microusd + maximum > member.budget_microusd then
    return jsonb_build_object('status','budget');
  end if;
  if exists (select 1 from public.axiom_mistral_usage where user_id=owner_id and status='reserved') or
     (select count(*) from public.axiom_mistral_usage where user_id=owner_id and created_at > now() - interval '1 minute') >= 3 then
    return jsonb_build_object('status','busy');
  end if;
  insert into public.axiom_mistral_usage(user_id,request_hash,model,reservation)
    values(owner_id,fingerprint,selected_model,maximum);
  update public.axiom_members set reserved_microusd=reserved_microusd+maximum where user_id=owner_id;
  return jsonb_build_object('status','allowed');
end $$;

create function public.axiom_finish(owner_id uuid, fingerprint text, input_count integer, output_count integer, answer jsonb)
returns void language plpgsql security invoker set search_path = ''
as $$
declare
  usage_entry public.axiom_mistral_usage;
  amount integer;
begin
  perform 1 from public.axiom_members where user_id=owner_id for update;
  select * into usage_entry from public.axiom_mistral_usage where user_id=owner_id and request_hash=fingerprint;
  if not found or usage_entry.status <> 'reserved' then return; end if;
  if input_count is not null and output_count is not null and input_count >= 0 and output_count >= 0
    and (input_count::bigint + output_count) <= 262144 then
    amount := ceil((input_count::bigint + output_count) *
      case usage_entry.model when 'ministral-8b-2512' then 0.15 else 0.20 end);
  end if;
  update public.axiom_mistral_usage set
    status=case when amount is null then 'uncertain' else 'done' end,
    input_tokens=input_count,output_tokens=output_count,total_microusd=amount,response=answer
    where user_id=owner_id and request_hash=fingerprint;
  update public.axiom_members set reserved_microusd=reserved_microusd-usage_entry.reservation,
    spent_microusd=spent_microusd+coalesce(amount,usage_entry.reservation) where user_id=owner_id;
end $$;

revoke all on function public.axiom_reserve(uuid,text,text) from public, anon, authenticated;
revoke all on function public.axiom_finish(uuid,text,integer,integer,jsonb) from public, anon, authenticated;
grant execute on function public.axiom_reserve(uuid,text,text),
  public.axiom_finish(uuid,text,integer,integer,jsonb) to service_role;
grant all on public.axiom_members, public.axiom_mistral_usage to service_role;
