from getpass import getpass

from argon2 import PasswordHasher


def main() -> None:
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
