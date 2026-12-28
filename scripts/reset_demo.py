"""Delete all data and load the mock data for tomorrow.   python scripts/reset_demo.py"""

import _setup  # noqa: F401

from app.config.settings import get_settings
from app.database.seed import reset_demo

reset_demo()
print(f"Done. 10 visits, 3 technicians and 4 waiting customers are ready for {get_settings().tomorrow()}.")
