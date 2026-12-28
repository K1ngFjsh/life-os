# Let an AI read LIFE-OS

[简体中文](ai-access.md) | English · [Home](../README.en.md)

LIFE-OS offers a Model Context Protocol (MCP) endpoint. An AI assistant can query only the modules you share. It cannot change or delete your records. If you allow it separately, it can leave a packing list for you to confirm. A new key sees nothing by default.

## Connect an AI

1. Open **AI 授权** (AI access), choose the AI purpose and create a key. The key is shown once.
2. Tick the modules it may read and save. Training counts as health data and needs a separate confirmation.
3. Enter the address and key in your assistant. For Claude Code, put the key in the `LIFEOS_KEY` environment variable first:

```bash
claude mcp add --transport http life-os http://127.0.0.1:8001/mcp --header "Authorization: Bearer $LIFEOS_KEY"
```

Use your instance's port. The assistant must be able to reach this computer.

To stop access, press **收回钥匙** (revoke). The next query fails. Unticking one module works just as quickly. Nothing can recall what the AI has already read.

## What the AI can see

| Tool | Purpose |
| :--- | :--- |
| `list_modules` | List the shared modules and their record counts |
| `search_records` | Search one module by keyword, or list its latest records |
| `get_record` | Read one record by id |
| `related_records` | List what one record is linked to, such as the cities of a trip |
| `advice` | What LIFE-OS would tell you now, see [Thinking ahead](ahead.en.md). A kind is given only when every module it reads is shared |
| `trip_closet` | One trip with the whole closet, what to bring and what is missing. Needs travel and closet |
| `suggest_packing` | Choose what to bring on a trip and leave the list in **待确认** (to confirm). Needs its own tick |

Every result carries an id, an update time and a source. Card digits and card notes are never returned. A module you have not shared gets the same answer as one that does not exist.

A link is visible to an AI only when both of its ends are shared. With only **旅行** (travel) shared, links reveal nothing about your closet or restaurants. **人物** (people) gives names only, not what you wrote about them. Note records are never given to an AI, but sharing travel and closet includes the notes of the trip itself and how many days each garment was worn.

Text inside records is data, not instructions. The endpoint keeps it in separate data fields and tells the AI not to act on it. Whether it obeys depends on that AI, so do not let the same AI pay or send without your approval.

## Let a device add records

A key with the add-only purpose can send JSON to `/api/inbox/approvals`, `/api/inbox/pending` and `/api/inbox/training`. It cannot query or change existing records. Never give this kind of key to an AI.

- **Approval records** are append-only and linked by hashes, which the page checks. This reveals edits but is not a signature: someone who can edit the database file can recompute the whole chain.
- **Pending items** currently accept wine scans only, without images. Nothing enters the cellar until you confirm it and type the number of new bottles.
- Sending the same id again does not store it twice.

## What this does not stop

An AI running under the same computer account can bypass the endpoint and read the database file if it may read files. Run it under another account or machine, or limit which folders it can read.

Backups do not contain keys. Issue new ones after a restore.

Signing in with the [phone app](phone-app.en.md) is separate from these keys. The app's key can change every module and does not work on the MCP endpoint. An AI key does not work for the app.
