# Bitácora / backlog de pendientes — Preset Software Factory

Este archivo es el **documento canónico de pendientes de este proyecto** (el
preset de fábrica). `factory.py` lo lee: `next` toma la primera fila
PENDIENTE y `annotate` actualiza la fila del pendiente declarado en el
contrato (`backlog_id`).

**Reglas de uso para toda sesión de este proyecto:**

1. Al abrir sesión: leer este archivo y listar los pendientes abiertos.
2. Pendiente nuevo del dueño: se anota como P-N con origen verbatim y estado
   PENDIENTE. Los pedidos de consulta/anotación terminan ahí — no se
   implementan sin autorización.
3. Al cerrar un pendiente: cambiar el estado (HECHO / DESCARTADO / BLOQUEADO)
   con fecha y referencia de evidencia.
4. No borrar filas: el historial se conserva en este archivo.

| ID | Pendiente | Origen | Estado | Nota |
| --- | --- | --- | --- | --- |
