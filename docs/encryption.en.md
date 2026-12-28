# Encryption

The database of a private instance is encrypted from its first byte, and so are its write-ahead log and its backups. The demo holds only made-up records and is not encrypted.

## How it opens

- The database is encrypted with a random key. That key is never written to a file as it is. `keys.json` only holds locked copies, which open with your **password** or your **recovery key**.
- LIFE-OS is locked when it starts. Signing in once, on the web or on the phone, unlocks it until it stops. Before that no AI, device or phone can read anything.
- The one-time setup key only opens the empty database. Making your account encrypts it again with a new key, so the setup key opens nothing after that.
- The recovery key is shown once, at setup or when older data is first encrypted. **If you lose both the password and the recovery key, nobody can open the data, and that includes LIFE-OS.** If you did not confirm that you wrote it down, the next sign-in on the web shows a new one and the old one stops working.

If you forget the password or the user name, or want a new recovery key, stop the service and run:

```bash
uv run --locked python -m app.backup new-password ../life-os-private
uv run --locked python -m app.backup new-recovery-key ../life-os-private
```

Both commands refuse to start while LIFE-OS runs on the same data, and LIFE-OS does not start while they run. This relies on the file `in-use.lock` in the `instance` folder. Do not delete it while LIFE-OS runs. They encrypt the whole database again with a new key and show a new recovery key and your user name. `new-password` also signs every browser and phone out. A large database takes a while and needs free space of about its own size. If the power fails halfway, one of the two passwords still opens it: try the new one, then the old one.

Earlier backups do not change. They still open with the password and recovery key of their time, but nothing from them opens the present database. If an old password or recovery key may have leaked, delete the old backups as well.

If `keys.json` is lost or damaged, use a backup. If you have not run either command since that backup, you can also save the newer data: stop LIFE-OS, put the `keys.json` of the backup beside the present database, run `app.backup save` and restore that copy. Signing in directly with a `keys.json` from a backup is refused.

Data from before encryption is not changed. After the upgrade, the old directory and older backups are still readable by anyone. Delete them yourself once you have checked the new copy.

## What it does and does not stop

It stops someone who gets hold of the computer, the disk or a backup, and a program or AI that goes around **AI 授权** (AI access) and reads the database file directly.

It does not stop a program that runs under the **same computer account** as LIFE-OS while LIFE-OS is unlocked. Such a program may take the key from memory or record the password as you type it. Run the AI under a different computer account, or run LIFE-OS under its own account or in a container, to stop that.

LIFE-OS turns crash dumps off where the system allows it. The system may still write memory to disk as swap or when the computer hibernates, and that can include the key. Use full-disk encryption as well to cover that.

The database uses [SQLCipher](https://www.zetetic.net/sqlcipher/) (AES-256). The locks on the key use scrypt and AES-GCM. No outside security expert has reviewed this design yet.
