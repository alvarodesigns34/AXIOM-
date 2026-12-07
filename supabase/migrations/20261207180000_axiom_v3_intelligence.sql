-- AXIOM 3.0 · Colecciones sincronizables de inteligencia (sesiones, reglas, hipótesis, fuentes CSV y ciclos de aprendizaje)
-- y modo 'investigate' en el registro de uso de Mistral. No toca datos ni presupuestos existentes.

alter table public.axiom_records drop constraint if exists axiom_records_collection_check;
alter table public.axiom_records add constraint axiom_records_collection_check
  check (collection in (
    'example','concept','fact','evaluation','version','setting','experience','policy',
    'session','rule','hypothesis','source','learning'
  ));

alter table public.axiom_usage drop constraint if exists axiom_usage_mode_check;
alter table public.axiom_usage add constraint axiom_usage_mode_check
  check (mode in ('identify','scene','chat','probe','investigate'));

create or replace function public.axiom_push(items jsonb) returns jsonb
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
      or record_collection not in (
        'example','concept','fact','evaluation','version','setting','experience','policy',
        'session','rule','hypothesis','source','learning'
      )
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
