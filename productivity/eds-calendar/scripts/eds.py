#!/usr/bin/env python3
"""Create, list, and verify calendar events and tasks through Evolution Data Server.

Usage: eds.py --help, or eds.py <command> --help.
Needs the EDS GObject bindings (Debian/Ubuntu: gir1.2-ecal-2.0 gir1.2-edataserver-1.2).
"""
import argparse
import configparser
import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone

import gi

gi.require_version("ECal", "2.0")
gi.require_version("EDataServer", "1.2")
gi.require_version("ICalGLib", "3.0")
from gi.repository import ECal, EDataServer, GLib, ICalGLib  # noqa: E402

CONFIG = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
    "eds-calendar",
    "aliases.ini",
)
KINDS = {
    "event": (EDataServer.SOURCE_EXTENSION_CALENDAR, ECal.ClientSourceType.EVENTS),
    "task": (EDataServer.SOURCE_EXTENSION_TASK_LIST, ECal.ClientSourceType.TASKS),
}
# Properties a backend writes once the server has stored the item.
SERVER_ID_PROPS = ("X-EVOLUTION-ITEMID", "X-EVOLUTION-CHANGEKEY")  # EWS
STUCK_OFFLINE_FIX = (
    "the backend is offline. If the network is fine, the EDS factory is stuck: "
    "run `evolution --force-shutdown` (restarts Evolution and the EDS factories), "
    "then `gnome-calendar --quit`, and retry."
)


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


# --- sources and aliases -----------------------------------------------------

def registry():
    return EDataServer.SourceRegistry.new_sync(None)


def label(reg, src):
    parent = reg.ref_source(src.get_parent()) if src.get_parent() else None
    account = parent.get_display_name() if parent else "-"
    return f"{account}/{src.get_display_name()}"


def backend_name(src, kind):
    return src.get_extension(KINDS[kind][0]).get_backend_name()


def load_aliases():
    cfg = configparser.ConfigParser()
    cfg.read(CONFIG)
    return cfg


def resolve(reg, kind, target):
    """Return the ESource for an alias, a UID, or an 'account/name' label."""
    cfg = load_aliases()
    section = cfg[kind] if cfg.has_section(kind) else {}
    if target is None:
        target = section.get("default")
        if target is None:
            die(f"no --to given and no default {kind} source in {CONFIG}. "
                f"Run `eds.py sources {kind}`, then `eds.py alias {kind} <name> <source> --default`.")
    target = section.get(target, target)
    sources = reg.list_sources(KINDS[kind][0])
    matches = [s for s in sources if s.get_uid() == target] or \
              [s for s in sources if label(reg, s) == target]
    if len(matches) != 1:
        die(f"{len(matches)} {kind} sources match '{target}'. Use a UID from `eds.py sources {kind}`.")
    return matches[0]


def connect(src, kind, wait=30):
    client = ECal.Client.connect_sync(src, KINDS[kind][1], wait, None)
    deadline = time.monotonic() + wait
    while not client.is_online() and time.monotonic() < deadline:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.5)
    return client


# --- iCalendar helpers ---------------------------------------------------------

def ical_utc(dt):
    return ICalGLib.Time.new_from_string(dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))


def ical_date(d):
    return ICalGLib.Time.new_from_string(d.strftime("%Y%m%d"))


def parse_local(value):
    """ISO date or date-time in local time -> date or aware datetime."""
    try:
        if "T" not in value and " " not in value:
            return date.fromisoformat(value)
        return datetime.fromisoformat(value).astimezone()
    except ValueError:
        die(f"bad date '{value}': use YYYY-MM-DD or YYYY-MM-DDTHH:MM (local time)")


def base_component(comp, summary, description):
    comp.add_property(ICalGLib.Property.new_uid(f"{uuid.uuid4()}@eds-calendar"))
    comp.add_property(ICalGLib.Property.new_dtstamp(ical_utc(datetime.now(timezone.utc))))
    comp.add_property(ICalGLib.Property.new_summary(summary))
    if description:
        comp.add_property(ICalGLib.Property.new_description(description))


def add_alarm(comp, minutes_before, summary):
    alarm = ICalGLib.Component.new_valarm()
    alarm.add_property(ICalGLib.Property.new_action(ICalGLib.PropertyAction.DISPLAY))
    alarm.add_property(ICalGLib.Property.new_description(summary))
    trigger = ICalGLib.Trigger.new_from_string(f"-PT{minutes_before}M")
    alarm.add_property(ICalGLib.Property.new_trigger(trigger))
    comp.add_component(alarm)


def x_props(comp):
    found = {}
    prop = comp.get_first_property(ICalGLib.PropertyKind.X_PROPERTY)
    while prop:
        found[prop.get_x_name()] = prop.get_x()
        prop = comp.get_next_property(ICalGLib.PropertyKind.X_PROPERTY)
    return found


# --- sync verification ---------------------------------------------------------

def sync_state(client, src, kind, uid):
    if backend_name(src, kind) in ("local", "contacts"):
        return "local (this source never syncs)"
    if not client.is_online():
        return f"PENDING: stored in the local cache only; {STUCK_OFFLINE_FIX}"
    if client.check_refresh_supported():
        client.refresh_sync(None)
        time.sleep(3)
    try:
        _, comp = client.get_object_sync(uid, None, None)
    except GLib.Error as err:
        return f"UNKNOWN: item not readable after refresh ({err.message})"
    ids = [p for p in SERVER_ID_PROPS if x_props(comp).get(p)]
    if ids:
        return f"synced (server ids: {', '.join(ids)})"
    return "uploaded (backend online and refreshed; it exposes no server id to confirm)"


def create(kind, target, comp):
    reg = registry()
    src = resolve(reg, kind, target)
    client = connect(src, kind)
    if not client.is_online() and backend_name(src, kind) not in ("local", "contacts"):
        die(f"{label(reg, src)}: {STUCK_OFFLINE_FIX} Nothing was created.")
    _, uid = client.create_object_sync(comp, ECal.OperationFlags.NONE, None)
    print(f"source: {label(reg, src)} ({src.get_uid()})")
    print(f"uid: {uid}")
    print(f"sync: {sync_state(client, src, kind, uid)}")


# --- commands ------------------------------------------------------------------

def cmd_sources(args):
    reg = registry()
    aliases = load_aliases()
    for kind in [args.kind] if args.kind else KINDS:
        section = aliases[kind] if aliases.has_section(kind) else {}
        names = {v: k for k, v in section.items() if k != "default"}
        default = section.get("default")
        for src in reg.list_sources(KINDS[kind][0]):
            if not src.get_enabled():
                continue
            alias = names.get(src.get_uid(), "")
            if alias and alias == default:
                alias += " (default)"
            print(f"{kind}\t{src.get_uid()}\t{label(reg, src)}\t{backend_name(src, kind)}\t{alias}")


def cmd_alias(args):
    reg = registry()
    src = resolve(reg, args.kind, args.source)
    cfg = load_aliases()
    if not cfg.has_section(args.kind):
        cfg.add_section(args.kind)
    cfg[args.kind][args.name] = src.get_uid()
    if args.default:
        cfg[args.kind]["default"] = args.name
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w") as fh:
        cfg.write(fh)
    print(f"{args.kind} alias '{args.name}' -> {label(reg, src)} ({src.get_uid()}) in {CONFIG}")


def cmd_status(args):
    reg = registry()
    src = resolve(reg, args.kind, args.to)
    client = connect(src, args.kind)
    caps = client.get_capabilities() or []
    print(f"source: {label(reg, src)} ({src.get_uid()})")
    print(f"backend: {backend_name(src, args.kind)}")
    print(f"online: {client.is_online()}  connection: {src.get_connection_status().value_nick}")
    print(f"readonly: {client.is_readonly()}")
    print(f"capabilities: {', '.join(caps)}")


def cmd_add_event(args):
    start = parse_local(args.start)
    comp = ICalGLib.Component.new_vevent()
    base_component(comp, args.summary, args.description)
    if isinstance(start, datetime):
        end = parse_local(args.end) if args.end else start + timedelta(minutes=args.duration)
        comp.add_property(ICalGLib.Property.new_dtstart(ical_utc(start)))
        comp.add_property(ICalGLib.Property.new_dtend(ical_utc(end)))
    else:
        end = parse_local(args.end) if args.end else start + timedelta(days=1)
        comp.add_property(ICalGLib.Property.new_dtstart(ical_date(start)))
        comp.add_property(ICalGLib.Property.new_dtend(ical_date(end)))
    if args.alarm is not None:
        add_alarm(comp, args.alarm, args.summary)
    create("event", args.to, comp)


def cmd_add_task(args):
    comp = ICalGLib.Component.new_vtodo()
    base_component(comp, args.summary, args.description)
    comp.add_property(ICalGLib.Property.new_status(ICalGLib.PropertyStatus.NEEDSACTION))
    if args.due:
        due = parse_local(args.due)
        comp.add_property(ICalGLib.Property.new_due(
            ical_utc(due) if isinstance(due, datetime) else ical_date(due)))
    create("task", args.to, comp)


def one_line(text, width=100):
    text = " ".join((text or "").split())
    return text if len(text) <= width else text[: width - 1] + "…"


def local_time(t):
    """ICalGLib.Time -> 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM' in local time."""
    if t is None or t.is_null_time():
        return "-"
    if t.is_date():
        return f"{t.get_year():04d}-{t.get_month():02d}-{t.get_day():02d}"
    tz = t.get_timezone()
    epoch = t.as_timet_with_zone(tz) if tz else t.as_timet()
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")


def cmd_list(args):
    reg = registry()
    src = resolve(reg, args.kind, args.to)
    client = connect(src, args.kind)
    needle = (args.search or "").casefold()
    rows = []
    if args.kind == "event":
        start = parse_local(args.start) if args.start else datetime.now().astimezone()
        if not isinstance(start, datetime):
            start = datetime.combine(start, datetime.min.time()).astimezone()
        end = start + timedelta(days=args.days)

        def on_instance(comp, inst_start, _inst_end, *_):
            if needle in (comp.get_summary() or "").casefold():
                when = local_time(inst_start)
                rows.append((when, f"{when}\t{one_line(comp.get_summary())}\t{comp.get_uid()}"))
            return True

        client.generate_instances_sync(int(start.timestamp()), int(end.timestamp()), None, on_instance)
    else:
        sexp = "#t" if args.all else "(not (is-completed?))"
        _, comps = client.get_object_list_as_comps_sync(sexp, None)
        for comp in comps:
            ical = comp.get_icalcomponent()
            if needle in (ical.get_summary() or "").casefold():
                when = local_time(ical.get_due())
                rows.append((when, f"{when}\t{one_line(ical.get_summary())}\t{ical.get_uid()}"))
    print(f"source: {label(reg, src)}  online: {client.is_online()}")
    for _, row in sorted(rows):
        print(row)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    to_help = "alias, UID, or 'account/name' (default: the alias marked default)"

    s = sub.add_parser("sources", help="list enabled calendars and task lists")
    s.add_argument("kind", nargs="?", choices=KINDS)
    s.set_defaults(func=cmd_sources)

    s = sub.add_parser("alias", help="save a short name for a source")
    s.add_argument("kind", choices=KINDS)
    s.add_argument("name")
    s.add_argument("source", help="UID or 'account/name'")
    s.add_argument("--default", action="store_true", help="use it when --to is omitted")
    s.set_defaults(func=cmd_alias)

    s = sub.add_parser("status", help="online state and capabilities of a source")
    s.add_argument("kind", choices=KINDS)
    s.add_argument("--to", help=to_help)
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("add-event", help="create an event; times are local")
    s.add_argument("--summary", required=True)
    s.add_argument("--start", required=True, help="YYYY-MM-DDTHH:MM, or YYYY-MM-DD for all-day")
    s.add_argument("--end", help="same format as --start")
    s.add_argument("--duration", type=int, default=30, help="minutes, when --end is omitted (default 30)")
    s.add_argument("--alarm", type=int, metavar="MINUTES", help="display reminder N minutes before")
    s.add_argument("--description")
    s.add_argument("--to", help=to_help)
    s.set_defaults(func=cmd_add_event)

    s = sub.add_parser("add-task", help="create a task")
    s.add_argument("--summary", required=True)
    s.add_argument("--due", help="YYYY-MM-DD or YYYY-MM-DDTHH:MM (local)")
    s.add_argument("--description")
    s.add_argument("--to", help=to_help)
    s.set_defaults(func=cmd_add_task)

    s = sub.add_parser("list", help="events in a time window, or open tasks")
    s.add_argument("kind", choices=KINDS)
    s.add_argument("--to", help=to_help)
    s.add_argument("--start", help="events: window start (default now)")
    s.add_argument("--days", type=int, default=7, help="events: window length (default 7)")
    s.add_argument("--all", action="store_true", help="tasks: include completed")
    s.add_argument("--search", help="summary contains this text")
    s.set_defaults(func=cmd_list)

    args = p.parse_args()
    try:
        args.func(args)
    except GLib.Error as err:
        die(err.message)


if __name__ == "__main__":
    main()
