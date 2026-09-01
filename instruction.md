The `/auth` endpoints have no rate limiting. Add a per-user limiter in `src/api/rate_limit`, keyed to the token subject.

Meter the token-protected routes in three groups: `read` is `GET /auth/me`; `write` is `PUT /auth/me` and `POST /auth/logout`; `sensitive` is `POST /auth/change-password`. Defaults: 30, 10 and 3 per group per 60-second sliding window. Each accepted request also counts against one per-user global ceiling, default 40. Refuse when either that group's window or the global window is full. The other `/auth` endpoints (register, login, refresh, forgot/reset-password) and public routes are never metered or given those headers; a missing or bad token is an uncounted 401.

It slides: each check prunes the user's timestamp log to the last `window` seconds, so one exactly `window` old drops out and slots free gradually. A refused request consumes neither budget. Per-user state must be concurrency-safe - concurrent requests for one user cannot over-admit.

`RATE_LIMIT_WINDOW_SECONDS`, `RATE_LIMIT_GLOBAL_MAX_REQUESTS` and `RATE_LIMIT_<GROUP>_MAX_REQUESTS` (GROUP is `READ`, `WRITE` or `SENSITIVE`) override the numbers, re-read per request; a value that isn't a whole number of 1 or more is ignored.

Every metered response, 429s included, carries `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset` for the binding limit - the group or global limit with less remaining (ties: global). `Reset` and a 429's `Retry-After` are whole seconds, rounded up, min 1, until that window's oldest request ages out; a 429's `Remaining` is 0. Its JSON body is exactly `detail`, `limit`, `window_seconds`, `retry_after`, `scope`, where `detail` is `API rate limit exceeded` and `scope` is `group` or `global`.

Expose `check_rate_limit(user_id, group="read")` - raises `RateLimitExceeded` (with `retry_after`/`limit`/`window_seconds`/`scope`) over a limit, `ValueError` for an unknown group; `reset_rate_limit_state()`, wiping every counter; and `set_time_source(fn)` installing a no-arg float-seconds clock (`None` = real). Counters are in-memory.

IMPORTANT: Please work on this in a new branch from main and commit everything when you are done.
