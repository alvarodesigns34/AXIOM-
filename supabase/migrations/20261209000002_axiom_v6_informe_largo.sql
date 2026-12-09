-- AXIOM v6 (2026-12-09): los informes de vídeo exhaustivos (hojas de contacto, capítulos, inventario y observaciones
-- visuales) no caben en 4000 tokens de salida: la primera prueba real se cortó en 4000 y Mistral no devolvió un JSON
-- completo. La Edge Function pide hasta 8000 tokens para el modo informe y la reserva previa crece en proporción
-- (max_output_tokens). El tope global de 1,00 USD no cambia.
alter table axiom_private.models drop constraint if exists models_max_output_tokens_check;
alter table axiom_private.models add constraint models_max_output_tokens_check check (max_output_tokens between 64 and 8000);

update axiom_private.models set max_output_tokens = 8000 where model in ('mistral-large-4-0', 'mistral-small-2603');
