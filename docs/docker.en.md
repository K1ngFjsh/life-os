# Run LIFE-OS with Docker

[简体中文](docker.md) | English · [Back to the README](../README.en.md)

Use Docker with Linux containers and Docker Compose v2. Run the commands from the repository root. The first build downloads the Python base image, uv and the locked dependencies.

## Explore the seven modules

```bash
docker compose up --build demo
```

Open the [local demo](http://127.0.0.1:8000). Take a fictional bottle out of the cellar and check the new stock count on the dashboard. Press Ctrl+C to stop the demo. The next start generates a fresh set of fictional records.

## Create a private instance

```bash
docker compose up --build -d --wait private
docker compose exec private cat /data/instance/setup-key.txt
```

Open the [private instance](http://127.0.0.1:8001). On the setup page, enter the one-time code from your terminal. Choose a username and a password of at least 12 characters. The code expires as soon as you claim the instance. The service logs show only the path to the code file.

The private instance starts with an empty database and stores records in the Compose project's `private-data` volume. The demo uses temporary storage. Each service has its own container network. Docker publishes both ports on `127.0.0.1` only. For a remote server, use an SSH tunnel to forward server port 8001 to local port 8001.

## Back up, update and restart

Once you have claimed the instance, create a backup inside the running container and copy it to a secure directory outside the repository. Use a new directory name for each backup. The command asks for your password. Verify the copy before recreating the container.

```bash
docker compose exec private python -m app.backup save /data /tmp/life-os-backup-01
docker compose cp private:/tmp/life-os-backup-01 ../life-os-backup-01
```

After updating the code, rebuild from the same directory with the same Compose project name. Compose uses the directory name by default. Changing the directory or project name can select a new, empty volume. Removing the named volume deletes the data it contains.

```bash
docker compose up --build -d --wait private
```

After every restart, open the page and sign in once with your password. The database is [encrypted](encryption.en.md), and no AI or phone can use it before that.

If the new version says the data comes from an older version, the volume is left unchanged but the service will not start. Restore your backup to a new directory as described below, which upgrades the copy, and start it with Python.

Run `docker compose stop private` to stop the private instance. To recover a backup, follow the [backup and restore instructions](../README.en.md#backup-restore--upgrades) to restore into a fresh directory and start that instance with Python.
