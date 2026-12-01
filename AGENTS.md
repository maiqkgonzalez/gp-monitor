# AGENTS.md — gp-monitor

Monitor de usuarios conectados a GlobalProtect (Palo Alto). Python plano, sin paquete ni framework de build: scripts en la raíz que se importan entre sí por nombre de módulo.

## Entorno y ejecución
- Python **3.14.7** (`.python-version`). venv en `.venv/` (gitignored).
- `pip install -r requirements.txt` (es un `pip freeze` completo; la mayoría son dependencias transitivas de Streamlit).
- El poller (`main.py`) y la capa de lectura (`db_reader.py`) ya **no** dependen del directorio de trabajo: `db_path`, `log_path` y la propia ubicación de `config.yaml` se resuelven contra el directorio del código (`config_reader.project_dir()`), nunca contra `os.getcwd()`. `GP_MONITOR_CONFIG` (variable de entorno, no campo de `config.yaml`) permite apuntar a otra configuración. El dashboard (`app.py`) hereda esa misma resolución sin cambios propios.
- Poller: `python main.py` (bucle infinito, `Ctrl+C` para salir). Valida toda la configuración (rutas, `retention_days`, `verify`, claves, intervalo) **antes** de tocar el log o crear ningún archivo; si algo falla, el mensaje sale por `stderr` y termina con `SystemExit(1)`. Luego configura el log, crea la BD con `init_db()` y, desde la spec 003, purga el histórico según `retention_days` (ver más abajo).
- Dashboard: `streamlit run app.py` (puerto 8501). Es un proceso separado que solo lee la BD; nunca purga (RF-24 de la spec 003).
- Para cualquiera de los dos hace falta `config.yaml` (copiar de `config.yaml.example`) y que **todas** las `api_key_env` existan en `.env` o en el entorno. Si falta una, `get_firewalls()` lanza `ValueError`, también en el dashboard. La capa de lectura (`db_reader.py`) es la excepción: solo necesita `db_path`, sin ninguna clave de API.

## Arquitectura (flujo real)
- `main.py` → `config_reader.validate_startup_config()` (fase única: resuelve `db_path`/`log_path`/`retention_days`/intervalo y llama a `get_firewalls()`, que resuelve keys vía `python-dotenv` y el campo `verify` por firewall) → `main.run_monitor_round()` (un instante `clock.utc_now()` por firewall) → `data_processor.process_firewall_data()` → `api_connector.get_connected_users()` (GET `https://<host>/api/?type=op`, clave en la cabecera `X-PAN-KEY`, `verify` por firewall —`True` por defecto—, `allow_redirects=False`, timeout 5 s) → `database.insert_batch_records()`.
- Escritura en `database.py` (ruta inyectada una vez con `set_db_path()`, nunca una constante fija), lectura en `db_reader.py` (resuelve su propia ruta perezosamente, cacheada por proceso). Tabla única `records` (timestamp TEXT **UTC** `YYYY-MM-DD HH:MM:SS`, sin sufijo de zona desde la spec 003; las filas escritas antes son hora local, sin distintivo). `clock.py` es el único módulo que lee el reloj real; el resto de la lógica recibe "ahora" como parámetro.
- `main.py` purga el histórico al arrancar y luego como mucho una vez cada 24h (`retention.py` + `database.purge_older_than()`), según `retention_days` en `config.yaml` (ausente = nunca purgar). El estado del último intento vive en memoria: un reinicio vuelve a purgar.
- `gateway` en config puede ser null, un string o una lista; se normaliza a una lista y se guarda un registro por gateway y ciclo.
- `api_connector` devuelve `None` ante cualquier error → registro `status="disconnected"`, `users=NULL`. Las consultas del dashboard filtran `status='connected'`.
- El conteo de usuarios es `xml.count("<entry>")` y no revisa `status="error"` de PAN-OS: una respuesta de error con HTTP 200 se guarda como 0 usuarios conectados.
- `app.py` agrupa los timestamps con `floor("10min")` fijo en el código, independiente de `interval`; sigue sin adaptarse a UTC (fuera de alcance de la spec 003, pospuesto a la mejora 6 del backlog).

## Reglas de seguridad (no romper)
- Nunca loguear `params`, `headers` (la clave viaja en `X-PAN-KEY`), `response.url` ni la excepción completa de `requests` en `api_connector.py`: contienen o exponen la API key. Solo código HTTP o `type(e).__name__`.
- El monitor no sigue redirecciones HTTP (`allow_redirects=False`): reenviar `X-PAN-KEY` a otro host al seguir una redirección expondría la clave fuera del firewall configurado.
- Los secretos nunca van en `config.yaml`, solo referencias `api_key_env`. `.env`, `config.yaml`, `users_gp.db` y `gp_monitor.log*` están gitignored: no los commitees ni los leas para mostrarlos.
- SQL siempre parametrizado (incluidos los `IN (...)` dinámicos con placeholders, como en `db_reader.py`).
- Los ejemplos y fixtures usan IPs y nombres ficticios (`192.168.x`, `10.x`, `fw-*`).

## Verificación
- Hay suite de tests con pytest (`requirements-dev.txt`): `pip install -r requirements-dev.txt` y luego `python -m pytest -q` desde la raíz. Nunca toca la red, `users_gp.db` ni `.env` reales (usa `tmp_path`, `monkeypatch` y `caplog`; `conftest.py` en la raíz pone el repo en `sys.path` y borra `GP_MONITOR_CONFIG` del entorno en cada test).
- La suite cubre `response_parser.py`, `api_connector.py`, `data_processor.py`, `main.py` y `database.py` (spec 001); `config_reader.resolve_verify`/`unverified_firewall_names` (spec 002); y desde la spec 003 también `clock.py`, `retention.py`, el resto de `config_reader.py` (rutas, `GP_MONITOR_CONFIG`, `retention_days`, fase única de arranque) y `db_reader.py`. No hay linter ni CI. Solo `app.py` sigue sin tests: si cambia la UI, levanta Streamlit y míralo.
- El poller necesita firewalls alcanzables. Sin ellos, cada ciclo escribe filas `disconnected` en la BD local.

## README desactualizado
- Menciona `LICENSE` y `gp-monitor.service.example`, que no existen en el repo. La unit de systemd solo está dentro del README.

## Flujo SDD
- Spec-Driven Development: Constitución → Spec → Clarificación → Plan → Tareas → Implementación → Validación. No avances de fase sin aprobación explícita del usuario. Si algo no está en la spec, no se implementa.
- Dónde vive cada pieza (OpenCode solo descubre estas rutas):
  - Agentes: `.opencode/agents/*.md`. **`.agents/` no se lee para agentes**, solo para skills (`.agents/skills/sdd/SKILL.md`).
  - Comandos: `.opencode/commands/sdd-*.md`.
  - Un frontmatter YAML roto hace que el archivo se ignore sin aviso: `description` en una sola línea y listas de `permissions` indentadas con 4 espacios.
- Agentes, modelo y comandos:

  | Agente | Modo | Modelo | Comandos | Puede editar |
  |---|---|---|---|---|
  | `coordinator` | primary | `claude-agent/claude-sonnet-5` | `/sdd-status` | solo `MEMORY.md`; sin shell |
  | `planner` | all | `claude-agent/claude-opus-5` | `/sdd-constitution`, `/sdd-spec`, `/sdd-change`, `/sdd-plan`, `/sdd-task` | `specs/**`, `docs/constitution.md`, `MEMORY.md` |
  | `implementer` | all | `claude-agent/claude-sonnet-5` | `/sdd-implement` | todo menos `spec.md`, `plan.md` y la constitución; `git push` pide confirmación |
  | `reviewer` | all | `claude-agent/claude-opus-5` | `/sdd-clarify`, `/sdd-validate` | nada; pytest y `git diff/status/log` sin preguntar |

  - Los comandos llevan `subagent: false`: corren en la sesión actual para poder preguntar y esperar aprobación.
  - Ningún agente puede leer `.env`.
  - `reviewer` usa un modelo distinto al de `implementer` a propósito, para que la revisión sea independiente.
- Las specs van en `specs/NNN-nombre/{spec,plan,tasks}.md` y la constitución en `docs/constitution.md`. `specs/` y `docs/` ya existen (con `.gitkeep`); la constitución aún no, se crea con `/sdd-constitution`.
- Tests: `pip install -r requirements-dev.txt` y luego `python -m pytest -q`; hay suite desde la spec 001 (ver "Verificación"). No hay MCP de navegador: los RF de UI se verifican a mano con el usuario.
- **`MEMORY.md`** (raíz) es la memoria persistente entre sesiones:
  - **Léelo al empezar** cualquier sesión o fase SDD, antes de proponer nada (los comandos `sdd-*`, planner e implementer lo exigen).
  - **Actualízalo al cerrar cada fase** (y el implementer, tras la última tarea de una spec): estado actual, tabla de specs, decisiones con fecha y alternativa descartada.
  - Su sección "Mejoras identificadas" es el backlog del análisis inicial; cuando una mejora pasa a spec, muévela a la tabla de specs.
  - Solo hechos y decisiones, entradas cortas; nunca secretos, IPs reales ni nombres de firewalls reales.

### Commits durante una spec
- Cada tarea de `tasks.md` (T1, T2…) con sus tests en verde se comitea individualmente, antes de pasar a la siguiente tarea. Prefijo igual que el resto del historial (`feat:`, `security:`, `test:`, `docs:`) y referencia a la spec y tarea en el cuerpo del mensaje, por ejemplo: `feat: send PAN-OS API key via X-PAN-KEY header` con cuerpo `spec 002, T4`.
- Al aprobar una spec (fin de la fase de Plan y Tareas) se crea una rama con el nombre de la carpeta de la spec (ej. `002-transporte-seguro-api`), y los commits de sus tareas viven ahí.
- La rama de la spec se fusiona a `main` solo cuando @reviewer da el veredicto final APROBADO en la fase de Validación, nunca antes.
- `git push` siempre pide confirmación explícita al usuario (ya está en la tabla de agentes); los commits y el merge local no.
- Los tags (`vX.Y.Z`) marcan hitos reales del proyecto (ej. cierre de un conjunto de mejoras planeado como "V2"), no cada commit ni cada spec.

## Convenciones
- Código, comentarios, logs y docs en inglés. Este archivo y el flujo SDD, en español.
- Commits con prefijo tipo `feat:`, `security:` y mensaje en minúsculas (el historial antiguo no es uniforme).
