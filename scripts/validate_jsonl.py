"""Check data/training_examples.jsonl: 10 lines, valid JSON, and the right schema."""

import json

import _setup

from app.schemas.details import CustomerDetails

lines = (_setup.ROOT / "data" / "training_examples.jsonl").read_text(encoding="utf-8").splitlines()
assert len(lines) == 10, f"Expected 10 lines, found {len(lines)}"
for number, line in enumerate(lines, 1):
    _, user, answer = json.loads(line)["messages"]
    row = CustomerDetails.model_validate_json(answer["content"])
    print(f"{number:2}  {row.language:8} {row.urgency:7} missing={len(row.missing_fields)}  {user['content'][:70]}")
print("All 10 examples are valid.")
