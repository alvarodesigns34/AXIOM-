-- AXIOM v7 (2026-12-09): campaña de mejora autorizada por el propietario (+1,75 USD) y auditoría sin pérdidas.
--
-- 1) Auditoría: al reintentar una petición con la misma huella tras un resultado incierto o fallido, axiom_reserve
--    borraba la fila anterior de axiom_usage, aunque su importe ya estaba cargado en axiom_members.spent_microusd.
--    Así se perdieron 167 007 µUSD de historial (los contadores sí eran correctos). Ahora la fila se copia antes a
--    axiom_private.usage_archive.
-- 2) Presupuesto: tope global = gasto contabilizado por el servidor a 2026-12-09 (491 184 µUSD) + 1 750 000 µUSD; el
--    tope del propietario sube en la misma cantidad sobre su gasto (410 554 µUSD); la ruta de fábrica queda limitada por
--    el mismo margen de campaña (su cómputo propio más el global y el del propietario, que se aplican siempre).

create table if not exists axiom_private.usage_archive (
  archived_at timestamptz not null default now(),
  reason text not null,
  user_id uuid not null,
  request_hash text not null,
  model text,
  mode text,
  created_at timestamptz,
  reservation bigint,
  status text,
  total_microusd bigint,
  input_tokens integer,
  output_tokens integer,
  cache_hits integer
);
revoke all on axiom_private.usage_archive from public, anon, authenticated;

-- Fila de reconciliación: el importe cuyo historial se perdió antes de esta migración.
insert into axiom_private.usage_archive(reason, user_id, request_hash, status, total_microusd)
select 'reconciliacion: filas borradas antes de v7 (diferencia contador - filas)', m.user_id, 'reconciliacion-2026-12-09', 'uncertain',
       m.spent_microusd - coalesce((select sum(total_microusd) from public.axiom_usage u where u.user_id = m.user_id), 0)
from public.axiom_members m
where m.spent_microusd > coalesce((select sum(total_microusd) from public.axiom_usage u where u.user_id = m.user_id), 0)
  and not exists (select 1 from axiom_private.usage_archive a where a.request_hash = 'reconciliacion-2026-12-09' and a.user_id = m.user_id);

create or replace function public.axiom_reserve(owner_id uuid, fingerprint text, selected_model text, request_mode text)
 returns jsonb
 language plpgsql
 security definer
 set search_path to ''
as $function$
declare
  member public.axiom_members;
  existing public.axiom_usage;
  price axiom_private.models;
  maximum bigint;
  expired bigint;
  switch_on boolean;
  global_budget bigint;
  global_used bigint;
begin
  select coalesce((value #>> '{}')::boolean, false) into switch_on from axiom_private.config where key = 'mistral_enabled';
  if not coalesce(switch_on, false) then return jsonb_build_object('status', 'switched_off'); end if;
  select * into price from axiom_private.models where model = selected_model and models.enabled;
  if not found then return jsonb_build_object('status', 'disabled'); end if;
  maximum := ceil(price.max_input_tokens * price.input_price + price.max_output_tokens * price.output_price);
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtext('axiom_global_budget'));
  select * into member from public.axiom_members where user_id = owner_id for update;
  if not found or not member.external_enabled then return jsonb_build_object('status', 'disabled'); end if;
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
    -- El importe ya está en spent_microusd: se archiva la fila para no perder la auditoría.
    insert into axiom_private.usage_archive(reason, user_id, request_hash, model, mode, created_at, reservation, status,
      total_microusd, input_tokens, output_tokens, cache_hits)
      values ('reintento', existing.user_id, existing.request_hash, existing.model, existing.mode, existing.created_at,
        existing.reservation, existing.status, existing.total_microusd, existing.input_tokens, existing.output_tokens, existing.cache_hits);
    delete from public.axiom_usage where user_id = owner_id and request_hash = fingerprint;
  end if;
  if member.spent_microusd + member.reserved_microusd + maximum > member.budget_microusd then
    return jsonb_build_object('status', 'budget', 'remaining', greatest(0, member.budget_microusd - member.spent_microusd - member.reserved_microusd));
  end if;
  select (value #>> '{}')::bigint into global_budget from axiom_private.config where key = 'global_budget_microusd';
  if global_budget is not null then
    select coalesce(sum(spent_microusd + reserved_microusd), 0) into global_used from public.axiom_members;
    if global_used + maximum > global_budget then
      return jsonb_build_object('status', 'budget', 'remaining', greatest(0, global_budget - global_used));
    end if;
  end if;
  if (select count(*) from public.axiom_usage where user_id = owner_id and status = 'reserved') >= 2 or
     (select count(*) from public.axiom_usage where user_id = owner_id and created_at > now() - interval '1 minute') >= 8 then
    return jsonb_build_object('status', 'busy');
  end if;
  insert into public.axiom_usage(user_id, request_hash, model, mode, reservation)
    values (owner_id, fingerprint, selected_model, request_mode, maximum);
  update public.axiom_members set reserved_microusd = reserved_microusd + maximum where user_id = owner_id;
  return jsonb_build_object('status', 'allowed', 'reservation', maximum);
end $function$;

-- Fábrica: su gasto incluye ahora las filas archivadas con su prefijo.
create or replace function public.axiom_fabrica_status(token_hash text)
 returns jsonb
 language plpgsql
 security definer
 set search_path to ''
as $function$
declare
  expected text;
  cap bigint;
  owner uuid;
  spent bigint;
begin
  select value #>> '{}' into expected from axiom_private.config where key = 'fabrica_token_hash';
  if expected is null or token_hash is null or length(token_hash) <> 64 or token_hash <> expected then
    return jsonb_build_object('ok', false);
  end if;
  select coalesce((value #>> '{}')::bigint, 0) into cap from axiom_private.config where key = 'fabrica_cap_microusd';
  select m.user_id into owner
    from public.axiom_members m join auth.users u on u.id = m.user_id
    where lower(u.email) = lower((select value #>> '{}' from axiom_private.config where key = 'owner_email'))
    limit 1;
  if owner is null then return jsonb_build_object('ok', false, 'reason', 'owner'); end if;
  select coalesce(sum(case when status = 'reserved' then reservation else coalesce(total_microusd, 0) end), 0)
    into spent from public.axiom_usage where request_hash like 'fabfab%';
  spent := spent + coalesce((select sum(total_microusd) from axiom_private.usage_archive
    where request_hash like 'fabfab%' and reason = 'reintento'), 0);
  return jsonb_build_object('ok', true, 'owner_id', owner, 'cap', coalesce(cap, 0), 'spent', spent);
end $function$;

-- Campaña 2026-12-09: +1 750 000 µUSD sobre lo contabilizado.
insert into axiom_private.config(key, value) values
  ('global_budget_microusd', to_jsonb(491184 + 1750000)),
  ('fabrica_cap_microusd', to_jsonb(198245 + 1750000)),
  ('campana_2026_12_09', jsonb_build_object('autorizado_usd', 1.75, 'base_global_microusd', 491184,
     'base_propietario_microusd', 410554, 'base_fabrica_microusd', 198245, 'nota',
     'Tope de campaña autorizado por el propietario el 2026-12-09; sin recargas ni compras.'))
on conflict (key) do update set value = excluded.value;

update public.axiom_members m set budget_microusd = 410554 + 1750000
  from auth.users u
  where u.id = m.user_id and lower(u.email) = lower((select value #>> '{}' from axiom_private.config where key = 'owner_email'));
