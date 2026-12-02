-- AXIOM 1.0 · memoria privada, sincronización por colecciones y control de consumo de Mistral.
-- Sustituye al esquema 0.3, que nunca llegó a aplicarse en un proyecto real.

create schema if not exists axiom_private;
revoke all on schema axiom_private from public, anon, authenticated;

-- Configuración privada (correo del propietario, interruptor de Mistral). Nunca expuesta por la API.
create table axiom_private.config (
  key text primary key,
  value jsonb not null
);

-- Tarifas por modelo en microdólares por token (= USD por millón de tokens).
create table axiom_private.models (
  model text primary key,
  input_price numeric(10,4) not null check (input_price >= 0),
  output_price numeric(10,4) not null check (output_price >= 0),
  max_input_tokens integer not null check (max_input_tokens between 1000 and 64000),
  max_output_tokens integer not null check (max_output_tokens between 64 and 4000),
  enabled boolean not null default true
);

create table public.axiom_members (
  user_id uuid primary key references auth.users(id) on delete cascade,
  created_at timestamptz not null default now(),
  sync_revision bigint not null default 0,
  external_enabled boolean not null default false,
  budget_microusd bigint not null default 0 check (budget_microusd between 0 and 20000000),
  reserved_microusd bigint not null default 0 check (reserved_microusd >= 0),
  spent_microusd bigint not null default 0 check (spent_microusd >= 0)
);

-- Registro genérico sincronizable: ejemplos, conceptos, hechos, evaluaciones, versiones y ajustes.
create table public.axiom_records (
  user_id uuid not null references public.axiom_members(user_id) on delete cascade,
  id text not null check (id ~ '^[A-Za-z0-9:_-]{1,120}$'),
  collection text not null check (collection in ('example','concept','fact','evaluation','version','setting')),
  revision bigint not null,
  updated_at timestamptz not null default now(),
  data jsonb check (data is null or (jsonb_typeof(data) = 'object' and octet_length(data::text) <= 120000)),
  primary key (user_id, id)
);
create unique index axiom_records_cursor on public.axiom_records(user_id, revision);

create table public.axiom_sync_ids (
  user_id uuid not null references public.axiom_members(user_id) on delete cascade,
  operation uuid not null,
  revision bigint not null,
  created_at timestamptz not null default now(),
  primary key (user_id, operation)
);

create table public.axiom_usage (
  user_id uuid not null references public.axiom_members(user_id) on delete cascade,
  request_hash text not null check (request_hash ~ '^[0-9a-f]{64}$'),
  model text not null references axiom_private.models(model),
  mode text not null check (mode in ('identify','scene','chat','probe')),
  created_at timestamptz not null default now(),
  reservation bigint not null,
  status text not null default 'reserved' check (status in ('reserved','done','uncertain','failed')),
  total_microusd bigint,
  input_tokens integer,
  output_tokens integer,
  response jsonb,
  cache_hits integer not null default 0,
  primary key (user_id, request_hash)
);
create index axiom_usage_recent on public.axiom_usage(user_id, created_at desc);

alter table public.axiom_members enable row level security;
alter table public.axiom_records enable row level security;
alter table public.axiom_sync_ids enable row level security;
alter table public.axiom_usage enable row level security;

revoke all on public.axiom_members, public.axiom_records, public.axiom_sync_ids, public.axiom_usage
  from public, anon, authenticated;
grant select (user_id, created_at, sync_revision, external_enabled, budget_microusd, reserved_microusd, spent_microusd)
  on public.axiom_members to authenticated;
grant select (user_id, id, collection, revision, updated_at, data) on public.axiom_records to authenticated;
grant select (user_id, request_hash, model, mode, created_at, reservation, status, total_microusd,
  input_tokens, output_tokens, cache_hits) on public.axiom_usage to authenticated;

create policy axiom_member_select on public.axiom_members for select to authenticated
  using ((select auth.uid()) = user_id);
create policy axiom_record_select on public.axiom_records for select to authenticated
  using ((select auth.uid()) = user_id);
create policy axiom_usage_select on public.axiom_usage for select to authenticated
  using ((select auth.uid()) = user_id);

-- Alta del propietario: solo el correo configurado y verificado obtiene acceso.
-- Otras cuentas que puedan registrarse no reciben fila de miembro y, por RLS, no ven ni escriben nada.
create function axiom_private.enroll_owner() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  owner text;
  initial_budget bigint;
begin
  select value #>> '{}' into owner from axiom_private.config where key = 'owner_email';
  select (value #>> '{}')::bigint into initial_budget from axiom_private.config where key = 'initial_budget_microusd';
  if owner is not null and new.email_confirmed_at is not null and lower(new.email) = lower(owner) then
    insert into public.axiom_members(user_id, external_enabled, budget_microusd)
      values (new.id, true, coalesce(initial_budget, 0))
      on conflict (user_id) do nothing;
  end if;
  return new;
end $$;
revoke all on function axiom_private.enroll_owner() from public, anon, authenticated;

create trigger axiom_enroll_owner
  after insert or update of email_confirmed_at, email on auth.users
  for each row execute function axiom_private.enroll_owner();

-- Envío de cambios: compare-and-swap por registro bajo un bloqueo por cuenta, idempotente por operación.
create function public.axiom_push(items jsonb) returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  owner_id uuid := auth.uid();
  cursor_at bigint;
  previous bigint;
  item jsonb;
  record_id text;
  record_collection text;
  conflicts jsonb := '[]'::jsonb;
  accepted integer := 0;
begin
  if owner_id is null or items is null or jsonb_typeof(items) <> 'array' or jsonb_array_length(items) > 25
    or octet_length(items::text) > 1500000 then raise exception 'invalid batch'; end if;
  select sync_revision into cursor_at from public.axiom_members where user_id = owner_id for update;
  if not found then raise exception 'access denied' using errcode = '42501'; end if;
  for item in select value from jsonb_array_elements(items) loop
    record_id := item->>'id';
    record_collection := item->>'collection';
    if record_id is null or record_id !~ '^[A-Za-z0-9:_-]{1,120}$' or not (item ? 'data')
      or record_collection not in ('example','concept','fact','evaluation','version','setting')
      or (item->>'operation') is null
      then raise exception 'invalid record'; end if;
    if exists (select 1 from public.axiom_sync_ids where user_id = owner_id and operation = (item->>'operation')::uuid)
      then continue; end if;
    select revision into previous from public.axiom_records where user_id = owner_id and id = record_id;
    if coalesce(previous, 0) <> coalesce((item->>'base')::bigint, 0) then
      conflicts := conflicts || jsonb_build_object('id', record_id, 'revision', previous);
      continue;
    end if;
    if cursor_at >= 2000000 then raise exception 'sync operation limit reached'; end if;
    cursor_at := cursor_at + 1;
    insert into public.axiom_sync_ids(user_id, operation, revision) values (owner_id, (item->>'operation')::uuid, cursor_at);
    insert into public.axiom_records(user_id, id, collection, revision, data, updated_at)
      values (owner_id, record_id, record_collection, cursor_at, nullif(item->'data', 'null'::jsonb), now())
      on conflict (user_id, id) do update
        set revision = excluded.revision, data = excluded.data, collection = excluded.collection, updated_at = now();
    accepted := accepted + 1;
  end loop;
  update public.axiom_members set sync_revision = cursor_at where user_id = owner_id;
  delete from public.axiom_sync_ids where user_id = owner_id and created_at < now() - interval '30 days';
  return jsonb_build_object('revision', cursor_at, 'accepted', accepted, 'conflicts', conflicts);
end $$;
revoke all on function public.axiom_push(jsonb) from public, anon, authenticated;
grant execute on function public.axiom_push(jsonb) to authenticated;

-- Reserva presupuestaria previa a cada llamada cobrable. Solo la ejecuta la función de servidor.
create function public.axiom_reserve(owner_id uuid, fingerprint text, selected_model text, request_mode text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  member public.axiom_members;
  existing public.axiom_usage;
  price axiom_private.models;
  maximum bigint;
  expired bigint;
  switch_on boolean;
begin
  select coalesce((value #>> '{}')::boolean, false) into switch_on from axiom_private.config where key = 'mistral_enabled';
  if not coalesce(switch_on, false) then return jsonb_build_object('status', 'switched_off'); end if;
  select * into price from axiom_private.models where model = selected_model and models.enabled;
  if not found then return jsonb_build_object('status', 'disabled'); end if;
  maximum := ceil(price.max_input_tokens * price.input_price + price.max_output_tokens * price.output_price);
  select * into member from public.axiom_members where user_id = owner_id for update;
  if not found or not member.external_enabled then return jsonb_build_object('status', 'disabled'); end if;
  -- Reservas abandonadas (p. ej. una función interrumpida) se cobran íntegras: criterio conservador.
  with stale as (
    update public.axiom_usage set status = 'uncertain', total_microusd = reservation
      where user_id = owner_id and status = 'reserved' and created_at < now() - interval '3 minutes'
      returning reservation
  ) select coalesce(sum(reservation), 0) into expired from stale;
  if expired > 0 then
    update public.axiom_members set reserved_microusd = reserved_microusd - expired, spent_microusd = spent_microusd + expired
      where user_id = owner_id returning * into member;
  end if;
  select * into existing from public.axiom_usage where user_id = owner_id and request_hash = fingerprint;
  if found then
    if existing.status = 'done' and existing.response is not null then
      update public.axiom_usage set cache_hits = cache_hits + 1 where user_id = owner_id and request_hash = fingerprint;
      return jsonb_build_object('status', 'cached', 'answer', existing.response);
    end if;
    if existing.status = 'reserved' then return jsonb_build_object('status', 'reserved'); end if;
    -- Un intento anterior fallido puede repetirse: se elimina y se reserva de nuevo.
    delete from public.axiom_usage where user_id = owner_id and request_hash = fingerprint;
  end if;
  if member.spent_microusd + member.reserved_microusd + maximum > member.budget_microusd then
    return jsonb_build_object('status', 'budget', 'remaining', member.budget_microusd - member.spent_microusd - member.reserved_microusd);
  end if;
  if (select count(*) from public.axiom_usage where user_id = owner_id and status = 'reserved') >= 2 or
     (select count(*) from public.axiom_usage where user_id = owner_id and created_at > now() - interval '1 minute') >= 8 then
    return jsonb_build_object('status', 'busy');
  end if;
  insert into public.axiom_usage(user_id, request_hash, model, mode, reservation)
    values (owner_id, fingerprint, selected_model, request_mode, maximum);
  update public.axiom_members set reserved_microusd = reserved_microusd + maximum where user_id = owner_id;
  return jsonb_build_object('status', 'allowed', 'reservation', maximum);
end $$;

-- Liquidación con los tokens que informa el proveedor.
-- failed: el proveedor respondió con error antes de procesar (sin coste); uncertain: se cobra la reserva.
create function public.axiom_finish(owner_id uuid, fingerprint text, outcome text, input_count integer,
  output_count integer, answer jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  usage_entry public.axiom_usage;
  price axiom_private.models;
  amount bigint;
  final_status text := outcome;
begin
  perform 1 from public.axiom_members where user_id = owner_id for update;
  select * into usage_entry from public.axiom_usage where user_id = owner_id and request_hash = fingerprint;
  if not found or usage_entry.status <> 'reserved' then return jsonb_build_object('status', 'ignored'); end if;
  select * into price from axiom_private.models where model = usage_entry.model;
  if outcome = 'failed' then
    amount := 0;
  elsif input_count is not null and output_count is not null and input_count >= 0 and output_count >= 0
    and input_count <= price.max_input_tokens * 2 and output_count <= price.max_output_tokens * 2 then
    amount := ceil(input_count * price.input_price + output_count * price.output_price);
    if outcome not in ('done', 'uncertain') then final_status := 'uncertain'; end if;
  else
    amount := usage_entry.reservation;
    final_status := 'uncertain';
  end if;
  update public.axiom_usage set status = final_status, input_tokens = input_count, output_tokens = output_count,
    total_microusd = amount, response = case when final_status = 'done' then answer else null end
    where user_id = owner_id and request_hash = fingerprint;
  update public.axiom_members set reserved_microusd = reserved_microusd - usage_entry.reservation,
    spent_microusd = spent_microusd + amount where user_id = owner_id;
  return jsonb_build_object('status', final_status, 'amount', amount);
end $$;

revoke all on function public.axiom_reserve(uuid, text, text, text) from public, anon, authenticated;
revoke all on function public.axiom_finish(uuid, text, text, integer, integer, jsonb) from public, anon, authenticated;
grant execute on function public.axiom_reserve(uuid, text, text, text),
  public.axiom_finish(uuid, text, text, integer, integer, jsonb) to service_role;

grant all on public.axiom_members, public.axiom_usage, public.axiom_records, public.axiom_sync_ids to service_role;

-- Tarifas oficiales verificadas el 2026-12-02 (USD por millón de tokens).
insert into axiom_private.models(model, input_price, output_price, max_input_tokens, max_output_tokens) values
  ('mistral-large-2512', 0.5, 1.5, 9000, 900),
  ('ministral-14b-2512', 0.2, 0.2, 9000, 900),
  ('ministral-8b-2512', 0.15, 0.15, 9000, 900);
insert into axiom_private.config(key, value) values ('mistral_enabled', 'false'::jsonb);

-- Alta del propietario con un código de un solo uso (se guarda solo su SHA-256).
-- La función de servidor lo reclama antes de crear la cuenta verificada mediante la API de administración.
create function public.axiom_enroll_claim(code_hash text, claimed_email text) returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  owner text;
  expected text;
  attempts integer;
begin
  select value #>> '{}' into owner from axiom_private.config where key = 'owner_email' for update;
  select coalesce((value #>> '{}')::integer, 0) into attempts from axiom_private.config where key = 'enroll_attempts';
  if coalesce(attempts, 0) >= 10 then return jsonb_build_object('ok', false, 'reason', 'locked'); end if;
  insert into axiom_private.config(key, value) values ('enroll_attempts', to_jsonb(coalesce(attempts, 0) + 1))
    on conflict (key) do update set value = excluded.value;
  select value #>> '{}' into expected from axiom_private.config where key = 'enroll_code_hash';
  if owner is null or expected is null or lower(claimed_email) <> lower(owner) or code_hash <> expected then
    return jsonb_build_object('ok', false, 'reason', 'invalid');
  end if;
  delete from axiom_private.config where key = 'enroll_code_hash';
  insert into axiom_private.config(key, value) values ('enroll_claimed', to_jsonb(code_hash))
    on conflict (key) do update set value = excluded.value;
  return jsonb_build_object('ok', true);
end $$;

-- Si la creación de la cuenta falla después de reclamar el código, se restituye.
create function public.axiom_enroll_release(code_hash text) returns void
language plpgsql security definer set search_path = ''
as $$
begin
  if exists (select 1 from axiom_private.config where key = 'enroll_claimed' and value #>> '{}' = code_hash) then
    insert into axiom_private.config(key, value) values ('enroll_code_hash', to_jsonb(code_hash))
      on conflict (key) do update set value = excluded.value;
    delete from axiom_private.config where key = 'enroll_claimed';
  end if;
end $$;

revoke all on function public.axiom_enroll_claim(text, text), public.axiom_enroll_release(text) from public, anon, authenticated;
grant execute on function public.axiom_enroll_claim(text, text), public.axiom_enroll_release(text) to service_role;
