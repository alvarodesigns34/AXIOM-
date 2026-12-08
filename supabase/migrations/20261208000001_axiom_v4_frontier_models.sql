-- AXIOM v4 · Registro de modelos frontera de Mistral (Large 4, Medium 3.5 y Small 4) en la tabla de tarifas seguras.
-- Tarifas conservadoras en micro-USD por token (= USD por millón de tokens) para proteger siempre el tope acumulado de 1,00 USD.

insert into axiom_private.models (model, input_price, output_price, max_input_tokens, max_output_tokens, enabled)
values
  ('mistral-large-4-0', 1.3600, 4.1800, 14000, 4000, true),
  ('mistral-medium-3-5', 1.5000, 7.5000, 12000, 1600, true),
  ('mistral-small-2603', 0.1500, 0.6000, 14000, 1600, true)
on conflict (model) do update set
  input_price = excluded.input_price,
  output_price = excluded.output_price,
  max_input_tokens = excluded.max_input_tokens,
  max_output_tokens = excluded.max_output_tokens,
  enabled = excluded.enabled;

update axiom_private.models
set max_input_tokens = 14000,
    max_output_tokens = 1800
where model = 'mistral-large-2512';
