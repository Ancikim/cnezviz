"""Minimal AES compatibility layer for the vendored pyezvizapi.

The upstream package depends on pycryptodome.  Home Assistant already ships
``cryptography`` as a core dependency, so this module exposes the small subset
of the pycryptodome ``Crypto.Cipher.AES`` API that pyezvizapi uses.  Keeping the
shim local avoids bundling a compiled pycryptodome wheel for every architecture.
"""

from __future__ import annotations

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


class _AESContext:
    """Context implementing pycryptodome's encrypt/decrypt methods."""

    def __init__(self, cipher: Cipher) -> None:
        self._encryptor = cipher.encryptor()
        self._decryptor = cipher.decryptor()

    def encrypt(self, data: bytes) -> bytes:
        """Encrypt block-aligned data (CBC/ECB, no padding)."""
        return self._encryptor.update(data)

    def decrypt(self, data: bytes) -> bytes:
        """Decrypt block-aligned data (CBC/ECB, no padding)."""
        return self._decryptor.update(data)


class _AES:
    """Subset of ``Crypto.Cipher.AES`` used by pyezvizapi."""

    block_size = 16
    MODE_ECB = 1
    MODE_CBC = 2

    @staticmethod
    def new(key: bytes, mode: int, iv: bytes | None = None) -> _AESContext:
        """Create an AES cipher context."""
        if mode == _AES.MODE_CBC:
            if iv is None:
                raise ValueError("CBC mode requires an IV")
            cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
        elif mode == _AES.MODE_ECB:
            cipher = Cipher(algorithms.AES(key), modes.ECB())
        else:
            raise ValueError(f"Unsupported AES mode: {mode}")
        return _AESContext(cipher)


AES = _AES
