# LIFE-OS

[简体中文](README.md) | English

## A Self-Hosted Personal Database for AI Assistants

**AI evolves. Your data stays yours.**

When you switch AI assistants, should you have to explain your next trip, your restaurant wish list, and which bills you’ve already paid all over again?

LIFE-OS organizes those records by date, place, and status in a SQLite database on your own computer or server. Your records stay with you when you change models. The goal is to let you choose what an assistant can read and revoke that access at any time.

**Available today** · Enter and look up records in the web app and back up your database. You don’t need API keys or an account with the maintainer. AI assistants can [query the modules you share, read-only](docs/ai-access.en.md). Everything is off by default.

**[Try it in your browser](https://k1ngfjsh.github.io/life-os/demo/?lang=en)** · [Watch the 30-second tour](https://k1ngfjsh.github.io/life-os/tour.mp4) · [Run with Docker](#quick-start) · [Build a module](docs/modules.en.md)

Try completing a reminder and check the dashboard. The demo uses fictional data, needs no sign-in, and resets on reload.

<p align="center"><img src="docs/scene.gif" alt="Animated pixel scene"></p>

### One trip, three modules, one question

> What do I need to do while I’m away, and which cards haven’t I marked as paid?

Suppose Travel shows a trip from June 10 to 14. Reminders has an appointment to confirm by June 12. In Credit Cards, your Camellia card is due on June 13 and has no payment recorded for this cycle.

Today you can check those three modules yourself. With your permission, a future assistant could use the trip dates to find open reminders and card payments due while you’re away. Its answer might look like this.

> Confirm your appointment by June 12. Your Camellia card is due June 13, and you haven’t marked it as paid in LIFE-OS.

This example is fictional. Payment status comes from your entries. LIFE-OS doesn’t check your bank account.

### How an assistant could use your records

```mermaid
flowchart TD
    M["Seven starter modules"] --> D[("Your SQLite database")]
    X["Personal or community modules"] --> D
    D --> P["Read-only access by module"]
    P --> A["An AI assistant you choose"]
```

Each person runs their own database. Start with the seven built-in modules, build more for your own routines, or maintain them with the community.

### Seven starter modules

**Cellar, Dining, Travel, Reminders, Credit Cards, Investment Signals, and News** share one dashboard. Open the timeline to explore four pixel scenes. The clock follows your device’s local time.

<details>
<summary>Full dashboard screenshot</summary>

[![Dashboard with the timeline, upcoming tasks and module cards](docs/demo.png)](docs/demo.png)

</details>

| Cellar | Dining |
| --- | --- |
| [![Cellar](docs/screenshots/cellar.png)](docs/screenshots/cellar.png)<br>Browse bottles by storage location and category | [![Dining](docs/screenshots/dining.png)](docs/screenshots/dining.png)<br>Browse saved restaurants and visits |

| Travel | Reminders |
| --- | --- |
| [![Travel](docs/screenshots/travel.png)](docs/screenshots/travel.png)<br>See trip dates and stops | [![Reminders](docs/screenshots/remind.png)](docs/screenshots/remind.png)<br>Check the week’s schedule and completed reminders |

| Credit cards | Investment signals |
| --- | --- |
| [![Credit cards](docs/screenshots/cards.png)](docs/screenshots/cards.png)<br>Check due dates and payment history | [![Investment signals](docs/screenshots/signals.png)](docs/screenshots/signals.png)<br>Follow recorded levels and changes in exposure |

**News** · Search and read locally saved stories

<a href="docs/screenshots/news.png"><img src="docs/screenshots/news.png" alt="News" width="480"></a>

### Building modules and connecting AI assistants

**Available today** · The [module guide](docs/modules.en.md) walks you through adding a New Year countdown in source code, from the first route to a dashboard tile and tests. The [contributing guide](CONTRIBUTING.en.md) explains how to share your changes.

**Connect an AI assistant** · Compatible assistants can query the modules you grant through the Model Context Protocol (MCP). They cannot change your records. See [AI access](docs/ai-access.en.md).

**Use the phone app** · Read and change the seven modules on your phone, and confirm suggestions from photos, speech and an AI. The phone connects through your own HTTPS address. See [the phone app guide](docs/phone-app.en.md).

**Closet** · Record your clothes and the things you bring on trips. Trips, cities, restaurants, reminders and clothes are linked underneath, for advice and for the AIs you allow. See [the knowledge map guide](docs/knowledge-map.en.md).

**Thinking ahead (想在前面)** · Add a trip and LIFE-OS asks whether to plan your closet, for example what to bring skiing and what is missing. Wine that is running out and chores you tend to do late are mentioned on their own pages. The AI you allow can read this and prepare a packing list for you to confirm. See [the guide](docs/ahead.en.md).

**On the roadmap**

1. Support questions across modules and natural language entry. Ask for confirmation before changing important records.
2. Let you add your own modules or install community modules without editing the core. For example, build a plant care tracker and install a reading log from another contributor.

### Quick Start

With Git and Docker Compose v2 installed, run:

```bash
git clone https://github.com/K1ngFjsh/life-os.git
cd life-os
docker compose up --build demo
```

Open [the local demo](http://127.0.0.1:8000). Press Ctrl+C to stop it. For a persistent instance with its own account and data volume, follow the [Docker deployment guide](docs/docker.en.md).

#### Run locally with Python

Make sure you have **Python 3.12** and **uv** installed, then run the following commands from the repository root (dependencies are downloaded from public PyPI if they are not already cached):

```bash
uv sync --locked
uv run --locked python -m app.server demo
```

Open the URL printed in your terminal (default: `http://127.0.0.1:8000`) on the same machine. The demo automatically populates fictional data and cleans up its temporary directory when you press `Ctrl+C`.

To keep your demo state across restarts, pass a dedicated directory outside the repository:

```bash
uv run --locked python -m app.server demo --data-dir ../life-os-demo
```

#### First-Run Walkthrough

Once the demo is running, try out each module hands-on:

| Module | Try This |
| :--- | :--- |
| **Cellar** | Create a storage slot, log 2 fictional bottles, mark 1 as consumed, and verify the remaining count. |
| **Dining** | Bookmark a fictional restaurant, log a visit, and check the visit counter. |
| **Travel** | Create a weekend trip with a title and start and end dates, then add a stop using a city name and two-letter country/region code. |
| **Reminders** | Create a daily reminder starting today, mark it complete in the weekly view, then undo it. |
| **Credit Cards** | Add a card nickname and monthly due date, then mark and undo this cycle's payment (last four digits are optional and accept exactly four digits). |
| **Investment Signals** | Log statuses for two different dates; resubmit the same date to correct an entry and inspect the history. |
| **News** | Browse and search fictional articles, write one of your own, and open it from the local feed. |

> **Note:** All demo data is generated locally, and your browser talks only to your own instance. The first release focuses on manual entry and local lookup.

### Deploying Your Own Private Instance

For Docker, follow the [private instance instructions](docs/docker.en.md). The commands below use Python and uv.

Create a new directory outside the repository to store live data:

```bash
uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001
```

Open the local address printed in the terminal. Your first visit opens the account claim page:

1. Check the terminal output for the local path to your **claim code file**.
2. Enter the claim code only on your own instance's setup page, then choose a username and a password of at least 12 characters.
3. Your live instance starts with an empty database, and the claim code is invalidated immediately once claimed.

**Operational & Security Notes:**

- After setup the page shows a **recovery key** once. Write it down. If you lose both the password and the recovery key, the data is gone.
- LIFE-OS is locked after every restart. Sign in once with your password to unlock it. Until then no AI and no phone can read anything.
- Always point restarts to the same `--data-dir`.
- Restrict data directory permissions to the deployer and the service account running LIFE-OS.
- Keep demo and private instance data in separate directories.

#### Running on a Linux Server with HTTPS

The same command works on your own Linux server. For private access without exposing a port, forward the loopback port over SSH from your local machine.

To serve LIFE-OS on your own domain, configure DNS, TLS certificates, and the data directory on your server. The example below uses the reserved domain `life.example.org`—replace it with your own:

```bash
uv run --locked python -m app.server serve \
  --data-dir ../life-os-private \
  --port 8001 \
  --public-origin https://life.example.org
```

Terminate HTTPS with a local Caddy reverse proxy:

```caddyfile
life.example.org {
    reverse_proxy 127.0.0.1:8001
}
```

LIFE-OS continues listening only on loopback while Caddy handles HTTPS. For long-running deployments, run the server command under your preferred process manager (such as `systemd`). You may also let an AI assistant with terminal access install LIFE-OS on your server by following this page, as long as **the instance owner completes the initial account claim**.

### Backup, Restore & Upgrades

Module records and local account credentials live in `<data-dir>/instance/space.sqlite3`, which is encrypted. `keys.json` beside it holds the locked key, and neither file works without the other. The commands ask for your password. The recovery key works too. Once your account is initialized, you can back up to a new (non-existent) target directory whose parent directory already exists:

```bash
# Create a backup
uv run --locked python -m app.backup save ../life-os-private ../life-os-backup-01

# Restore to a fresh directory
uv run --locked python -m app.backup restore ../life-os-backup-01 ../life-os-restored

# Start the restored copy to verify your data
uv run --locked python -m app.server serve --data-dir ../life-os-restored --port 8002
```

Sign in to the restored instance with your existing account to verify your records. Backups are encrypted as well and open with the password or recovery key of the time they were made. What encryption does and does not do is explained in [Encryption](docs/encryption.en.md).

**Recommended Upgrade Flow:**

1. Keep your out-of-repo data directory, domain setup, and process manager configuration intact.
2. Back up your live instance first.
3. Test the new release against a restored copy before touching production.
4. Stop the old process, install the new locked dependencies (`uv sync --locked`), and restart against your original data directory.
5. If the new version says the data comes from an older version, point the service at the directory restored in step 3. Restoring upgrades the copy and leaves the original usable with the old code.
6. If a rollback crosses a database schema change, restore both the matching code version and the matching backup together.

### Development & Verification

Run both local test suites before opening a pull request:

```bash
# Offline data-layer checks (runs in a temporary copy using stdlib only, with outbound Python networking blocked)
uv run --locked python -I -S -B tools/check_offline.py

# Full web test suite (FastAPI routes, HTML forms, authentication, and instance management)
uv run --locked python -B -m unittest discover -s web_tests -v
```

Both suites run entirely on fictional data constructed from scratch. See [CONTRIBUTING.en.md](CONTRIBUTING.en.md) for the development workflow and [THIRD_PARTY.en.md](THIRD_PARTY.en.md) for third-party package notices.

### License

LIFE-OS is licensed under the [Apache License 2.0](LICENSE). Third-party dependency licenses are listed in [THIRD_PARTY.en.md](THIRD_PARTY.en.md). The full text of the Apache License 2.0 is available in [LICENSE](LICENSE).
