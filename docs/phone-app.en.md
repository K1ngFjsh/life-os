# Use LIFE-OS from the phone app

[简体中文](phone-app.md) | English · [Home](../README.en.md)

The phone app can read and change the seven starter modules, the closet and training. It can also put suggestions from photos, speech and an AI into **待确认** (To confirm). A suggestion is stored in a module only after you confirm it on the phone.

## Sign in

1. Start a private instance on your computer and claim the account. The demo has no app sign-in.
2. In the app, enter the HTTPS address of your LIFE-OS, your username and your password.
3. The phone then keeps a key of its own. LIFE-OS stores only its digest. After 60 days without a connection you sign in again.

This key can read and change all of these modules, health data such as training included, so never give it to an AI. AI assistants use a different kind of key. See [AI access](ai-access.en.md).

## Let the phone reach this computer

LIFE-OS listens on `127.0.0.1` only, so a phone cannot connect directly. Put an HTTPS proxy on the same computer and start LIFE-OS with the same address:

```bash
uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001 --public-origin https://your-address
```

With `--public-origin` set, open that HTTPS address in the browser on your computer too.

If you have a domain, use the [Caddy example in the README](../README.en.md#running-on-a-linux-server-with-https). For private use without a public port, Tailscale Serve is one way:

1. Install Tailscale on the computer and the phone, and sign in to the same account.
2. On the DNS page of the Tailscale admin console, turn on MagicDNS and HTTPS certificates. Certificates publish the computer's name and the network's name in a public log, so keep private details out of them.
3. On the computer, run:

```bash
tailscale serve --bg 8001
tailscale serve status
```

4. Pass the `https://computer.network.ts.net` address that `status` shows to `--public-origin`, restart LIFE-OS, and enter it in the app.

To stop, run `tailscale serve reset`. It clears every Serve setting on that computer. Do not use `tailscale funnel`, which opens the address to the whole internet.

These commands were checked against the official Tailscale documentation ([Serve](https://tailscale.com/docs/features/tailscale-serve), [command reference](https://tailscale.com/docs/reference/tailscale-cli/serve), [HTTPS](https://tailscale.com/kb/1153/enabling-https)). We have not tested them on a real Tailscale network.

## Which day is "today"

Reminders, card due dates and visits use the time zone of the computer LIFE-OS runs on to decide which day is today. With Docker the default is Hong Kong (`Asia/Hong_Kong`). Elsewhere, set `TZ` before starting, or put it in a `.env` file in the repository root:

```bash
TZ=Europe/London docker compose up --build -d --wait private
```

Without Docker, LIFE-OS follows the system's time zone. Many cloud servers use UTC, where it is still yesterday until 8 in the morning in Hong Kong. On Linux or macOS start it like this, or change the system's time zone:

```bash
TZ=Asia/Hong_Kong uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001
```

Write the zone as `Asia/Hong_Kong`. The system does not report a wrong name. It uses UTC instead.

## If you lose the phone

On your computer, open **AI 授权** (AI access), find **登录了应用的手机** (phones signed in to the app) and press **退出这台手机** (sign this phone out). Its next connection is refused. Offline data already on the phone cannot be recalled, so also lock or erase the phone with its maker's tools.

## Change history

Every change made from the phone leaves a record, including what was there before. What to bring on a trip is the exception: only the current list is kept. Deleted content therefore stays in the database and in later backups. Of the web pages, only changes to the closet are in this history.

A change and its record are written together. After a power cut or a lost connection you have both or neither. If the phone sends the same request again, it is not applied twice.

## Upgrade older data to format 6

The phone app, the closet and training plans need the new data format. The upgrade happens in a restored copy and leaves the old directory unchanged. Stop the old service first, then run:

```bash
uv run --locked python -m app.backup save ../life-os-private ../life-os-backup-04
uv run --locked python -m app.backup restore ../life-os-backup-04 ../life-os-encrypted
uv run --locked python -m app.server serve --data-dir ../life-os-encrypted --port 8001
```

Formats 1 to 6 all upgrade directly. Existing records are linked into the [knowledge map](knowledge-map.en.md) automatically. AI keys and phone sign-ins are not carried over. Issue new keys and sign in again.

The restored database is encrypted. Both commands ask for your password, and the first shows a recovery key once. Write it down. The old directory is not encrypted. When you have checked the new one, delete the old directory and old backups yourself.

Keep the same address for the new directory, so that the phone keeps changes it has not sent yet. After LIFE-OS restarts, the phone asks you to sign in again. That sign-in also unlocks the database.

**To go back**, stop the service, return to the old code and start it with the original directory. Anything added after the upgrade is not in that directory, and the old version cannot open the encrypted database.
