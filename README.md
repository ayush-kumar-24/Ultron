# Ultron

Offline-first personal AI operating system for Windows (Python / PySide6 + Ollama).

Formerly developed as Maira — product name is now **Ultron**.

## Install on Windows (one click, free)

1. Download Ultron: on GitHub click **Code → Download ZIP**, then right-click the ZIP →
   **Extract All** (for example into `Documents\Ultron`). Or `git clone` it.
2. Double-click **`Install Ultron.bat`** in that folder. If Windows shows a security warning,
   click **Run** (or **More info → Run anyway**) — the script is plain text you can read first.
3. Answer two questions (voice: yes/no, smarter memory: yes/no) and wait 10-30 minutes.

It installs, for free and without admin rights: Python 3.12 (if missing), Ultron's own Python
environment in `.venv`, Ollama and the `llama3.2` model (about 2 GB), then puts an **Ultron**
icon on the Desktop and in the Start menu and starts Ultron. From then on: **double-click the
Ultron icon** (no black console window). Running the installer again repairs or updates.

To update later, double-click **`Update Ultron.bat`**: it downloads the newest version (or
runs `git pull`), keeps your `data` folder, settings and voices, and restarts Ultron.

Needs Windows 10/11 and about 5 GB free disk space; 8 GB RAM or more is recommended.

## Quick start (developers)

```bash
cd Ultron   # or your local folder
python -m maira
```

Requires [Ollama](https://ollama.com) with `llama3.2:latest`.

Optional extras:

```bash
pip install -e ".[voice]"
pip install -e ".[desktop]"
```

## What works today

- **Chat** — local LLM (Hinglish-friendly companion prompt)
- **Voice conversation** — 〰 button next to the mic (or Ctrl+Shift+Space): talk hands-free, Ultron answers out loud and keeps listening; Esc ends it and the conversation appears in chat. Task, reminder and "plan my day" commands work by voice.
- **Dictate** — Chat mic / Alt+V / hold Ctrl+Shift+V (speech → text, no TTS required)
- **Tasks & notes from chat or voice** — `add task pay bill tomorrow`, `task: call mom at 6pm urgent`, `what's pending`, `aaj ke tasks`, `done 2`, `pay bill ho gaya`, `delete task milk`, `note: call Rahul about project`
- **Tasks + reminders together** — a task with a time (`add task call mom at 6pm`) reminds you then; **Done** on that pop-up completes the task; finishing or deleting the task cancels its reminder; unfinished tasks from earlier days move to today. Settings under `tasks:`.
- **Home = your day at a glance** — today's tasks (overdue first), upcoming reminders and recent notes, updated live; buttons: Plan my day · What's pending? · Add a task · Set a reminder. Activity shows what really happened; Ctrl+F searches your tasks, notes and memory.
- **Daily briefing** — every morning (default 8:00) Ultron posts today's plan in chat, shows a notification and speaks a short summary: overdue items, today's tasks, reminders, and what to do first. Ask any time: `plan my day`, `aaj ka plan`. Set the time and your name under `briefing:` in the config.
- **Automations** — schedule from chat (`remind me in 2 minutes`, `open youtube at 9pm`)
- **Runs in the background** — closing the window hides Ultron to the system tray; reminders keep firing. Quit from the tray menu.
- **Reminder pop-ups** — Windows notifications with **Done** / **Snooze** (10 min) buttons; missed reminders say when they were due
- **Phone reminders** — every reminder also waits on a push server and reaches the free ntfy app on your phone, even when the laptop is off, asleep or Ultron is closed (see below)
- **Knows itself** — ask Ultron about any feature or setting ("phone reminder kaise lagaun?", "where do I change the voice?", `help`, `help briefing`); it answers from its own manual, [docs/ULTRON_MANUAL.md](docs/ULTRON_MANUAL.md), and the Settings screen, including what each setting is set to now
- **Knowledge base** — add your folders and files (PDF, Word, PowerPoint, Excel, text, Markdown, code); ask normally and Ultron answers from them and names the file it used (see below)
- **Desktop control** — short commands (`play teri deewani`, `open notepad and type hello`)

## Background mode

- **Start with Windows:** right-click the tray icon → *Start with Windows*. Ultron then starts hidden in the tray when you sign in.
- **Launch without a console:** double-click `ultron.pyw` (or run `pythonw ultron.pyw --background` to start hidden).
- Only one Ultron runs at a time; launching it again just brings the window forward.
- Settings live under `background:` and `notifications:` in `config/default.yaml` (override in `data/config.yaml`).

## Settings (in the app)

Open **Settings** in the sidebar (or the command palette → *System status*). Every
change saves to `data/config.yaml` right away; only the values you change are
stored, so new defaults still reach you.

| Page | What you can change |
|---|---|
| General | Your name (applies instantly), keep running in the tray, start hidden, Start with Windows |
| Voice | Engine (Kokoro / Chatterbox / Indic Parler), voice or speaker, pronunciation, voice sample, expressiveness, CPU/GPU, reply length — plus **Install** and **Preview** |
| Listening | Whisper model, language, pause length, interrupt while speaking |
| AI model | Ollama model (list from Ollama), host, chat memory length, recall mode |
| Daily briefing | On/off, time, latest time, spoken |
| Tasks & reminders | Remind at due time, roll over, pop-ups, snooze length |
| Desktop control | Allow app/window control and typing |
| Developer | Model preloading, timing logs, open settings file / data / logs, test notification, reset all, diagnostics |
| System status | Ollama, voice, speech recognition, microphone, notifications, Start with Windows |

Changes that need a restart show a **Restart now** bar.

## Phone reminders (even when the laptop is off)

Turn it on in **Settings → Phone reminders**:

1. Install the free **ntfy** app on your phone (Android Play Store / iPhone App Store).
2. Switch on **Send reminders to my phone** — Ultron makes a private topic name for you.
3. In the ntfy app: **+** → **Subscribe to topic** → type that topic (server: ntfy.sh).
4. Click **Send test to phone**. On Android allow ntfy notifications and set its battery use to *unrestricted*.

How it works: when a reminder is created (chat, voice, a timed task, a snooze), Ultron also
schedules it on the ntfy server, which delivers it at the right time on its own — the laptop
does not need to be on then.

| Mode | What happens |
|---|---|
| **Only if the laptop can't show it** (default) | The phone push is set 2 minutes after the due time. If Ultron shows the reminder on the laptop first, it cancels the phone push — so the phone rings only when the laptop is off / asleep / Ultron is closed. |
| **Always** | The phone rings at the due time, as well as the laptop. |

Finishing or deleting a task, deleting or pausing a reminder, or turning the feature off cancels
the phone push. Daily/weekly reminders are scheduled for each day ahead.

Limits: ntfy.sh keeps a scheduled message for up to **3 days**, so a reminder further away is
sent to the server once it is within 3 days — Ultron needs to run at least once in that window
(set `phone.server` to your own ntfy server to raise the limit). The reminder text passes through
the ntfy server; the topic name works like a password, so keep it private (or use your own
server / an access token). Settings live under `phone:` in the config.

## Knowledge base (your documents)

Add folders or files in **Settings → Knowledge**, or in chat:

```
add C:\Users\Ayush\Documents\Office to knowledge
knowledge add D:\Insurance\car-policy.pdf
C:\Notes ko knowledge me add karo
```

Then just ask — "when does my rent agreement end?", "car insurance ka policy number kya hai?".
When your documents really match the question, the best passages go into the prompt and the reply
ends with `📄 Sources: rent agreement.pdf (page 2)`. Small talk never pulls documents in.

- **Ask only your documents:** `ask docs what is the security deposit?`, `/docs …`,
  `mere documents me … `, `according to my documents …`
- **Search without the AI:** `search docs passport number`
- **Manage:** `my documents` (list), `reindex knowledge`, `knowledge remove 2`
- **Reads:** PDF (every page; scans too with *Read text from images*), Word `.docx`, PowerPoint
  `.pptx`, Excel `.xlsx`, `.txt`, Markdown, CSV/JSON/YAML, HTML and code files. Hindi works.
- **Stays up to date:** a background thread re-reads only changed files every 30 minutes
  (`knowledge.rescan_minutes`) and drops deleted ones; hidden folders, `node_modules`, `.git`,
  virtual environments and files over 25 MB are skipped.
- **Private:** everything is indexed on this PC in `data/knowledge.db` (delete it to start over).
  Search is full-text (SQLite FTS5); with the memory extras installed it also ranks by meaning.

## Skills from any GitHub repo

Ultron can adopt skills from GitHub. Type in chat (or use **Settings → Skills**):

```
install skill anthropics/skills
install https://github.com/obra/superpowers
install skill https://github.com/anthropics/skills/tree/main/skills/pdf   (just one folder)
jazzband/prettytable skill install karo                                   (any repo works)
```

- **What it understands:** every `SKILL.md` ([Agent Skills](https://agentskills.io) standard),
  Claude-style slash commands (`.claude/commands`, plugin `commands/`, `.github/prompts`), and for
  any other repo its README plus `AGENTS.md` / `CLAUDE.md` / `GEMINI.md` / `llms.txt` / Cursor rules.
- **Using them:** just ask ("merge these two pdf files") and the matching skill is used, or call
  one by name: `/pdf merge a.pdf b.pdf`, "use the pdf skill to …". A small pop-up shows which skill
  was used. The skill's instructions go into the prompt, and Ollama's context is raised to fit them.
- **Say what it's for, and it's used automatically — no need to say its name again.** A repo's own
  description is sometimes generic or code-focused, so tell Ultron in your own words:
  ```
  install jazzband/prettytable to print tables nicely in python
  pdf skill is for filling government forms
  purpose of skill meeting-notes is writing standup summaries
  ```
  From then on, a plain message like "help me fill this form" or "how do I show this as a table"
  uses that skill, even if it never mentions the skill's name. Set or change it any time in chat
  or in **Settings → Skills** (there's a "Use it for" field next to each skill, and one on the
  install box too). Installing a multi-skill repo with a purpose applies it to every skill in it;
  name one skill specifically to set its own.
- **Managing:** "my skills", "update skills", "remove skills anthropics/skills", "turn off skill pdf".
- **Scripts are off by default.** A skill's scripts can run only after you allow them for that
  skill in Settings → Skills (you see a safety check first), and Ultron still asks before every run
  ("Run `python scripts/x.py`? Say run / haan"). Only that skill's own script files can run, with a
  time limit and no shell. If a script needs a Python package, Ultron offers to install it into a
  separate environment for that skill, so Ultron's own libraries are never touched. An update that
  changes a skill's scripts turns its permission off again.
- Downloads use `git` when installed, otherwise the GitHub zip. Skills live in `data/skills/`.

**A ready-made example is bundled:** `sample_skills/pdf-page-splitter/` splits a PDF into a page
range, a specific list of pages, or one file per page — using PyMuPDF, which Ultron already ships
with, so it works on the first run with no extra download. Install it as a local folder:
```
install skill ./sample_skills/pdf-page-splitter
```
Then ask normally: "split pages 3 to 7 of C:\Users\Ayush\Downloads\report.pdf into a new file."

## Better voices (optional)

Kokoro is built in. Two higher-quality local voices can be installed, each in
its own environment (their libraries conflict with each other):

| Voice | Why | Install |
|---|---|---|
| **Chatterbox Multilingual** (Resemble AI, MIT) | Most natural; Hindi; any voice from a 5–15 s sample | `python -m scripts.setup_voice chatterbox` |
| **Indic Parler-TTS** (AI4Bharat, Apache 2.0) | Indian speakers (Divya, Leela, …) | `python -m scripts.setup_voice indic_parler` |

An NVIDIA GPU is used automatically; on CPU they work but are slower.
Easiest: **Settings → Voice** → pick the engine → **Install** → **Preview** → **Restart now**.
From a terminal instead: `python -m scripts.test_voice --provider chatterbox`, then select it in `data\config.yaml`:

```yaml
voice:
  tts:
    provider: chatterbox        # or indic_parler
    reference_audio: "C:/Users/you/voice.wav"   # chatterbox: optional voice sample
    speaker: Divya              # indic_parler
```

## Ultron's own manual

Ultron answers questions about itself from [docs/ULTRON_MANUAL.md](docs/ULTRON_MANUAL.md)
(one `##` section per feature) plus the Settings screen's own list of controls, so the settings
part is always current and shows today's values (secrets such as tokens are hidden).

- `help` / `what can you do` / `tum kya kya kar sakte ho` — overview, answered instantly without the AI.
- `help <topic>` — that topic's section and its Settings page, e.g. `help phone reminders`.
- Any other question about Ultron ("voice ka shortcut kya hai?") — the matching sections go into
  the prompt and the AI answers from them. General questions never pull the manual in.

When you add a feature, add or update its section in the manual. Tests fail if a keyboard
shortcut, sidebar screen or Settings control is missing from it.

## Voice docs

- [docs/VOICE_ARCHITECTURE.md](docs/VOICE_ARCHITECTURE.md)
- [docs/VOICE_SETUP.md](docs/VOICE_SETUP.md)
- [docs/VOICE_LATENCY.md](docs/VOICE_LATENCY.md)
- [docs/MEMORY_ARCHITECTURE.md](docs/MEMORY_ARCHITECTURE.md)
- [docs/PHASE2_MANUAL_TEST.md](docs/PHASE2_MANUAL_TEST.md)

## Live voice bench

```bash
python -m scripts.benchmark_voice_live
```
