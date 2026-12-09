import sys
from getpass import getpass

from argon2 import PasswordHasher

USAGE = """\
Usage: python generate_owner_password_hash.py

Prompt for a new owner password and print an Argon2id hash for
MPA_OWNER_PASSWORD_HASH. --help and -h print this text and do not prompt.
"""


def main() -> None:
    if any(arg in {"-h", "--help"} for arg in sys.argv[1:]):
        print(USAGE, end="")
        raise SystemExit(0)

    password = getpass("New M_P_A owner password: ")
    confirmation = getpass("Confirm password: ")
    if len(password) < 14:
        raise SystemExit("Use at least 14 characters.")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    print("\nCopy this hash to MPA_OWNER_PASSWORD_HASH in .env:\n")
    print(PasswordHasher().hash(password))


if __name__ == "__main__":
    main()
