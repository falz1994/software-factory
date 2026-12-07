# Guía para agentes: Software Factory

## Qué es y prioridades

Este preset amplía el `standard` de DSH con un prompt, un guard de fin de objetivo y un guard de escritura/publicación. El flujo se implementa en `factory.py`; el estado de cada trabajo queda en el repositorio destino, bajo `.software-factory/`. Sigue primero las instrucciones del usuario y las reglas aplicables del entorno. Una consulta o revisión no autoriza implementar ni publicar.

## Antes de implementar

1. Lee `README.md`, `agent.cordis.yml`, `factory-prompt-v30.js` y las instrucciones del repositorio de destino. Identifica la ruta real a `factory.py`; no presupongas que está en el `PATH`.
2. Inspecciona el proyecto, su estado Git, pruebas y datos relevantes. Preserva cambios ajenos. Selecciona una sola tarea y un `work-id` exclusivo de la sesión; el prompt activo indica el prefijo exigido por los guards. No inventes un ID si el harness no proporciona el identificador de sesión.
3. Crea `.software-factory/work/<work-id>/contract.json` en el repositorio de trabajo a partir de `contract.example.json`. Usa `version: 1`, el pedido original en `request`, un objetivo, criterios y al menos una prueba por tarea. Los comandos son arrays argv; cada argumento va en un elemento. Los ejemplos contienen rutas ficticias que deben reemplazarse. Si hay UI, adapta la plantilla UI con capturas y generación reales.
4. Usa siempre la misma raíz y el mismo `work-id`. Verifica los argumentos reales con `python3 <preset>/factory.py --help`:

   ```text
   python3 <preset>/factory.py check --repo <repo> --work-id <id>
   python3 <preset>/factory.py init-scope --repo <repo> --work-id <id>
   ```

   `init-scope` requiere un repositorio con commit inicial y registra una reserva. No modifiques a mano el alcance sellado ni reservas ajenas. Si el alcance cambia con autorización usa `revise-scope --reason <motivo>`; consulta `status` o `gc` antes de recuperar una reserva.

## Implementar y cerrar

1. Implementa solo el alcance autorizado, con pruebas focalizadas. Para pruebas de desarrollo usa `factory.py test --repo <repo> --work-id <id>`; no sustituye la evaluación.
2. Ejecuta `estimate` y comunica que mide caracteres y llamadas base, no costo exacto. `FACTORY_MAX_EVIDENCE_CHARS` y `FACTORY_MAX_JUDGE_TOKENS` permiten poner límites; no son límites monetarios.
3. Ejecuta `evaluate --global --repo <repo> --work-id <id>`, espera el resultado y después `verify-goal` con el mismo repo e ID. Si cambian el contrato o el estado relevante, vuelve a verificar y, cuando corresponda, evaluar. No declares que algo pasó sin evidencia.
4. Con autorización explícita para publicar, usa `publish --repo <repo> --work-id <id> --branch <rama>`. Su implementación hace push al remoto elegido; confirma previamente rama, remoto y alcance. Comprueba despliegue y humo si corresponden. No consideres un push equivalente a despliegue verificado.
5. Libera la reserva con `end-work --repo <repo> --work-id <id>`. Informa qué cambió, pruebas, estado de publicación y limitaciones. Si una sesión se interrumpe, consulta `status` y `watch` o `cancel` antes de retomarla.

## Datos, límites y configuración pendiente

- Las evaluaciones requieren `requests` y el carril de jueces configurado con `factory.py judge`: por defecto Command Code con `z-ai/glm-5.3-flash` (alternable a `deepseek/deepseek-v4.1-flash`) u OpenCode Go con `glm-5.3-flash`. `FACTORY_JUDGE_PROVIDER` y `FACTORY_JUDGE_MODEL` ganan por corrida; el carril vive en `~/.dsh/factory-judge-lane.json`. No pruebes enviando material real sin autorización. No imprimas credenciales.
- Revisa la evidencia antes de enviarla: el filtrado de secretos es limitado. Las solicitudes de los jueces y los cambios se guardan en el directorio de trabajo local. No compartas la carpeta de estado sin una revisión específica.
- Los guards detectan un conjunto limitado de comandos y rutas; no son aislamiento ni garantía de seguridad. Adapta los comandos de despliegue del proyecto y agrega pruebas antes de confiar en su cobertura. No eludas un bloqueo: explica el problema.
- `data_sources` exige criterios de tipo `data_contract` y `e2e_fixture`; `audit-data` trabaja con las fuentes admitidas. Para datos sensibles usa fixtures sintéticos o anonimizados.
- Para UI se necesitan comandos que produzcan capturas frescas y los criterios visuales declarados. El brief creativo debe cumplir el formato validado por `creative_evidence` en `factory.py`.
- El preset hereda Standard del DSH instalado; no trae plugins de memoria personalizados. La integración completa con una versión concreta de DSH debe verificarse en una sesión nueva.
