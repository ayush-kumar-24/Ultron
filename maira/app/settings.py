"""Typed application settings."""

from dataclasses import dataclass, field

from maira.infrastructure.config.yaml_loader import deep_merge, load_yaml
from maira.shared.utils.paths import default_config_path, user_config_path


@dataclass(frozen=True)
class OllamaSettings:
  host: str
  model: str
  timeout_seconds: float
  keep_alive: str


@dataclass(frozen=True)
class AppSettings:
  name: str
  offline_first: bool


@dataclass(frozen=True)
class PathSettings:
  data_dir: str
  plugins_dir: str


@dataclass(frozen=True)
class MemorySettings:
  embedding_model: str
  chroma_path: str
  recall_top_k: int
  background_encoding: bool
  recall_mode: str


@dataclass(frozen=True)
class ContextSettings:
  max_memories: int
  max_context_chars: int
  show_debug: bool
  history_messages: int
  log_latency: bool


@dataclass(frozen=True)
class VoiceSettings:
  enabled: bool
  whisper_model: str
  whisper_device: str
  whisper_compute_type: str
  sample_rate: int
  stt_provider: str
  tts_provider: str
  tts_engine: str
  tts_voice: str
  # Chatterbox / Indic Parler (voice_envs, see scripts/setup_voice.py)
  tts_device: str
  tts_language: str
  tts_reference_audio: str
  tts_speaker: str
  tts_exaggeration: float
  tts_lang: str
  allow_tts_fallback: bool
  language: str
  silence_seconds: float
  max_reply_tokens: int
  auto_speak: bool
  interrupt_on_speech: bool
  max_model_download_gb: float
  chunk_min_chars: int
  chunk_max_chars: int
  warmup: bool
  whisper_beam_size: int


@dataclass(frozen=True)
class DesktopSettings:
  enabled: bool
  allow_input: bool


@dataclass(frozen=True)
class BackgroundSettings:
  close_to_tray: bool
  start_minimized: bool


@dataclass(frozen=True)
class NotificationSettings:
  enabled: bool
  windows_toast: bool
  snooze_minutes: int


@dataclass(frozen=True)
class BriefingSettings:
  enabled: bool
  time: str  # "HH:MM", local time
  until: str  # after this, skip today's automatic briefing
  speak: bool
  name: str  # used in the greeting


@dataclass(frozen=True)
class TaskSettings:
  remind_at_due: bool  # a task with a clock time gets a reminder then
  roll_over: bool  # unfinished tasks from earlier days move to today


@dataclass(frozen=True)
class SkillSettings:
  enabled: bool
  auto_use: bool  # pick a matching skill without being asked
  max_chars: int  # skill text added to the prompt
  context_window: int  # Ollama num_ctx while a skill is active
  script_timeout: int  # seconds per approved script run


@dataclass(frozen=True)
class PhoneSettings:
  enabled: bool  # also schedule reminders on the ntfy phone app
  server: str  # ntfy server, https://ntfy.sh or your own
  topic: str  # private topic the phone subscribes to
  token: str  # optional access token (reserved topic / own server)
  mode: str  # backup = only if the laptop could not show it | always
  grace_minutes: int  # backup mode: phone rings this long after the due time


@dataclass(frozen=True)
class KnowledgeSettings:
  enabled: bool
  auto_use: bool  # look in your documents for every question
  max_passages: int  # passages added to the prompt
  max_chars: int  # characters of document text added to the prompt
  context_window: int  # Ollama num_ctx while documents are in the prompt
  rescan_minutes: int  # re-read changed files this often (0 = only on request)
  max_file_mb: int  # bigger files are skipped
  ocr_images: bool  # read text from images (slow)


@dataclass(frozen=True)
class Settings:
  app: AppSettings
  paths: PathSettings
  ollama: OllamaSettings
  memory: MemorySettings
  context: ContextSettings
  voice: VoiceSettings
  desktop: DesktopSettings
  background: BackgroundSettings
  notifications: NotificationSettings
  briefing: BriefingSettings
  tasks: TaskSettings
  skills: SkillSettings = field(
    default_factory=lambda: SkillSettings(True, True, 6000, 8192, 120)
  )
  phone: PhoneSettings = field(
    default_factory=lambda: PhoneSettings(False, "https://ntfy.sh", "", "", "backup", 2)
  )
  knowledge: KnowledgeSettings = field(
    default_factory=lambda: KnowledgeSettings(True, True, 4, 3500, 8192, 30, 25, False)
  )

  @property
  def app_name(self) -> str:
    return self.app.name


def load_settings() -> Settings:
  raw = load_yaml(default_config_path())
  user = load_yaml(user_config_path())
  merged = deep_merge(raw, user)

  app_raw = merged.get("app", {})
  paths_raw = merged.get("paths", {})
  ollama_raw = merged.get("ollama", {})
  memory_raw = merged.get("memory", {})
  context_raw = merged.get("context", {})
  voice_raw = merged.get("voice", {})
  desktop_raw = merged.get("desktop", {})
  background_raw = merged.get("background", {})
  notifications_raw = merged.get("notifications", {})
  briefing_raw = merged.get("briefing", {})
  tasks_raw = merged.get("tasks", {})
  skills_raw = merged.get("skills", {})
  phone_raw = merged.get("phone", {}) or {}
  knowledge_raw = merged.get("knowledge", {}) or {}
  stt_raw = voice_raw.get("stt", {}) if isinstance(voice_raw.get("stt"), dict) else {}
  tts_raw = voice_raw.get("tts", {}) if isinstance(voice_raw.get("tts"), dict) else {}
  behavior_raw = voice_raw.get("behavior", {}) if isinstance(voice_raw.get("behavior"), dict) else {}
  limits_raw = voice_raw.get("limits", {}) if isinstance(voice_raw.get("limits"), dict) else {}

  # The nested `voice.tts.provider` wins: it is what users set in data/config.yaml.
  tts_provider = str(
    tts_raw.get("provider")
    or voice_raw.get("tts_provider")
    or voice_raw.get("tts_engine", "kokoro")
  )
  stt_provider = str(
    voice_raw.get("stt_provider") or stt_raw.get("provider") or "faster_whisper"
  )

  return Settings(
    app=AppSettings(
      name=str(app_raw.get("name", "Ultron")),
      offline_first=bool(app_raw.get("offline_first", True)),
    ),
    paths=PathSettings(
      data_dir=str(paths_raw.get("data_dir", "data")),
      plugins_dir=str(paths_raw.get("plugins_dir", "plugins_external")),
    ),
    ollama=OllamaSettings(
      host=str(ollama_raw.get("host", "http://127.0.0.1:11434")),
      model=str(ollama_raw.get("model", "llama3.2:latest")),
      timeout_seconds=float(ollama_raw.get("timeout_seconds", 120)),
      keep_alive=str(ollama_raw.get("keep_alive", "30m")),
    ),
    memory=MemorySettings(
      embedding_model=str(
        memory_raw.get("embedding_model", "sentence-transformers/all-MiniLM-L6-v2")
      ),
      chroma_path=str(memory_raw.get("chroma_path", "data/chroma")),
      recall_top_k=int(memory_raw.get("recall_top_k", 5)),
      background_encoding=bool(memory_raw.get("background_encoding", True)),
      recall_mode=str(memory_raw.get("recall_mode", "keyword")),
    ),
    context=ContextSettings(
      max_memories=int(context_raw.get("max_memories", 5)),
      max_context_chars=int(context_raw.get("max_context_chars", 2000)),
      show_debug=bool(context_raw.get("show_debug", False)),
      history_messages=int(context_raw.get("history_messages", 24)),
      log_latency=bool(context_raw.get("log_latency", True)),
    ),
    voice=VoiceSettings(
      enabled=bool(voice_raw.get("enabled", True)),
      whisper_model=str(
        stt_raw.get("model") or voice_raw.get("whisper_model", "base")
      ),
      whisper_device=str(
        stt_raw.get("device") or voice_raw.get("whisper_device", "cpu")
      ),
      whisper_compute_type=str(voice_raw.get("whisper_compute_type", "int8")),
      sample_rate=int(voice_raw.get("sample_rate", 16000)),
      stt_provider=stt_provider,
      tts_provider=tts_provider,
      tts_engine=str(voice_raw.get("tts_engine", tts_provider)),
      tts_voice=str(tts_raw.get("voice") or voice_raw.get("tts_voice", "af_heart")),
      tts_device=str(tts_raw.get("device") or "auto"),
      tts_language=str(tts_raw.get("language") or "auto"),
      tts_reference_audio=str(tts_raw.get("reference_audio") or ""),
      tts_speaker=str(tts_raw.get("speaker") or "Divya"),
      tts_exaggeration=float(tts_raw.get("exaggeration", 0.5)),
      tts_lang=str(voice_raw.get("tts_lang", "a")),
      allow_tts_fallback=bool(voice_raw.get("allow_tts_fallback", False)),
      language=str(voice_raw.get("language") or ""),
      silence_seconds=float(
        behavior_raw.get("silence_timeout") or voice_raw.get("silence_seconds", 0.9)
      ),
      max_reply_tokens=int(voice_raw.get("max_reply_tokens", 64)),
      auto_speak=bool(behavior_raw.get("auto_speak", voice_raw.get("auto_speak", True))),
      interrupt_on_speech=bool(
        behavior_raw.get("interrupt_on_speech", voice_raw.get("interrupt_on_speech", True))
      ),
      max_model_download_gb=float(
        limits_raw.get("max_model_download_gb", voice_raw.get("max_model_download_gb", 1))
      ),
      chunk_min_chars=int(voice_raw.get("chunk_min_chars", 16)),
      chunk_max_chars=int(voice_raw.get("chunk_max_chars", 90)),
      warmup=bool(voice_raw.get("warmup", True)),
      whisper_beam_size=int(
        stt_raw.get("beam_size") or voice_raw.get("whisper_beam_size", 5)
      ),
    ),
    desktop=DesktopSettings(
      enabled=bool(desktop_raw.get("enabled", True)),
      allow_input=bool(desktop_raw.get("allow_input", True)),
    ),
    background=BackgroundSettings(
      close_to_tray=bool(background_raw.get("close_to_tray", True)),
      start_minimized=bool(background_raw.get("start_minimized", False)),
    ),
    notifications=NotificationSettings(
      enabled=bool(notifications_raw.get("enabled", True)),
      windows_toast=bool(notifications_raw.get("windows_toast", True)),
      snooze_minutes=max(1, int(notifications_raw.get("snooze_minutes", 10))),
    ),
    briefing=BriefingSettings(
      enabled=bool(briefing_raw.get("enabled", True)),
      time=str(briefing_raw.get("time", "08:00")),
      until=str(briefing_raw.get("until", "12:00")),
      speak=bool(briefing_raw.get("speak", True)),
      name=str(briefing_raw.get("name") or ""),
    ),
    tasks=TaskSettings(
      remind_at_due=bool(tasks_raw.get("remind_at_due", True)),
      roll_over=bool(tasks_raw.get("roll_over", True)),
    ),
    skills=SkillSettings(
      enabled=bool(skills_raw.get("enabled", True)),
      auto_use=bool(skills_raw.get("auto_use", True)),
      max_chars=max(1000, int(skills_raw.get("max_chars", 6000))),
      context_window=max(2048, int(skills_raw.get("context_window", 8192))),
      script_timeout=max(5, int(skills_raw.get("script_timeout", 120))),
    ),
    phone=PhoneSettings(
      enabled=bool(phone_raw.get("enabled", False)),
      server=str(phone_raw.get("server") or "https://ntfy.sh").strip(),
      topic=str(phone_raw.get("topic") or "").strip(),
      token=str(phone_raw.get("token") or "").strip(),
      mode="always" if str(phone_raw.get("mode", "backup")) == "always" else "backup",
      grace_minutes=max(0, int(phone_raw.get("grace_minutes", 2))),
    ),
    knowledge=KnowledgeSettings(
      enabled=bool(knowledge_raw.get("enabled", True)),
      auto_use=bool(knowledge_raw.get("auto_use", True)),
      max_passages=max(1, int(knowledge_raw.get("max_passages", 4))),
      max_chars=max(500, int(knowledge_raw.get("max_chars", 3500))),
      context_window=max(2048, int(knowledge_raw.get("context_window", 8192))),
      rescan_minutes=max(0, int(knowledge_raw.get("rescan_minutes", 30))),
      max_file_mb=max(1, int(knowledge_raw.get("max_file_mb", 25))),
      ocr_images=bool(knowledge_raw.get("ocr_images", False)),
    ),
  )
