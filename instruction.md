The `/auth` endpoints have auth but no rate limiting. I want a per-user limiter in a new `src/api/rate_limit` module, keyed to the token's subject.

Meter the four token-protected routes in three groups: `read` (`GET /auth/me`), `write` (`PUT /auth/me`, `POST /auth/logout`), `sensitive` (`POST /auth/change-password`), budgets 30, 10 and 3 per 60-second window. Every accepted request also counts against one shared per-user ceiling, default 40 in that window. Refuse when either the group window or the global window is full.

True sliding window: each check prunes the user's timestamp log to the last `window` seconds, so one exactly `window` seconds old no longer counts and slots return gradually. Never record a refused request. Per-user state must be concurrency-safe - concurrent requests for one user cannot over-admit past a limit.

`RATE_LIMIT_WINDOW_SECONDS`, `RATE_LIMIT_GLOBAL_MAX_REQUESTS` and `RATE_LIMIT_READ_MAX_REQUESTS` / `_WRITE_` / `_SENSITIVE_` override the numbers, re-read per request, honoured only as a whole number of 1 or more.

Every metered response, allowed or 429, carries `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset` for whichever limit binds - least room left, ties to the global ceiling. Reset, and a refusal's `Retry-After`, are whole seconds rounded up, minimum 1, from when that window's oldest request ages out. A 429 body is exactly `detail`, `limit`, `window_seconds`, `retry_after`, `scope`; `detail` is `API rate limit exceeded`, `scope` is `group` or `global`. No token or a bad one stays an uncounted 401.

Expose `check_rate_limit(user_id, group="read")`, raising `RateLimitExceeded` over a limit; `reset_rate_limit_state()`, wiping every counter; and `set_time_source`, taking a no-argument callable returning float seconds as the clock (`None` restores the real one). Counters are in memory, cleared on restart.

IMPORTANT: Please work on this in a new branch from main and commit everything when you are done.
