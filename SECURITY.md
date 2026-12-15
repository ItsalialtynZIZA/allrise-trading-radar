# Security policy

## Public / private boundary
This repository contains source and public market/news observations only. Assume everything committed here is permanently visible. Never commit exchange API credentials, passwords, access tokens, account balance, positions, personal settings or private hosting credentials.

- The dashboard uses public market endpoints only; never enable order or account endpoints.
- Static inputs are rendered as text; no untrusted HTML, dynamic code evaluation or third-party scripts.
- Market requests use HTTPS, fixed provider hosts, bounded responses and timeouts. Invalid, missing or stale values are not treated as signals; the fallback spot source is labelled separately.
- GitHub Actions uses public Git fetch at the exact workflow SHA, no third-party action dependencies. PR tests are read-only; scheduled snapshot execution is restricted to the owner repository's default branch, with one job at a time. Only the final publishing step receives an ephemeral GitHub token, scoped to repository contents. It writes to a dedicated data branch.
- Never run untrusted fork code with a write token or secrets. Do not enable pull_request_target for arbitrary PR code.
- Use 2FA/passkeys, review repository access and GitHub security alerts. Keep default branch protected: no force-push/deletion, test every PR. Do not reuse account credentials.
- Do not expose the example localhost HTTP server to the internet. A production private deployment needs authenticated HTTPS access and server-side authorization.
- The market feed is informational, not an order execution or custody system.

## Report an issue
Use GitHub's private vulnerability reporting if enabled. Avoid disclosing a complete exploit or real credentials publicly. For an accidentally disclosed secret, revoke/rotate it immediately rather than relying on deletion.

No system is perfectly secure; these controls reduce risk but do not certify the project against every attack.

## Локальный монитор
- Запускается как обычный пользователь, без прав администратора, без зависимостей и без секретов.
- Слушает только 127.0.0.1; отклоняет чужой Host и Origin, не разрешает POST, выдачу произвольных файлов, директории и внешние встраивания.
- В сети только публичные рыночные GET-запросы, журнал локальный, запись атомарная и ограничена 100 событиями.
- При недоступности Binance или истечении времени свежести не маскирует ошибку данными другой биржи.
- Не использовать пользовательскую машину в качестве self-hosted runner публичного репозитория. Не перенаправлять порт локального монитора на внешнюю сеть.

### Windows Task Scheduler

Установка использует только текущую учётную запись, InteractiveToken и LeastPrivilege. Не запрашивает логин, пароль, токены, права администратора, не добавляет исключений Microsoft Defender и не открывает порт в брандмауэре. Задача получает фиксированный локальный путь к Python и файлу программы, не исполняет скачанные команды. При обнаружении задачи с неожиданными настройками установщик отказывается изменять её. Разрешение на автозапуск выражается запуском установщика пользователем; его можно отключить или удалить отдельно, не теряя историю.
