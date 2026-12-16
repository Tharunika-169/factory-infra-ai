"""Add a person who may use the report page.   python -m scripts.add_user alice --role approver"""
import argparse

from agents.users import ROLES, UserStore

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("name")
ap.add_argument("--role", choices=ROLES, default="viewer")
ap.add_argument("--file", default="data/users.json")
a = ap.parse_args()
token = UserStore(a.file).add(a.name, a.role)
print(f"Created {a.role} '{a.name}'. Their token (shown only once, give it to them privately):\n{token}")
