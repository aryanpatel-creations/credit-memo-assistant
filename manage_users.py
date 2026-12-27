"""
manage_users.py - create web-app users.

  python manage_users.py demo                      # one user per role; random passwords printed ONCE
  python manage_users.py add <username> <role>     # asks for the password
  python manage_users.py reset <username>          # asks for a new password
Roles: rm, analyst, officer, admin, auditor   (two admins are needed for policy maker-checker)
"""
import getpass
import secrets
import sys
from pathlib import Path

import security
from store import audit
from store.db import connect

ROOT = Path(__file__).parent


def main(argv):
    conn = connect(ROOT)
    if not argv:
        print(__doc__)
        return
    if argv[0] == "demo":
        print("Demo users (write these down - they are not stored anywhere in plain text):")
        for name, role in [("rm1", "rm"), ("analyst1", "analyst"), ("officer1", "officer"), ("admin1", "admin"),
                           ("admin2", "admin"), ("auditor1", "auditor")]:
            pw = secrets.token_urlsafe(12)
            try:
                security.create_user(conn, name, pw, role)
                audit.append(conn, "manage_users", "user_created", None, {"user": name, "role": role})
                print(f"  {name:<10} {role:<8} {pw}")
            except Exception as e:
                print(f"  {name}: {e}")
    elif argv[0] == "add":
        pw = getpass.getpass("Password (10+ characters): ")
        security.create_user(conn, argv[1], pw, argv[2])
        audit.append(conn, "manage_users", "user_created", None, {"user": argv[1], "role": argv[2]})
        print("created")
    elif argv[0] == "reset":
        security.set_password(conn, argv[1], getpass.getpass("New password: "))
        audit.append(conn, "manage_users", "password_reset", None, {"user": argv[1]})
        print("reset")


if __name__ == "__main__":
    main(sys.argv[1:])
