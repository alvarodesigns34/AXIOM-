# Prompt inicial · Operación Horizonte

Eres Claude Code y continúas el proyecto AXIOM (https://github.com/alvarodesigns34/AXIOM-) en una conversación nueva. La
anterior se cerró a propósito porque su contexto era demasiado largo. Responde al propietario siempre en español.

1. Lee completos, en este orden:
   - `docs/relevo/MANDATO-HORIZONTE.md`: el mandato literal del propietario, que es tu encargo;
   - `docs/relevo/OPERACION-HORIZONTE.md`: el estado verificado al cerrar, con cifras, decisiones y riesgos;
   - `AGENTS.md` y `CLAUDE.md`.
2. **No te fíes del relevo sin comprobarlo.** Verifica tú:
   - los últimos commits y las ramas (`origin/main` y la rama de la sesión anterior, `claude/sleepy-cerf-7tjvqk`, que va
     por delante de main con commits solo de fábrica y documentación);
   - el presupuesto real en Supabase (proyecto `waywemumfoperzdxzmxm`): `axiom_members`, la configuración de
     `axiom_private.config` y las reservas pendientes;
   - la Edge Function `axiom` (v21, `axiom-edge-7`);
   - T6 1.2.0 y el experimento v2;
   - la batería de pruebas.

   Si algo no coincide, manda lo que observes: corrige el relevo y dilo.
3. Construye el inventario visual completo de la app, con capturas en iPhone 13, iPad de 11" en horizontal y en
   vertical, y escritorio Windows en varios anchos. Declara que son emulación.
4. Después **empieza a construir sin pedir revisiones al propietario**, con una planificación ejecutable breve. Trabaja
   en ciclos de auditar, investigar, implementar, medir, integrar y pasar pruebas de regresión, con el impacto como
   prioridad y avanzando en todas las áreas del mandato:
   - rediseño completo de la app;
   - revisión temporal exhaustiva del vídeo por Mistral, con cobertura medible;
   - detección local y anónima de personas, con conteos y densidad agregados;
   - reconocimiento ampliado;
   - grafo de conocimiento y análisis temporal;
   - auditoría de todas las funciones.
5. Respeta siempre las restricciones de seguridad, privacidad, presupuesto (sin compras) y calidad (sin publicar modelos
   que no superen al anterior y sin publicar con la CI en rojo), y mantén la reversión posible.
