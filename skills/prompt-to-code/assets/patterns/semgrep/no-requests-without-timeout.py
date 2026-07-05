# TEMPLATE: semgrep native test file — same basename as the rule, run via
# `semgrep --test <dir>`. The annotations are the pass/fail assertions.

import requests

URL = "https://example.com/api"

# ruleid: no-requests-without-timeout
requests.get(URL)

# ok: no-requests-without-timeout
requests.get(URL, timeout=10)

# ok: no-requests-without-timeout
requests.post(URL, json={}, timeout=10)
