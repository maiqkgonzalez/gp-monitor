# AGENTS.md — gp-monitor

Monitor de usuarios conectados a GlobalProtect (Palo Alto). Python plano, sin paquete ni framework de build: scripts en la raíz que se importan entre sí por nombre de módulo.

## Entorno y ejecución
- Python **3.14.7** (`.python-version`). venv en `.venv/` (gitignored).
- `pip install -r requirements.txt` (`pip freeze` completo de las seis dependencias directas de runtime: `requests`, `PyYAML`, `python-dotenv`, `fastapi`, `uvicorn` sin extras y `Jinja2`, más sus transitivas). `pip install -r requirements-dev.txt` añade `pytest` y `httpx` (este último solo para el cliente de pruebas de FastAPI).
- El poller (`main.py`) y la capa de lectura (`db_reader.py`) ya **no** dependen del directorio de trabajo: `db_path`, `log_path` y la propia ubicación de `config.yaml` se resuelven contra el directorio del código (`config_reader.project_dir()`), nunca contra `os.getcwd()`. `GP_MONITOR_CONFIG` (variable de entorno, no campo de `config.yaml`) permite apuntar a otra configuración. El dashboard web (`web_app.py`) hereda esa misma resolución sin cambios propios, también para sus plantillas (`templates/`) y sus estáticos (`static/`).
- Poller: `python main.py` (bucle infinito, `Ctrl+C` para salir). Valida toda la configuración (rutas, `retention_days`, `verify`, claves, intervalo) **antes** de tocar el log o crear ningún archivo; si algo falla, el mensaje sale por `stderr` y termina con `SystemExit(1)`. Luego configura el log, crea la BD con `init_db()` y, desde la spec 003, purga el histórico según `retention_days` (ver más abajo).
- Dashboard web: `python web_app.py` (desde la spec 004 sustituye por completo a `app.py`/Streamlit, retirado). Escucha por defecto en `127.0.0.1:8501` (campos `web_host`/`web_port` en `config.yaml`, opcionales). Es un proceso separado que **nunca carga ninguna clave de API ni lee `.env`** (cierra la deuda del principio 3 de la constitución): de la configuración solo lee `db_path`, los nombres de los firewalls, `interval` y `web_host`/`web_port`. No escribe en el histórico, no purga y no crea el archivo de la BD ni su tabla si no existen (los muestra como "sin datos"). Tampoco escribe en `gp_monitor.log`: sus propios avisos van a `stdout`/`stderr`. Misma fase única de validación que el poller: configuración inválida → mensaje por `stderr` + `SystemExit(1)`, sin abrir el puerto.
- Para el poller hace falta `config.yaml` (copiar de `config.yaml.example`) y que **todas** las `api_key_env` existan en `.env` o en el entorno; si falta una, `get_firewalls()` lanza `ValueError`. El dashboard web no lo necesita: arranca igual sin `.env` y sin ninguna variable de clave definida, y si algún firewall las tiene mal configuradas, el poller las rechaza igualmente sin que afecte al dashboard.

## Arquitectura (flujo real)
- `main.py` → `config_reader.validate_startup_config()` (fase única: resuelve `db_path`/`log_path`/`retention_days`/intervalo y llama a `get_firewalls()`, que resuelve keys vía `python-dotenv` y el campo `verify` por firewall) → `main.run_monitor_round()` (un instante `clock.utc_now()` por firewall) → `data_processor.process_firewall_data()` → `api_connector.get_connected_users()` (GET `https://<host>/api/?type=op`, clave en la cabecera `X-PAN-KEY`, `verify` por firewall —`True` por defecto—, `allow_redirects=False`, timeout 5 s) → `database.insert_batch_records()`.
- Escritura en `database.py` (ruta inyectada una vez con `set_db_path()`, nunca una constante fija), lectura en `db_reader.py` (resuelve su propia ruta perezosamente, cacheada por proceso, con una conexión **de solo lectura** —`file:...?mode=ro`— que no puede escribir ni crear el archivo). Tabla única `records` (timestamp TEXT **UTC** `YYYY-MM-DD HH:MM:SS`, sin sufijo de zona desde la spec 003; las filas escritas antes son hora local, sin distintivo). `clock.py` es el único módulo que lee el reloj real; el resto de la lógica recibe "ahora" como parámetro, incluido todo `dashboard.py` y las rutas de `web_app.py`.
- `main.py` purga el histórico al arrancar y luego como mucho una vez cada 24h (`retention.py` + `database.purge_older_than()`), según `retention_days` en `config.yaml` (ausente = nunca purgar). El estado del último intento vive en memoria: un reinicio vuelve a purgar. El dashboard web nunca purga (RF-1 de la spec 004).
- `gateway` en config puede ser null, un string o una lista; se normaliza a una lista y se guarda un registro por gateway y ciclo.
- `api_connector` devuelve `None` ante cualquier error → registro `status="disconnected"`, `users=NULL`. Las consultas del dashboard filtran `status='connected'` para las cifras de sesiones, pero `db_reader.get_last_reading_states`/`get_latest_timestamp` leen cualquier estado para decidir el estado mostrado y la línea "última lectura hace X" (RF-10, RF-33 de la spec 004).
- El conteo de usuarios es `xml.count("<entry>")` y no revisa `status="error"` de PAN-OS: una respuesta de error con HTTP 200 se guarda como 0 usuarios conectados.
- Dashboard web (`web_app.py` + `dashboard.py`, spec 004): `GET /` sirve la plantilla (`templates/base.html` + `templates/dashboard.html`) y `GET /api/dashboard` devuelve el JSON que consume `static/js/dashboard.js` (sin CDN, ECharts vendorizado en `static/vendor/`, suma de verificación en `static/vendor/VENDOR.md`). `dashboard.py` es lógica pura (sin SQL, sin HTTP, sin logging): agrupa las marcas en bloques del tamaño de `interval` anclados a la medianoche UTC, suma las sesiones de los gateways de una misma lectura y, si hay varias lecturas en el mismo bloque, toma el máximo entre ellas (no el promedio, a diferencia de la interfaz anterior). Las tarjetas y la línea de estado se calculan sobre todo el histórico, al margen del rango de fechas elegido para la gráfica. Desde la revisión 6 de la spec 004: la barra de navegación lateral es una tarjeta que aloja el botón ☰ (abre/cierra el panel de filtros), la entrada Dashboard y, al final, `status_line` (`last read: X ago`, sin la ETA de la próxima lectura ni `sessions_at`, retirados del JSON); los filtros (firewalls, rango, fechas) viven en ese panel colapsable, con la lista de firewalls a su vez expandible y una casilla `Select all` que marca/desmarca todas con una sola obtención; cada tarjeta de firewall lleva un título de sección (`Firewall status`), el estado en cursiva con su propia clase CSS y la cifra como `X sessions`, sin ninguna marca de tiempo.

## Reglas de seguridad (no romper)
- Nunca loguear `params`, `headers` (la clave viaja en `X-PAN-KEY`), `response.url` ni la excepción completa de `requests` en `api_connector.py`: contienen o exponen la API key. Solo código HTTP o `type(e).__name__`.
- El monitor no sigue redirecciones HTTP (`allow_redirects=False`): reenviar `X-PAN-KEY` a otro host al seguir una redirección expondría la clave fuera del firewall configurado.
- Los secretos nunca van en `config.yaml`, solo referencias `api_key_env`. `.env`, `config.yaml`, `users_gp.db` y `gp_monitor.log*` están gitignored: no los commitees ni los leas para mostrarlos.
- SQL siempre parametrizado (incluidos los `IN (...)` dinámicos con placeholders, como en `db_reader.py`).
- Los ejemplos y fixtures usan IPs y nombres ficticios (`192.168.x`, `10.x`, `fw-*`).

## Verificación
- Hay suite de tests con pytest (`requirements-dev.txt`): `pip install -r requirements-dev.txt` y luego `python -m pytest -q` desde la raíz. Nunca toca la red, `users_gp.db`, `gp_monitor.log` ni `.env` reales, ni abre un puerto real (usa `tmp_path`, `monkeypatch`, `caplog` y el `TestClient` de FastAPI/Starlette; `conftest.py` en la raíz pone el repo en `sys.path` y borra `GP_MONITOR_CONFIG` del entorno en cada test).
- La suite cubre `response_parser.py`, `api_connector.py`, `data_processor.py`, `main.py` y `database.py` (spec 001); `config_reader.resolve_verify`/`unverified_firewall_names` (spec 002); desde la spec 003 también `clock.py`, `retention.py`, el resto de `config_reader.py` (rutas, `GP_MONITOR_CONFIG`, `retention_days`, fase única de arranque) y `db_reader.py`; y desde la spec 004, además, `dashboard.py` (lógica pura, sin BD ni reloj real), las funciones del proceso web en `config_reader.py` (`firewall_names`, `resolve_web_host`, `resolve_web_port`, `validate_web_config`), las cuatro consultas nuevas y la conexión de solo lectura de `db_reader.py`, y `web_app.py` entero (rutas, arranque, estáticos) con el `TestClient`. No hay linter ni CI. `app.py` (Streamlit) se retiró en la spec 004: ya no existe. Lo que sigue sin test automatizado de la interfaz web —color único de las series, resaltado al pasar el cursor, tema oscuro a ojo, tipografía, disposición y juicio estético de la tarjeta/barra de navegación, y la interacción en vivo de los dos alternadores (☰ y la lista de firewalls) y de `Select all` (que no vuelvan a consultar de más ni pierdan la selección)— se verifica a mano levantando `python web_app.py` (RNF-5 de la spec 004).
- El poller necesita firewalls alcanzables. Sin ellos, cada ciclo escribe filas `disconnected` en la BD local. El dashboard web no necesita ningún firewall alcanzable: solo lee lo que el poller ya escribió.

## README desactualizado
- Menciona `LICENSE` y `gp-monitor.service.example`, que no existen en el repo. La unit de systemd solo está dentro del README.
- La nota de "Security Notes" sobre `verify=False` por defecto quedó desactualizada desde la spec 002 (el valor por defecto es verificar, `True`); no se corrigió entonces y la spec 004 tampoco la toca, al no tocarla ningún RF de presentación.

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
