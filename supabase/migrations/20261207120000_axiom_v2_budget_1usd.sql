-- AXIOM Fase 2 · Presupuesto autorizado de Mistral actualizado a 1,00 USD (1 000 000 micro-USD)
-- con tope global en servidor entre cuentas y consulta unificada de estado para la función Edge.

insert into axiom_private.config(key, value) values
  ('initial_budget_microusd', '1000000'::jsonb),
  ('global_budget_microusd', '1000000'::jsonb)
on conflict (key) do update set value = excluded.value;

-- Reserva presupuestaria previa a cada llamada cobrable.
-- Aplica tanto el presupuesto de la cuenta como el tope global de servidor (si está configurado).
create or replace function public.axiom_reserve(owner_id uuid, fingerprint text, selected_model text, request_mode text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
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
  -- Bloqueo transaccional ligero para evitar carreras al comprobar el tope global entre cuentas.
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtext('axiom_global_budget'));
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
end $$;

-- Estado completo de servicio para la función Edge (interruptor global + presupuesto de cuenta y global).
create or replace function public.axiom_service_status(owner_id uuid)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  member public.axiom_members;
  switch_on boolean;
  global_budget bigint;
  global_spent bigint;
  global_reserved bigint;
begin
  select * into member from public.axiom_members where user_id = owner_id;
  if not found then return jsonb_build_object('member', null); end if;
  select coalesce((value #>> '{}')::boolean, false) into switch_on from axiom_private.config where key = 'mistral_enabled';
  select (value #>> '{}')::bigint into global_budget from axiom_private.config where key = 'global_budget_microusd';
  select coalesce(sum(spent_microusd), 0), coalesce(sum(reserved_microusd), 0)
    into global_spent, global_reserved from public.axiom_members;
  return jsonb_build_object(
    'member', jsonb_build_object(
      'external_enabled', member.external_enabled,
      'budget_microusd', member.budget_microusd,
      'spent_microusd', member.spent_microusd,
      'reserved_microusd', member.reserved_microusd
    ),
    'mistral_enabled', coalesce(switch_on, false),
    'global_budget', case when global_budget is null then null else jsonb_build_object(
      'budget_microusd', global_budget,
      'spent_microusd', global_spent,
      'reserved_microusd', global_reserved,
      'remaining_microusd', greatest(0, global_budget - global_spent - global_reserved)
    ) end
  );
end $$;

revoke all on function public.axiom_reserve(uuid, text, text, text), public.axiom_service_status(uuid) from public, anon, authenticated;
grant execute on function public.axiom_reserve(uuid, text, text, text), public.axiom_service_status(uuid) to service_role;
