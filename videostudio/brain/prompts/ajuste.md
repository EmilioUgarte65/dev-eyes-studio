Aplica el pedido del usuario a este plan de edición (formato deveyes/plan@1) devolviendo SOLO un JSON Patch (RFC 6902), no el plan completo.

Responde exactamente con: {"patch":[...operaciones...],"resumen":"qué cambiaste, en una frase"}
- Operaciones permitidas: add, remove, replace, move, copy. Rutas JSON Pointer contra el plan de abajo (arreglos por índice desde 0; "/-" agrega al final).
- Cambia lo mínimo. No toques "fuentes" ni "musica.bpm"/"primer_beat". Respeta los nombres de campos y enums que ya usa el plan.
- Si agregas o quitas tomas, conserva la duración total (ajusta otra toma) salvo que el pedido cambie la duración.
- Estilos de texto disponibles aunque no estén en el plan: barra, acento, frase, cumbre, clave, titulo, cierre.
- Si el pedido no se puede hacer con el formato, devuelve {"patch":[],"resumen":"no se puede: <motivo>"}.

{{EFECTOS}}{{CONTEXTO}}
Pedido: {{INSTRUCCION}}

Plan:
{{PLAN}}
