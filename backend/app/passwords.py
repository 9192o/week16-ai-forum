import hashlib
import hmac
import secrets


def _derive_scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _derive_scrypt(
        password=password,
        salt=salt,
    )

    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False

    algorithm, salt_hex, digest_hex = parts
    if algorithm != "scrypt":
        return False

    try:
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except ValueError:
        return False

    if not salt or not expected_digest:
        return False

    actual_digest = _derive_scrypt(
        password=password,
        salt=salt,
    )

    return hmac.compare_digest(actual_digest, expected_digest)
