"""Write the built-in EXAMPLE detector rules to a JSON file for engineers to review and tune.

  python -m scripts.export_rules [config/rules.json]
Then run the monitor with  --rules config/rules.json
"""
import sys
from pathlib import Path

from detector.config import load_rules, save_rules
from detector.rules import default_rules

if __name__ == "__main__":
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "config/rules.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    save_rules(default_rules(), path)
    print(f"wrote {len(load_rules(path))} rules to {path}")
