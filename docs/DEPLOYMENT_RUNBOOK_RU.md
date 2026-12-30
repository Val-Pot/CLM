# CLM SQLite Server Pilot — операторское руководство

Цель: развернуть защищённый MCP-сервер на Linux/Docker, проверить конфигурацию, инициализацию SQLite, HTTP/MCP, readiness пилотного проекта и резервное восстановление.

Исходная точка: репозиторий Val-Pot/CLM, commit 56a98e021b997a3c6a6b6d1ea61a247e25ada632 (merge PR #91). Перед обновлением используйте явно утверждённый commit/release, а не произвольный HEAD.

## 1. Состав и границы

Docker image собирается из полного Git checkout (COPY . /app). Операторский ZIP не является исходным кодом приложения. В репозитории находятся Docker/Compose/Caddy, зависимости, OIDC verifier, SQLite schema, ACL manifests, readiness/backup/restore tooling и тесты.

Это MCP/agent pilot, не browser frontend и не полный production SaaS. SQLite рассчитан на умеренную нагрузку и ограниченную конкуренцию записи. MySQL не используется.

## 2. Требования

- Linux host, Docker Engine и Docker Compose v2.
- DNS A/AAAA для отдельного hostname.
- Входящие TCP 80/443; UDP 443 необязателен.
- Исходящий HTTPS к JWKS endpoint.
- Постоянные Docker volumes и защищённое off-host backup storage.
- Порт 8765 не открывать наружу.

### Windows: ACL каталога хранения

Основной server-hosted deployment выше рассчитан на Linux/Docker. Если локальный пилот или Evidence storage запускается непосредственно на Windows, POSIX mode 0600 там не обеспечивает защиту: временные и итоговые файлы наследуют Windows ACL каталога хранения.

До запуска:
- выберите отдельный каталог хранения, не общий временный каталог и не пользовательскую папку;
- через свойства каталога → **Безопасность** оставьте доступ только служебной учётной записи процесса, SYSTEM (если требуется эксплуатацией Windows) и локальным администраторам;
- удалите широкие разрешения для обычных Users/Everyone и проверьте наследование ACL для дочерних файлов и каталогов;
- проверьте итог командой `icacls "C:\\path\\to\\evidence-storage"` и убедитесь, что у посторонних учётных записей нет доступа;
- ограничьте ACL до запуска пилота и после изменения учётной записи службы.

Не считайте этот шаг выполненным автоматически приложением: Windows ACL каталога хранения настраивает и проверяет оператор.

## 3. Получение исходников

    git clone https://github.com/Val-Pot/CLM.git
    cd CLM
    git checkout 56a98e021b997a3c6a6b6d1ea61a247e25ada632
    git status --short

Checkout должен быть чистым. Не включайте секреты или реальные SQLite базы в Git/image.

## 4. Авторизация агентов: Core Auth и OIDC

Сервер сохраняет существующий OIDC verifier. Дополнительно доступен серверный Core Auth login, если задан `CLM_CORE_AUTH_BASE_URL`.

Для Core Auth:
- `CLM_CORE_AUTH_BASE_URL` — HTTPS base URL существующего Core API, на котором доступны POST `/auth`, `/token`, `/user/authorized`, `/logout`;
- `CLM_CORE_AUTH_PROVIDER` — стабильный идентификатор данного Core instance;
- `CLM_TOKEN_SIGNING_SECRET` — отдельный случайный секрет CLM не менее 32 байт;
- `CLM_TOKEN_ISSUER`, `CLM_TOKEN_AUDIENCE`, `CLM_TOKEN_TTL_SECONDS` — параметры собственного CLM bearer token.

Агент отправляет логин/пароль только на `POST /auth/core/login` по HTTPS с JSON полями `login`, `password` и необязательным `type`. Сервер обращается к Core server-to-server, затем проверяет точную пару (provider, subject) в `external_identity_mappings`. Если точная привязка уже существует и ACTIVE, выдаётся CLM access token со scopes `clm:mcp clm:register`. Если привязки ещё нет, выдаётся только `clm:register`: этот токен разрешает исключительно атомарную саморегистрацию первого Project, в ходе которой создаются CLM User и exact identity mapping. Такой токен не проходит MCP-аутентификацию. Если существующая привязка или User отключены, регистрационная транзакция отклоняет запрос без изменения данных. Core `token` и `u_hash` клиенту CLM не возвращаются и в MCP не передаются.

При первом входе CLM User и mapping не создаются до запроса регистрации. Пользователь с registration-only token должен вызвать `POST /registration/project`; транзакция создаёт User и mapping по точной паре provider/subject вместе с первым Project. Совпадение email не является основанием для привязки. Если mapping уже существует, он должен быть ACTIVE; отключённая привязка не может быть восстановлена через саморегистрацию. Проверка ACTIVE mapping и User выполняется и при повторе запроса с тем же `Idempotency-Key`: старый ключ не обходит последующее отключение учётной записи.

OIDC остаётся доступным параллельно. Для OIDC требуются HTTPS issuer, audience, HTTPS JWKS и асимметричная подпись. Не используйте ID token как bearer token.

Проверьте точный Core base URL и контракт endpoints на тестовом Core instance до выдачи оператору. Нельзя считать совместимость подтверждённой только по mock-тестам.

## 5. Проверка пакета

    chmod +x scripts/validate_server_pilot_deployment.sh
    ./scripts/validate_server_pilot_deployment.sh

Скрипт проверяет Compose config, собирает image, создаёт временный volume, выполняет штатную --init на пустой SQLite базе, проверяет integrity и запускает OIDC/readiness/backup/restore unit tests. Временные ресурсы удаляются.

Это не проверка реального IdP, DNS, публичного HTTPS или внешнего acceptance.

## 6. Развёртывание

    docker compose --env-file .env -f docker-compose.server-pilot.yml config --quiet
    docker compose --env-file .env -f docker-compose.server-pilot.yml build
    docker compose --env-file .env -f docker-compose.server-pilot.yml run --rm clm python -m tools.mcp_server.server_pilot --init
    docker compose --env-file .env -f docker-compose.server-pilot.yml up -d
    docker compose --env-file .env -f docker-compose.server-pilot.yml ps
    docker compose --env-file .env -f docker-compose.server-pilot.yml logs --tail=200 clm
    docker compose --env-file .env -f docker-compose.server-pilot.yml logs --tail=100 caddy

Важно: --init запускается только один раз на новом пустом volume. Он создаёт схему и базовые справочники, но не создаёт Workspace, Project, пользователей, участников, mappings, process profile и назначения ролей.

Проверить:
- https://CLM_DOMAIN/healthz → HTTP 200 и JSON status=ok;
- валидный TLS;
- MCP Streamable HTTP initialize на https://CLM_DOMAIN/mcp;
- приложение доступно через reverse proxy;
- порт 8765 недоступен снаружи;
- данные сохраняются после restart.

Не обходите OIDC ошибку включением CLM_PILOT_LOCAL_AUTH=1.

## 7. Подготовка пилотных данных и readiness

Подготовка Workspace/Project/User/participants/identity mappings/process profile/roles должна выполняться отдельной утверждённой процедурой через предусмотренные application boundaries. Не заполняйте бизнес-таблицы прямым SQL.

При наличии UUID проекта, Founder и Contributor запустите read-only readiness:

    PYTHONPATH=. python -m tools.pilot.operations check \
      --database /path/to/clm.sqlite \
      --journal /path/to/command-journal.sqlite \
      --project-id PROJECT_UUID \
      --founder-user-id FOUNDER_USER_UUID \
      --contributor-user-id CONTRIBUTOR_USER_UUID

Exit code 0 = READY; 2 = BLOCKED. Проверяются integrity обеих баз, таблицы, Workspace/Project, profile, активные участники и User, active identity mappings и effective approved ACL grants. Команда ничего не меняет.

## 8. Backup и restore rehearsal

Остановите сервер и прекратите все записи:

    docker compose --env-file .env -f docker-compose.server-pilot.yml stop clm

Создайте согласованную пару backup-файлов одной командой:

    PYTHONPATH=. python -m tools.pilot.operations backup \
      --database /path/to/clm.sqlite \
      --journal /path/to/command-journal.sqlite \
      --destination /secure/off-host-staging \
      --quiesced

Команда создаёт timestamped directory с business DB, command journal и manifest с SHA-256/размерами. Перенесите каталог в защищённое off-host хранилище.

Проверка hash, SQLite integrity, foreign keys и изолированного restore:

    PYTHONPATH=. python -m tools.pilot.operations verify-backup \
      --manifest /secure/off-host-staging/clm-pilot-backup-TIMESTAMP/manifest.json

Проверка не перезаписывает рабочие файлы. Реальное восстановление выполнять только парой файлов в отдельный volume/path; затем повторить readiness и согласовать cutover. Нельзя восстанавливать business DB и journal независимо.

## 9. Внешний acceptance gate

До подключения реального участника пройти все пункты в docs/CLM_SQLITE_MULTI_TENANT_AGENT_SERVER_PILOT.md: два реальных access tokens, MCP initialize/list/call по HTTPS, registration/invitation/claim/approval, полный Agreement/work/settlement lifecycle, межпроектные запреты, отказ для неверных токенов/scopes/unmapped identity, restart persistence и restore в чистый volume.

CI и Docker smoke test не заменяют реальную проверку IdP и внешнего HTTPS.

## 10. Откат

До обновления зафиксируйте commit/image tag, .env без секретов и backup pair. Остановите сервис. Восстанавливайте предыдущую проверенную версию вместе с согласованной парой SQLite файлов. Сначала проверьте копии, не перезаписывая рабочие volumes.

Статус: runbook описывает процедуру. Развёртывание, настройка IdP/DNS, подготовка реальных данных и production cutover автоматически не выполняются.
