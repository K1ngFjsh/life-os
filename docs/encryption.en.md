# Encryption

The database of a private instance is encrypted from its first byte, and so are its write-ahead log and its backups. The demo holds only made-up records and is not encrypted.

## How it opens

- The database is encrypted with a random key. That key is never written to a file as it is. `keys.json` only holds locked copies, which open with your **password** or your **recovery key**.
- LIFE-OS is locked when it starts. Signing in once, on the web or on the phone, unlocks it until it stops. Before that no AI, device or phone can read anything.
- The recovery key is shown once, at setup or when older data is first encrypted. **If you lose both the password and the recovery key, nobody can open the data, and that includes LIFE-OS.**

If you forget the password or want a new recovery key, stop the service and run:

```bash
uv run --locked python -m app.backup new-password ../life-os-private
uv run --locked python -m app.backup new-recovery-key ../life-os-private
```

Earlier backups do not change. They still open with the password and recovery key of their time. If the old password may have leaked, delete the old backups as well: an old backup together with its old password can also open the present database.

## What it does and does not stop

It stops someone who gets hold of the computer, the disk or a backup, and a program or AI that goes around **AI 授权** (AI access) and reads the database file directly.

It does not stop a program that runs under the **same computer account** as LIFE-OS while LIFE-OS is unlocked. Such a program may take the key from memory or record the password as you type it. Run the AI under a different computer account, or run LIFE-OS under its own account or in a container, to stop that.

The database uses [SQLCipher](https://www.zetetic.net/sqlcipher/) (AES-256). The locks on the key use scrypt and AES-GCM. Nobody independent has reviewed this design yet.
