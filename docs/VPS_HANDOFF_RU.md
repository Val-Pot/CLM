# CLM — передача работы по деплою на VPS

## Назначение
Продолжить подготовку и выполнить пилотный деплой CLM на существующий Linux VPS. Документ фиксирует контекст и ограничения, но не подтверждает сборку или деплой.

## Репозитории и исходные версии
- CLM: https://github.com/Val-Pot/CLM
- PPAM: https://github.com/Val-Pot/CLM-PPAM
- CLM main на момент подготовки: `51d8a4322ebf2b4cf25e2de2282746ced4f173f6` (merge PR #142).
- PPAM main на момент подготовки: `ad4b73f22c3f59c43483a6a4cf0441df51e32a12` (merge PR #19).
Перед работой обязательно перепроверить HEAD обоих main. Пользователь подтвердил слияние CLM PR #141/#142 и PPAM PR #19; закрытые замечания Review 5 не открывать повторно без новых доказательств.

## Цель и границы
Развернуть защищённый CLM MCP/agent pilot для проверки договорного процесса, командного слоя, ACL, экономических операций и сценариев участников. Это не законченный SaaS и не браузерный frontend.

## CLM deployment assets
В CLM main имеются Dockerfile.server-pilot, docker-compose.server-pilot.yml, Caddyfile.server-pilot, .env.server-pilot.example, requirements-server-pilot.txt, scripts/validate_server_pilot_deployment.sh, docs/DEPLOYMENT_RUNBOOK_RU.md, docs/DEPLOYMENT_CHECKLIST_RU.md и tools/mcp_server/server_pilot.py. Предварительная схема: Linux VPS, Docker Engine/Compose v2, Python 3.12, SQLite business DB и отдельный SQLite command journal на persistent volumes, Caddy/TLS. Наружу только 80/443; 8765 внутренний. CLM_PILOT_LOCAL_AUTH=0. Наличие файлов не доказывает успешную сборку или запуск.

## PPAM boundary
PPAM — отдельный PHP 8.2 компонент. В CLM есть tools/mcp_server/ppam_internal_client.py и ppam_gateway.py, но PPAM methods не зарегистрированы как public MCP tools; production HTTP adapter/deployment и identity provisioning/private ingress/secrets/monitoring/rate limiting остаются отдельным gate. Не включать PPAM в Compose, пока не подтверждены HTTP runtime, entrypoint, schema init, persistent DB, auth, private network boundary и smoke test. При отсутствии этих условий разворачивать только CLM MCP pilot.

## Авторизация
Для внешнего запуска необходим реально настроенный OIDC (issuer, audience, JWKS, корректные access tokens) либо действующий Core Auth API с проверенным контрактом. Mock Core Auth — только тестовый эмулятор, не production provider. Не выдумывать домены, issuer, audience, URLs или секреты. Не просить пароли/private keys в чат; секреты вводить на VPS защищённым способом.

## Обязательные ограничения
1. Не менять main напрямую.
2. SQLite — единственная БД пилота; не добавлять MySQL, Redis, Kafka, Kubernetes.
3. Для PHP использовать одну версию 8.2, без матрицы 8.2/8.3/8.4.
4. Не использовать Mock Core Auth на сервере.
5. Не создавать фиктивные Workspace, Project, User, identity mappings, participants, roles или ACL grants.
6. Не очищать и не перезаписывать VPS данные/volumes.
7. Перед обновлением или миграцией — инвентаризация, backup и проверяемый rollback.
8. Не выполнять необратимые действия без подтверждения и backup.
9. Не заявлять о проверках, которые не запускались.

## Статус
Ранее изучены deployment assets и runbook. Docker build и фактический запуск не подтверждены. VPS не обследован; DNS/domain/auth provider не подтверждены; деплой не выполнялся. Исходники брать из GitHub по проверенному SHA, а не из старого ZIP. Старый runbook ссылается на более ранний commit — сверить процедуры с актуальным main.

## Порядок работы
1. Перепроверить HEAD обоих main.
2. Изучить актуальные deployment assets и runbook CLM.
3. Проверить Compose/env/runtime.
4. Выполнить статическую проверку и, если доступен Docker, build, init на временном volume, health и smoke tests без production данных.
5. Сформировать окончательный пакет и SHA-256.
6. Одним сообщением запросить недостающие данные VPS: hostname/IP, SSH user/port и безопасный способ подключения, домен/DNS, auth provider. Секреты не запрашивать.
7. До изменений выполнить read-only инвентаризацию ОС, дисков, RAM, Docker, портов, firewall, сервисов и volumes.
8. Подготовить backup/rollback plan, затем устанавливать CLM по актуальному runbook.
9. Проверить HTTPS, /healthz, MCP initialize, авторизацию, persistence, логи, backup/restore.
10. Не симулировать acceptance с двумя реальными identities фиктивными записями.

## Связанные документы
- docs/DEPLOYMENT_RUNBOOK_RU.md
- docs/DEPLOYMENT_CHECKLIST_RU.md
- docs/CLM_PILOT_OPERATIONS.md
- docs/CLM_SQLITE_MULTI_TENANT_AGENT_SERVER_PILOT.md
- docs/CLM_PPAM_PRODUCTION_INTEGRATION.md
- docs/PPAM_PRODUCTION_CLIENT_BOUNDARY.md
- docs/CLM_CORE_AUTH_API_ADAPTER_PILOT_IMPLEMENTATION_2026-12-30.md
