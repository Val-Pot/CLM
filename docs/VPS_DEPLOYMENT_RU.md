# CLM — инструкция подготовки и деплоя на VPS

## Статус и область
Инструкция относится к CLM MCP/agent pilot, не к браузерному frontend. Она не утверждает, что VPS уже настроен или Docker image собран. На первом этапе разворачивать только CLM. PPAM не включать в Compose без подтверждённого production HTTP runtime и отдельной проверки его auth, persistence и private ingress.

Репозитории: https://github.com/Val-Pot/CLM и https://github.com/Val-Pot/CLM-PPAM
Исходные SHA на момент подготовки: CLM `51d8a4322ebf2b4cf25e2de2282746ced4f173f6`; PPAM `ad4b73f22c3f59c43483a6a4cf0441df51e32a12`. Перед работой перепроверить main и записать фактические SHA.

## Требования к VPS
- Linux VPS, Docker Engine и Docker Compose v2.
- DNS hostname на VPS; входящие TCP 80/443.
- TCP 8765 не доступен из публичной сети.
- Исходящий HTTPS к JWKS/Core Auth.
- Persistent volumes для двух SQLite файлов; защищённый off-host backup.
- До установки обследовать существующие сервисы, порты, volumes и доступные ресурсы.

## Получение кода
```bash
git clone https://github.com/Val-Pot/CLM.git
cd CLM
git fetch origin
git checkout <ПРОВЕРЕННЫЙ_CLM_COMMIT_SHA>
git rev-parse HEAD
git status --porcelain
```
Не деплоить грязный/непроверенный checkout. Не помещать .env, секреты, SQLite базы или backup в Git.

## Конфигурация
Проверить актуальные Dockerfile.server-pilot, docker-compose.server-pilot.yml, Caddyfile.server-pilot, .env.server-pilot.example и requirements-server-pilot.txt. Создать .env на VPS из текущего примера. Заполнить только подтверждённые значения.

TLS: CLM_DOMAIN (hostname без схемы/порта), ACME_EMAIL.
OIDC: CLM_OIDC_ISSUER, CLM_OIDC_AUDIENCE, CLM_OIDC_JWKS_URL и остальные параметры согласно актуальному OIDCConfig.from_env().
Core Auth (только при реальном API): CLM_CORE_AUTH_BASE_URL, CLM_CORE_AUTH_PROVIDER, CLM_CORE_AUTH_TIMEOUT, CLM_TOKEN_SIGNING_SECRET (случайный секрет не менее 32 байт), CLM_TOKEN_ISSUER, CLM_TOKEN_AUDIENCE, CLM_TOKEN_TTL_SECONDS.

Не использовать MockCoreAuthTransport на VPS. Если OIDC или реальный Core Auth не настроены, не открывать MCP endpoint наружу. Секреты не передавать в чат, Git, shell history или логи; ограничить права .env.

## Предварительная проверка
Сначала прочитать scripts/validate_server_pilot_deployment.sh и убедиться, что cleanup не затрагивает реальные volumes. Скрипт требует .env, валидирует Compose, собирает образ, инициализирует временный SQLite volume и запускает targeted tests:
```bash
chmod +x scripts/validate_server_pilot_deployment.sh
./scripts/validate_server_pilot_deployment.sh
docker compose --env-file .env -f docker-compose.server-pilot.yml config --quiet
docker compose --env-file .env -f docker-compose.server-pilot.yml build
```
Не запускать этот скрипт на production host, пока не изучены все его действия.

## Первый запуск на новом пустом volume
Только после проверки, что volume новый и пустой, выполнить однократно:
```bash
docker compose --env-file .env -f docker-compose.server-pilot.yml run --rm clm python -m tools.mcp_server.server_pilot --init
docker compose --env-file .env -f docker-compose.server-pilot.yml up -d
docker compose --env-file .env -f docker-compose.server-pilot.yml ps
docker compose --env-file .env -f docker-compose.server-pilot.yml logs --tail=200 clm
docker compose --env-file .env -f docker-compose.server-pilot.yml logs --tail=100 caddy
```
Инициализация создаёт schema и базовые справочники, но не создаёт реальных Workspace, Project, Users, participants, identity mappings, roles или ACL assignments. Не запускать init на существующей базе.

## Smoke/приёмка
Снаружи проверить HTTPS, валидный TLS, https://<CLM_DOMAIN>/healthz (HTTP 200/status=ok), MCP Streamable HTTP на /mcp, MCP initialize, запрет запросов без токена/с неверным токеном/без scope и недоступность публичного 8765. Внутри проверить healthy containers, логи без секретов, SQLite integrity и persistence после controlled restart. /healthz не доказывает корректность авторизации или бизнес-сценариев.

## Readiness и бизнес-данные
Следовать актуальному docs/DEPLOYMENT_RUNBOOK_RU.md. Readiness проверяет business DB и command journal, Workspace/Project state, process profile, пользователей/участников, ACTIVE identity mappings и эффективные ACL grants. Не создавать эти данные прямым SQL и не подделывать readiness. Без реальных identity mappings и утверждённых участников readiness не должен быть READY.

## Backup
Остановить записи и использовать штатный backup из tools.pilot.operations. Точный синтаксис сверить с актуальным runbook:
```bash
PYTHONPATH=. python -m tools.pilot.operations backup --database <ПУТЬ_К_CLM_DB> --journal <ПУТЬ_К_COMMAND_JOURNAL> --destination <ЗАЩИЩЁННЫЙ_BACKUP_DIR> --quiesced
PYTHONPATH=. python -m tools.pilot.operations verify-backup --manifest <ПУТЬ_К_MANIFEST_JSON>
```
Перенести backup off-host; проверить manifest, SHA-256, SQLite integrity и изолированное восстановление. Business DB и command journal — согласованная пара, не восстанавливать независимо.

## Обновление и rollback
Перед каждым обновлением зафиксировать commit SHA и Docker image ID/tag, проверить schema compatibility, остановить записи, сделать backup пары SQLite файлов, собрать image с pin на commit, выполнить проверенную процедуру и smoke tests. При неудаче вернуть прежний image и согласованную пару данных по заранее отрепетированному плану. Не удалять volumes и не выполнять destructive migration в обычном обновлении.

## PPAM — отдельный этап
До отдельного деплоя подтвердить реальный PHP HTTP entrypoint, private ingress, persistent SQLite DB/schema init, CLM↔PPAM private connectivity, service token/HMAC secrets, проверку verified identity и membership, restart persistence, service-to-service smoke test, backup/restore и отсутствие публичной регистрации API. Пока пункты не подтверждены, PPAM не включать в Compose и не заявлять работающую интеграцию на VPS.

## Данные для подключения
Одним сообщением собрать: VPS IP/hostname; SSH port и username; безопасный способ доступа (без передачи пароля/private key в чат); CLM domain и DNS status; auth provider (OIDC или реальный Core Auth); сведения о критичных сервисах, которые нельзя останавливать. После этого всё равно выполнить read-only инвентаризацию до любых изменений.
