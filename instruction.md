Hey! The API has no aggregate view of predictions. Add two read-only endpoints over the history HistoryService persists.

GET /history/stats returns 200 with a stat block {"total", "fake_count", "real_count", "average_confidence"}. fake_count/real_count count records whose prediction is "FAKE"/"REAL" (case-insensitive, trimmed). average_confidence is the numeric confidences' mean, round()ed to 4 places (0.0 when none). Empty history gives all zeros, still 200.

Optional filters combine with AND: start, end (inclusive ISO-8601 datetime bounds; unparseable-timestamp records drop when either is set), prediction ("FAKE"/"REAL"), model (exact match), min_confidence, max_confidence (in 0.0-1.0; records without numeric confidence drop when either is set). Numbers cover survivors; a malformed/inverted bound, out-of-range confidence, bad prediction or unknown group_by gives 400 with {"detail": "..."}.

With group_by "prediction" or "model" the body is instead {"total", "groups": [...]}: one stat block per key, each also carrying "key". A key is "FAKE"/"REAL" for prediction or the model string for model; records with no such key - a non-FAKE/REAL prediction, or a blank/absent model - go under "unknown". Order groups by total descending, then key ascending, with "unknown" always last.

GET /history/stats/trend?bucket=day|week returns 200 with a JSON array, oldest first, of {"bucket_start", "fake_count", "real_count", "average_confidence"} (same counting/averaging as above). bucket_start is "YYYY-MM-DD": the record's date, or the Monday of its week for week. Unparseable-timestamp records are omitted. With fill_gaps "true", it also holds an all-zero bucket for every empty day (or Monday, +7 days) between the earliest and latest populated bucket. bucket must be exactly "day"/"week" and fill_gaps exactly "true"/"false"; else 400 with {"detail": "bucket must be 'day' or 'week'"} or {"detail": "fill_gaps must be 'true' or 'false'"}.

Keep /, /health and /predict working unchanged; fix app import if it is currently broken.

IMPORTANT: Please work on this in a new branch from main and commit everything when you are done.
