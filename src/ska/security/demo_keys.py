"""Local demonstration API keys.

These keys are published in the README so a developer can try the stack
without generating secrets. They are for a local demo only. Do not use them
on a shared or public network. Set SKA_DISABLE_DEMO_KEYS=1 and provide
data/api_keys.yaml (or insert your own hashes) before any real deployment.
"""

from __future__ import annotations

# (key_id, team, raw key). The raw key is the test key name itself.
# These are local demonstration values, not production credentials.
DEMO_KEYS: tuple[tuple[str, str, str], ...] = (
    ("hr_key", "hr", "hr_key"),
    ("finance_key", "finance", "finance_key"),
    ("general_key", "general", "general_key"),
)
