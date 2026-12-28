"""Run the 8 mandatory cases and write docs/test_results.md from the real results.

    python scripts/run_test_cases.py

It uses the test databases, so your demo data stays as it is. By default it uses the
offline rules. Add --gemini to run the cases with your Gemini key.
"""

import os
import sys

import _setup

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://voice:voice@localhost:5432/voice_agent_test")
os.environ["MONGO_DATABASE"] = "voice_agent_test"
os.environ["LLM_MODE"] = "gemini" if "--gemini" in sys.argv else "offline"

from app.config.settings import get_settings  # noqa: E402
from app.database.seed import reset_demo  # noqa: E402
from app.services.calls import get_call_service  # noqa: E402
from tests.scenarios import SCENARIOS, play  # noqa: E402

reset_demo()
service = get_call_service()
if "--gemini" in sys.argv and service.model.name == "offline-rules":
    sys.exit("No GOOGLE_API_KEY found in .env")

lines, passed = [], 0
for case in SCENARIOS:
    call = play(service, case.customer_id, case.steps)
    evidence = case.check(call, service)
    passed += evidence.passed
    result = "PASS" if evidence.passed else "FAIL"
    print(f"{result}  Case {case.number}: {case.title}")
    said = " → ".join("(silence)" if s is None else f"`{s}`" for s in case.steps)
    lines += [f"## Case {case.number}: {case.title}", "", f"**Result: {result}**", "", "| | |", "|---|---|",
              f"| Customer | {case.customer_id} |", f"| Input | {said} |", f"| Expected | {case.expected} |",
              f"| Actual | {evidence.actual.replace('|', '/')} |", f"| Why it works | {case.explanation} |",
              f"| Path | {' → '.join(p['node'] for p in call['path'])} |", ""]

header = ["# Results of the 8 test cases", "",
          f"**{passed} of {len(SCENARIOS)} passed.** Run on {get_settings().now():%d %b %Y, %H:%M} with language engine `{service.model.name}`.", "",
          "This file is written by `python scripts/run_test_cases.py`. \"Actual\" is read from PostgreSQL, MongoDB and the call itself.", ""]
(_setup.ROOT / "docs" / "test_results.md").write_text("\n".join(header + lines), encoding="utf-8")
print(f"\n{passed}/{len(SCENARIOS)} passed. Report: docs/test_results.md")
sys.exit(passed != len(SCENARIOS))
