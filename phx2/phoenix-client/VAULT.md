# Local client vault

- The CLI asks for a passphrase rather than using a built-in value. Use a strong,
  unique passphrase and keep it available for recovery; it is not sent to the server.
- New saves use envelope version 2: AES-256-GCM, fresh 16-byte salt, fresh 12-byte
  nonce, fixed PBKDF2-HMAC-SHA256 with 600,000 iterations, and version-specific
  associated data. An envelope includes all the public decryption parameters.
- Former unversioned AES-GCM envelopes can be opened with their original passphrase,
  using the salt embedded in the envelope and their original 200,000 iterations.
  The old sidecar salt file is not used or deleted. New saves create v2 envelopes.
- Backups are transferable to another device with the same passphrase. A failed
  authentication or malformed envelope is an error and does not replace local state.
  Saves use temporary encrypted files and atomic replacement.
- Sync state hashes are SHA-256 digests of the encrypted envelope, not of private
  plaintext. They are identifiers, not a substitute for authenticated decryption.
- This change does not convert the separate Fernet implementation under phoenix-core,
  and does not modify existing stored backups or server data. Back up files before
  adopting the new client; older clients cannot decrypt v2 envelopes. Vaults created
  with the former hardcoded demo passphrase should be treated as insecure and recovered
  locally before re-encrypting with a new strong passphrase.
- Device OS permissions, passphrase protection/rotation UI, secure sharing, conflicting
  multi-device updates, and prevention of backup rollback still need dedicated review.
