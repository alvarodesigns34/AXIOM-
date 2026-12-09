-- AXIOM v5 (Etapa 17, 2026-12-09): ruta de fábrica para usar Mistral como profesor y más contexto para los
-- informes de vídeo.
--
-- 1. Fábrica: la Edge Function acepta peticiones de entrenamiento autenticadas con un token secreto cuyo hash
--    SHA-256 se guarda en axiom_private.config ('fabrica_token_hash'). El token nunca está en git ni en la app.
--    El gasto se carga a la cuenta del propietario (mismo tope global de 1,00 USD) y además tiene su propio tope
--    ('fabrica_cap_microusd'). Las filas de consumo de la fábrica se distinguen por el prefijo hexadecimal 'fabfab' de
--    su huella. Para retirar la ruta basta con borrar 'fabrica_token_hash'.
-- 2. Informes de vídeo: Mistral Large 4 admite más contexto de entrada y de salida (hojas de contacto, cronología
--    completa de la grabación). La reserva previa crece en proporción y el tope global no cambia.

create or replace function public.axiom_fabrica_status(token_hash text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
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
  return jsonb_build_object('ok', true, 'owner_id', owner, 'cap', coalesce(cap, 0), 'spent', spent);
end $$;

revoke all on function public.axiom_fabrica_status(text) from public, anon, authenticated;
grant execute on function public.axiom_fabrica_status(text) to service_role;

insert into axiom_private.config(key, value) values ('fabrica_cap_microusd', '600000'::jsonb)
  on conflict (key) do nothing;

update axiom_private.models set max_input_tokens = 24000, max_output_tokens = 4000 where model = 'mistral-large-4-0';
update axiom_private.models set max_input_tokens = 24000, max_output_tokens = 4000 where model = 'mistral-small-2603';
