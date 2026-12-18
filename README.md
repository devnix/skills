# skills

Agent skills for [Claude Code](https://claude.com/claude-code) and compatible agents, organized by category.

## Catalog

| Skill | Category | Description |
|-------|----------|-------------|
| [eds-calendar](productivity/eds-calendar) | productivity | Create, list, and verify calendar events and tasks on a Linux desktop through Evolution Data Server (Exchange/Outlook, Google, CalDAV accounts synced by GNOME). Needs `gir1.2-ecal-2.0` and `gir1.2-edataserver-1.2`. |
| [todo](productivity/todo) | productivity | Personal tracker for open tasks and concerns (a mixed drawer for dev/system/life). One Markdown note per task in an Obsidian-friendly vault, with metadata frontmatter and an update log. |

## Install

Copy the skill folder into your personal skills directory:

```sh
git clone https://github.com/devnix/skills
cp -r skills/productivity/todo ~/.claude/skills/todo
```

Then invoke it with `/todo` — or just talk: the skills trigger on natural language, in whatever language you speak to your agent.

## License

[Fistro Public License (FPL) v1.0 "Diodená"](LICENSE.txt) — a humorous but legally binding license derived from WTFPL v2, inspired by Chiquito de la Calzada. In short: do whatever you want, no warranty, ¡al ataquerrr!
