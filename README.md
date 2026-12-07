# Software Factory para DSH

Preset en español para organizar implementaciones con alcance sellado, pruebas y revisión por jueces de IA. Dirigido a agentes de programación que usan DeepSeek Harness (DSH) con el sistema de presets Cordis. Lee [AGENTS.md](AGENTS.md) para el procedimiento de trabajo.

Esta copia pública se sincroniza desde una instalación privada y solo lleva los archivos portables del preset: la versión del flujo es **v33.2** (sincronización del 2026-12-07); el registro completo de versiones vive en la instalación privada.

## Cómo trabaja la fábrica

La fábrica organiza una implementación en fases con evidencia para decidir si puede cerrarse o publicarse:

1. **Entender y explorar.** El agente aclara el pedido, revisa el repositorio y, cuando corresponde, inspecciona fuentes de datos y restricciones del producto.
2. **Acordar el trabajo.** Prepara un contrato con el pedido original, objetivo, criterios y pruebas; `init-scope` registra el alcance y reserva un identificador de trabajo.
3. **Implementar y probar.** El agente desarrolla el cambio y ejecuta pruebas focalizadas. Para interfaces también prepara las capturas y, si corresponde, la dirección creativa.
4. **Evaluar.** `evaluate --global` ejecuta las pruebas y solicita evaluaciones a los jueces; `verify-goal` comprueba que el resultado esté aprobado y vigente.
5. **Cerrar o publicar.** El agente comunica el resultado y libera la reserva. Si el usuario autorizó publicar, `publish` comprueba el resultado antes del push; el despliegue y la prueba de humo se verifican después cuando corresponda.

### Los jueces

Cada juez aplica una rúbrica a la evidencia de la tarea; no son necesariamente agentes distintos ni modelos diferentes. Los roles son:

| Juez | Qué revisa | Cuándo interviene |
| --- | --- | --- |
| `tests` | Si las pruebas y su evidencia cubren los criterios y errores relevantes. | En cada tarea. |
| `quality` | Lógica, regresiones, mantenibilidad y cambios relacionados. | En cada tarea. En perfil `focused`, también incorpora la rúbrica de requisitos. |
| `requirements` | La correspondencia entre criterios, pruebas y cambios. | En perfil `full`, que es el predeterminado. |
| `visual` | Capturas, legibilidad y criterios visuales. | Cuando la tarea declara interfaz (`ui`). |
| `creative` | Dirección artística y coherencia con el brief. | Cuando la tarea declara interfaz y dirección creativa. |
| `goal` | El resultado global frente al objetivo y el pedido original. | En la evaluación global. |

Los jueces visuales reciben capturas; los de texto reciben evidencia y los veredictos visuales, no inspeccionan imágenes directamente. Una llamada puede combinar varios roles de texto. El perfil `focused` reduce roles para trabajos acotados; usa `full` para cambios críticos o amplios. Las pruebas ejecutables siguen siendo necesarias.

### Modelos usados

Los jueces corren por el carril configurado con `factory.py judge` (se guarda en `~/.dsh/factory-judge-lane.json`, fuera del repo): por defecto **Command Code** con **GLM 5.3 Flash** (`z-ai/glm-5.3-flash`), alternable a **DeepSeek V4.1 Flash** (`deepseek/deepseek-v4.1-flash`) o a **OpenCode Go** con `glm-5.3-flash`. `FACTORY_JUDGE_PROVIDER` y `FACTORY_JUDGE_MODEL` ganan por corrida y no hay fallback automático entre proveedores: un carril inválido falla cerrado al arrancar. La configuración histórica documentada usaba GLM 5.3 Flash por OpenCode Go para los jueces, GLM 5.3 Flash en el agente principal y DeepSeek V4.1 Flash en los subagentes.

El modelo del agente principal y el de los subagentes dependen de la configuración de DSH y no quedan fijados por este paquete. La mención de esos modelos describe la configuración registrada, no garantiza que otras combinaciones funcionen ni que hayan recibido la misma validación. Los jueces comparten modelo y proveedor, por lo que sus errores pueden estar correlacionados.

## Requisitos

- Linux o macOS con Git, Node.js moderno, Python 3 (usa `fcntl`) y DSH instalado con su preset `standard`. Esta copia usa interfaces internas del DSH instalado: puede necesitar ajustes con otras versiones.
- Python: `requests` para los jueces; `PyYAML` solo si se usa el archivo de credenciales de DSH en vez de la variable de entorno. `zstd` es opcional para `dsh-usage.py`.
- Cuenta y credencial propias del carril de jueces elegido con `factory.py judge`: Command Code (GLM 5.3 Flash o DeepSeek V4.1 Flash) u OpenCode Go (GLM 5.3 Flash). No hay proveedor alternativo automático. El uso puede generar cargos.
- Un repositorio Git con al menos un commit, y pruebas ejecutables adecuadas al proyecto.

## Instalación

1. Copia esta carpeta, sin sobrescribir un preset existente, al directorio de presets de tu instalación: normalmente `$DSH_HOME/.agent-presets/software-factory` (si `DSH_HOME` no está definido, normalmente `~/.dsh/.agent-presets/software-factory`). Por ejemplo, desde el directorio padre de esta distribución:

   ```bash
   mkdir -p "${DSH_HOME:-$HOME/.dsh}/.agent-presets"
   test ! -e "${DSH_HOME:-$HOME/.dsh}/.agent-presets/software-factory" && \
     cp -R software-factory-distribuible "${DSH_HOME:-$HOME/.dsh}/.agent-presets/software-factory"
   ```

   Verifica primero que la carpeta destino no exista; si existe, elige otro nombre o realiza la instalación manualmente.
2. Instala `requests` y, si vas a usar las credenciales de DSH, `PyYAML` en el entorno de Python que ejecuta DSH. Por ejemplo, en un entorno virtual configurado para esa sesión: `python3 -m pip install requests PyYAML`. No guardes credenciales en esta carpeta ni las incluyas en commits.
3. Configura `OPENCODE_API_KEY` en el entorno del proceso DSH mediante un mecanismo seguro de tu sistema. Alternativamente, el código busca `~/.dsh/.credentials.yaml`, clave `refs.OPENCODE_API_KEY`, si existe PyYAML. Nunca imprimas ni pegues la clave en el chat.
4. Reinicia DSH si es necesario y selecciona **Software Factory** al crear una sesión nueva. La composición hereda el `standard` incluido en el runtime activo y activa el prompt y los guards de la fábrica. No incluye integraciones personales de memoria ni video. El runtime se busca en `DSH_RUNTIME_ROOT`, el ejecutable o `PATH`; `DSH_RUNTIME_ROOT` puede apuntar a la raíz del paquete instalado `@deepseek-ai/dsh`.
5. Comprueba que el preset aparece y abre una sesión nueva en un repositorio de prueba. Si no carga, consulta el error del selector y verifica que la versión instalada de DSH incluya `dsh-agent-presets`, `cordis-plugin-loader`, `cordis-plugin-include` y `js-yaml`. Este paquete se probó con componentes locales, pero no se ha certificado contra todas las versiones de DSH.

Para inspeccionar la interfaz local sin enviar datos ni llamar a jueces:

```bash
python3 factory.py --help
node tests/test_guards_v9.mjs
python3 -m unittest discover -s tests -p 'test_*.py'
```

Ejecuta estos comandos dentro de esta carpeta. Las pruebas usan carpetas temporales; no necesitan credenciales ni despliegan. La disponibilidad de Python, dependencias y Git es necesaria.

## Uso y funcionamiento

El agente analiza la solicitud, inspecciona el proyecto y acuerda alcance. Para implementación crea un contrato en `.software-factory/work/<work-id>/contract.json`, lo valida y sella con `init-scope`. Implementa, ejecuta pruebas locales, estima el volumen y ejecuta `evaluate --global`: esta corre las pruebas y envía evidencia a jueces. `verify-goal` verifica el reporte vigente. `end-work` libera la reserva conservando la evidencia. `publish` comprueba el gate y realiza un push cuando exista autorización explícita.

Los contratos de ejemplo son plantillas: sustituye pedido, criterios y comandos por los del proyecto. `contract.ui.example.json` requiere capturas y brief reales; revisa [creative-director.md](creative-director.md). El sistema aplica reglas adicionales para datos, UI y publicación; ver `factory.py --help` y [AGENTS.md](AGENTS.md).

El preset impone convenciones exigentes: una unidad por trabajo, verificaciones antes de publicar y controles sobre determinadas rutas y comandos. Revisa `factory-prompt-v11.js` y `factory-stop-guard-v9.js` antes de adoptarlo. Los patrones de publicación reconocen `git push`, algunos comandos `gh` y scripts específicos de `deploy/`; un comando personalizado puede no estar cubierto. Adáptalos a tu entorno y pruébalos antes de depender de ellos. Los guards son controles cooperativos, no un mecanismo de seguridad completo.

## Privacidad y límites

La evaluación puede enviar diffs, criterios, salidas de pruebas, documentación y capturas al proveedor y guardar evidencia localmente en `.software-factory/`. La redacción automática solo cubre patrones limitados: **no garantiza eliminar claves ni datos personales**. Inspecciona y minimiza la evidencia antes de evaluar. Los jueces usan el mismo proveedor/modelo; su aprobación no sustituye pruebas ni revisión humana.

La carpeta de estado, logs, contratos y capturas de un proyecto puede contener datos sensibles. `.gitignore` solo afecta a Git, no a ZIP ni copias manuales. Revisa el contenido y el historial antes de distribuir. Este paquete no contiene el historial Git del preset original. Las plantillas y pruebas no son una garantía de compatibilidad completa con cualquier proyecto.
