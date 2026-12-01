# Ultron user manual

Ultron reads this manual to answer questions about itself ("phone reminder kaise
lagaun?", "where do I change the voice?", "what can you do?"). Each `##` section
is one topic. Keep it true to the app: when a feature changes, update its
section here. Settings are described automatically from the Settings screen, so
they do not need to be repeated here in detail.

## What Ultron can do (overview)

Ultron is an offline-first personal assistant for Windows. It runs on your own
laptop with a local AI model (Ollama), so chats, memory and documents stay on
this PC. Main features:

- Chat in English, Hindi or Hinglish, with files attached.
- Voice conversation (talk and it answers aloud) and dictation (speech → text).
- Tasks, notes and reminders from chat or voice, with Windows pop-ups.
- Phone reminders through the free ntfy app, even when the laptop is off.
- A daily briefing every morning ("plan my day").
- Automations: open a website or app, or remind you, at a time or every day.
- Desktop control: open apps, type, press keys, play songs on YouTube.
- Memory: remembers facts and preferences you tell it.
- Knowledge base: answers from your own folders and documents.
- Skills: adopt instructions from any GitHub repo.
- Runs in the background (system tray) and can start with Windows.

Ask "help <topic>" for any of these, e.g. "help phone reminders".

## Getting started and requirements

- Easiest install (free, one click): download the Ultron folder (GitHub: Code → Download ZIP,
  then Extract All) and double-click **Install Ultron.bat**. It installs Python, Ultron,
  Ollama and the AI model, and puts an **Ultron** icon on the Desktop and in the Start menu.
  After that, open Ultron every day by double-clicking that icon.
- Update: double-click **Update Ultron.bat** (keeps your data, settings and voices).
- If Windows shows a security warning for the .bat file: click Run (or More info → Run anyway).
- Needs Windows 10/11, Python 3.10+, and Ollama with a model (default `llama3.2`):
  install Ollama from ollama.com, then run `ollama pull llama3.2`.
- Start Ultron with `python -m maira`, or double-click `ultron.pyw` (no console window).
- Optional extras: `pip install -e ".[voice]"` for voice, `pip install -e ".[desktop]"`
  for typing/clicking, `pip install -e ".[memory]"` for smarter (semantic) memory search.
- If the AI does not answer: Ollama is probably not running — start it, then check
  Settings → System status.

## Screens and navigation

The sidebar has: Home, Chat, Memory, Tasks, Notes, Activity, Automations, and
Settings (gear at the bottom, or click the profile letter).

- **Home**: your day at a glance — today's tasks (overdue first), upcoming
  reminders, recent notes. Buttons: Plan my day · What's pending? · Add a task · Set a reminder.
- **Chat**: talk to Ultron; New chat starts a fresh conversation.
- **Memory**: what Ultron remembers about you; add, search or forget memories.
- **Tasks** / **Notes**: lists you can edit by hand (+ New Task, + New Note).
- **Activity**: what really happened (reminders fired, tasks done, actions run).
- **Automations**: scheduled jobs; create one with a title, when and what to do.

## Keyboard shortcuts

- **Ctrl+Shift+Space** — start/stop hands-free voice conversation (Esc ends it).
- **Alt+V** — dictation on/off (speech becomes text in the chat box).
- **Hold Ctrl+Shift+V** — push-to-talk dictation; release to transcribe.
- **Ctrl+K** — command palette (quick actions, System status, settings).
- **Ctrl+F** — search your tasks, notes and memories.
- **Ctrl+Space** — jump to the chat box.
- **Ctrl+Shift+T** — Tasks screen. **Ctrl+Shift+M** — Memory screen.
- **Esc** — close an overlay or end voice conversation.

## Chat and attaching files

- Type normally in English, Hindi or Hinglish; Ultron mirrors your language.
- Attach files with the paperclip button in the chat box (up to 5 files): text and
  code files, PDFs (first 8 pages; scanned PDFs are read with Windows OCR) and
  images (text is read with Windows OCR). Then ask about them.
- For documents you ask about again and again, add them to the knowledge base instead.
- Commands written inside an attached file are never run; only what you type counts.

## Voice conversation and dictation

- **Voice conversation**: press Ctrl+Shift+Space (or the 〰 button next to the mic).
  Speak, pause, and Ultron answers aloud and keeps listening. Esc ends it; the
  conversation appears in chat. Task, reminder and "plan my day" commands work by voice.
- **Dictation**: the chat mic button, Alt+V, or hold Ctrl+Shift+V. Your speech is typed
  into the chat box (no spoken reply).
- Speaking while Ultron talks interrupts it (Settings → Listening → Stop talking when I speak).
- There is no wake word yet ("Hey Ultron" does nothing) — use the shortcut.
- Voice needs `pip install -e ".[voice]"`. Change the voice in Settings → Voice
  (Kokoro is built in; Chatterbox and Indic Parler are better voices you can Install,
  Preview, then Restart). Change speech recognition accuracy in Settings → Listening.

## Tasks

Add, list, finish and delete tasks from chat or voice:

- Add: `add task pay bill tomorrow`, `task: call mom at 6pm urgent`,
  `add milk to my tasks`, `bijli bill ka task add karo`.
- Dates: today/aaj, tomorrow/kal, day after tomorrow/parso, weekdays (on friday),
  times (at 6pm, 6 baje). Priority: urgent/important/zaruri = high, someday = low.
- List: `what's pending`, `my tasks`, `aaj ke tasks`, `pending kya hai`.
- Finish: `done 2` (number from the list), `mark pay bill as done`, `pay bill ho gaya`.
- Delete: `delete task milk`, `remove milk from my tasks`.
- A task with a clock time reminds you at that time; Done on that reminder completes the task.
- Unfinished tasks from earlier days move to today (Settings → Tasks & reminders).

## Notes

- `note: call Rahul about project`, `save a note buy new charger`, `note down …`.
- Notes appear on the Notes screen and Home; edit them there.

## Reminders

- `remind me in 10 minutes to drink water`, `remind me at 9pm to call papa`,
  `kal subah 8 baje yaad dila dena gym`, `10 min baad remind karna`.
- Repeating: `remind me every day at 8am to take medicine`, `every week …`.
- A Windows notification pops up with **Done** and **Snooze** (default 10 minutes,
  Settings → Tasks & reminders → Snooze for). Missed reminders (PC was off) say when they were due.
- Reminders only fire on the laptop while Ultron runs (it keeps running in the tray when you
  close the window). For reminders when the laptop is off, turn on Phone reminders.

## Phone reminders (laptop off)

Get every reminder on your phone through the free **ntfy** app — even when the
laptop is off, asleep, or Ultron is closed. Setup (Settings → Phone reminders):

1. Install the ntfy app (Android Play Store / iPhone App Store).
2. Turn on **Send reminders to my phone** — a private topic name is made for you.
3. In the app: + → Subscribe to topic → type that topic (server ntfy.sh).
4. Click **Send test to phone**. On Android allow ntfy notifications and set its
   battery use to Unrestricted.

Modes: **Only if the laptop can't show it** (default) — the phone gets it 2 minutes
after the due time unless the laptop already showed it. **Always** — phone and laptop
both ring on time. Finishing/deleting a task or reminder cancels the phone push.
Limit: ntfy.sh holds a reminder up to 3 days ahead; later ones are sent once they are
within 3 days, so Ultron must run at least once in that window. The topic works like a
password — keep it private; the reminder text passes through the ntfy server (use your
own ntfy server for full privacy).

## Daily briefing

- Every morning (default 8:00) Ultron posts today's plan in chat, shows a notification
  and speaks a short summary: overdue items, today's tasks, reminders, what to do first.
- Ask any time: `plan my day`, `aaj ka plan`, `brief me`, or the tray menu → Today's plan.
- If Ultron starts after the "skip if Ultron starts after" time (default 12:00), the
  automatic briefing is skipped that day. Settings → Daily briefing: on/off, time, spoken.
  Set your name in Settings → General so the greeting uses it.

## Automations

- Schedule actions from chat: `open youtube at 9pm`, `open notepad tomorrow at 10am`,
  `open gmail every day at 8am`, or use the Automations screen (+ Create Automation).
- Known websites: YouTube, Gmail, Google, GitHub, WhatsApp, LinkedIn, X/Twitter, ChatGPT,
  or any https:// link. Known apps: Notepad, Calculator, Explorer, and others below.
- Pause or delete automations on the Automations screen.

## Desktop control

- `open notepad`, `open chrome`, `open notepad and type hello`, `type good morning`,
  `press ctrl+s`, `click 500 300`.
- Music/video: `play teri deewani` (plays on YouTube), `youtube pe arijit chalao`,
  `open youtube and play lofi`.
- Apps it knows by name: Notepad, Calculator, Paint, Explorer, CMD, Terminal, PowerShell,
  Chrome, Edge, Firefox, VS Code, Spotify, Word, Excel, Settings — or give a full .exe path.
- It follows fixed command patterns; it does not see or understand the screen.
- Typing and clicking need `pip install -e ".[desktop]"` and can be switched off in
  Settings → Desktop control.

## Memory

- Ultron saves a memory when you say so in a full sentence (very short messages are not
  saved): `remember that my car number is MH12 AB 1234`, `my name is Ayush Kumar Singh`,
  `I prefer short answers in Hinglish`, `call me boss from now on`, `don't forget that …`.
- It uses those memories in later answers. See, add, search and forget them on the
  Memory screen (Ctrl+Shift+M).
- Settings → AI model → Memory search: Keyword (fast) or Semantic (understands meaning,
  needs `pip install -e ".[memory]"`).

## Knowledge base (your documents)

- Add folders or files: Settings → Knowledge (Add folder…, Add files…), or in chat
  `add C:\Users\me\Documents\Office to knowledge`, `knowledge add D:\policy.pdf`,
  `C:\Notes ko knowledge me add karo`.
- Then ask normally: "when does my rent agreement end?" — the answer lists the
  sources, e.g. 📄 Sources: rent.pdf (page 2).
- Only your documents: `ask docs …`, `/docs …`, `mere documents me …`,
  `according to my documents …`. Search without the AI: `search docs passport number`.
- Manage: `my documents` (list), `reindex knowledge`, `knowledge remove 2`.
- Reads PDF, Word .docx, PowerPoint .pptx, Excel .xlsx, text, Markdown, CSV/JSON,
  HTML and code; images and scans with "Read text from images" on. Hindi works.
- Changed files are re-read automatically (every 30 minutes by default); everything
  stays on this PC in data/knowledge.db.

## Skills from GitHub

- `install skill anthropics/skills`, `install https://github.com/owner/repo`,
  `install skill ./sample_skills/pdf-page-splitter`, or Settings → Skills.
- Use: just ask, or call it by name: `/pdf merge a.pdf b.pdf`, "use the pdf skill to …".
- Tell it what a skill is for: `install owner/repo for filling pdf forms`,
  `pdf skill is for government forms` — then it is used automatically.
- Manage: `my skills`, `update skills`, `remove skills owner/repo`, `turn off skill pdf`.
- Skill scripts are off by default; allow them per skill in Settings → Skills, and Ultron
  still asks before each run ("say run / haan").

## Running in the background and 24/7

- Closing the window hides Ultron to the system tray (near the clock); reminders keep
  working. Quit from the tray menu → Quit Ultron.
- Tray menu: Open Ultron, Start with Windows, Today's plan, Send test notification, Quit.
- **Start with Windows**: tray menu or Settings → General. Ultron then starts hidden at sign-in.
- Only one Ultron runs at a time; starting it again brings the window forward.
- To keep it running 24 hours: keep the laptop plugged in, set sleep to Never when
  plugged in (`powercfg /change standby-timeout-ac 0`), set "closing the lid" to Do
  nothing, and turn on Phone reminders for the times the laptop is off anyway.
- After `git pull`, start Ultron again: the new version replaces the running one.

## Settings and where things are

- Open Settings from the sidebar gear, the profile letter, or Ctrl+K → System status.
- Every change saves at once to data/config.yaml (only changed values are stored).
  Changes that need a restart show a **Restart now** bar.
- Settings → Developer: open the settings file, data folder or logs, test notification,
  reset all settings, diagnostics.
- Settings → System status: checks Ollama, voice, speech recognition, microphone,
  notifications, phone reminders, knowledge base and Start with Windows.

## Troubleshooting

- **AI not answering / "Ollama is not running"**: start Ollama, check
  Settings → System status; make sure the model in Settings → AI model is installed
  (`ollama pull llama3.2`).
- **No Windows pop-ups**: Settings → Tasks & reminders → Pop-up notifications on; Windows
  Settings → Notifications on for Python/Ultron; try Settings → Developer → Test notification.
- **Phone gets nothing**: subscribe to the exact topic in the ntfy app, Send test to phone,
  allow ntfy to run in the background; System status shows the last error.
- **Voice not working**: `pip install -e ".[voice]"`, check the microphone in System status.
- **Slow answers**: pick a smaller model in Settings → AI model, or keep Ollama loaded longer
  (ollama.keep_alive in the config).
- Logs are in data/logs (Settings → Developer → Open logs).

## Privacy

- Chats, memory, tasks and documents stay on this PC (data folder). The AI runs locally
  in Ollama.
- What leaves the PC: phone reminders (through the ntfy server, only when turned on),
  skill downloads from GitHub, and websites you ask it to open.
