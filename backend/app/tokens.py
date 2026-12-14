"""Create a desk access token.

    python -m app.tokens new amina

Prints the token once (give it to that person privately) and the line to add to
KWELI_DESK_TOKENS. Only the hash is stored on the server.
"""

import secrets
import sys

from .security import hash_token


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] != "new" or not argv[2].isidentifier():
        print("Usage: python -m app.tokens new <label>   (label: letters, digits, underscore)")
        return 2
    label = argv[2]
    token = secrets.token_urlsafe(32)
    print(f"Token for {label} (shown once, share privately):\n  {token}\n")
    print(f"Add to KWELI_DESK_TOKENS:\n  {label}:{hash_token(token)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
