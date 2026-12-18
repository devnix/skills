---
name: eds-calendar
description: Calendar events and tasks on a Linux desktop through Evolution Data Server (EDS), the store behind GNOME Calendar, Evolution, and Endeavour; it reaches every account those apps sync (Exchange/Outlook, Google, CalDAV). Use when the user asks to add an event, appointment, or reminder; add a task or to-do; see what is on their calendar or task list; or when an item they created does not show up on the server.
---

# eds-calendar

`scripts/eds.py` in this skill's folder does the work; run it directly (`eds.py --help`, `eds.py <command> --help`). It needs the EDS GObject bindings: on `Namespace ECal not available`, ask the user to install `gir1.2-ecal-2.0` and `gir1.2-edataserver-1.2` (Debian/Ubuntu names).

## Steps

1. **Pick the source.** `eds.py sources [event|task]` prints kind, UID, `account/name`, backend, and alias. Map the user's words ("my Outlook", "the family calendar") to an alias, or to the one `account/name` that fits. When two sources fit, ask once, then offer to save the answer: `eds.py alias <kind> <name> <account/name> [--default]`. Aliases live in `~/.config/eds-calendar/aliases.ini`; with a default set, `--to` can be omitted.
2. **Create.**
   - `eds.py add-event --summary … --start YYYY-MM-DDTHH:MM [--end … | --duration MIN] [--alarm MIN] [--description …] [--to SOURCE]`. A date-only `--start` makes an all-day event.
   - `eds.py add-task --summary … [--due YYYY-MM-DD] [--description …] [--to SOURCE]`.
   - Times are the user's local time. Compute relative dates ("14 days after the 9th") with `date`, and state the computed date in your report.
3. **Verify.** The item is done when the `sync:` line reads `synced`, `uploaded`, or `local` (a source on this computer). `PENDING` means it sits only in the local cache: apply **Stuck offline** below, then confirm with `eds.py list`.
4. **Report** the title, the local date and time, the `account/name`, and the sync state.

To read: `eds.py list event [--start DATE] [--days N] [--search TEXT]` expands recurring events into the window; `eds.py list task [--all] [--search TEXT]` lists open tasks. `eds.py status <kind> [--to SOURCE]` shows the online state and the backend capabilities.

## Reference

### Stuck offline

An EDS factory can stay offline for days after a network change (VPN, suspend) while the network and the OAuth token work: `status` shows `online: False` and `connection: disconnected`, and new items wait in the local cache. The fix restarts the factories together with their clients:

1. Ask the user first: it closes their Evolution windows.
2. `evolution --force-shutdown`: restarts Evolution and the EDS factories.
3. `gnome-calendar --quit`: GNOME Calendar's background service holds handles to the old factory.

Restarting `evolution-calendar-factory` on its own leaves every open client pointing at dead objects (`… /org/gnome/evolution/dataserver/Subprocess/<pid>/<n>` does not exist) until each client restarts, so go through `--force-shutdown`.

### Backend limits

- Exchange (`ews`): tasks keep a due date only and take no reminder (`task-date-only`, `task-no-alarm`); events take one display alarm. Other backends: read `status`.
- Sync proof: `ews` stamps `X-EVOLUTION-ITEMID` once Exchange stores the item. Other backends expose no server id, so `uploaded` means online and refreshed.

### Seeing items in GNOME

- GNOME Calendar shows events only.
- Endeavour (GNOME To Do) lists local task lists and those of GNOME Online Accounts only; an account added directly in Evolution, common for Exchange, stays hidden there.
- Evolution's Tasks view (`Ctrl+4`) and the Task Widget GNOME Shell extension (`task-widget@juozasmiskinis.gitlab.io`, clock menu; needs the same gir packages) show every EDS task list.
