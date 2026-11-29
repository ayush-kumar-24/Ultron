"""Knowledge base: read documents, index them, search, and answer from them in chat."""

from __future__ import annotations

import os
import time
import zipfile
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from maira.core.bus.event_bus import EventBus
from maira.infrastructure.persistence.sqlite.connection import SqliteStorage
from maira.infrastructure.persistence.sqlite.migrations import apply_migrations
from maira.infrastructure.persistence.sqlite.repositories import ConversationRepository
from maira.modules.brain.service import BrainService
from maira.modules.brain.streaming import TOPIC_COMPLETE
from maira.modules.knowledge_base.chat import KnowledgeChat
from maira.modules.knowledge_base.indexing import Section, chunk_sections, extract_sections, is_supported
from maira.modules.knowledge_base.service import KnowledgeService, query_terms
from maira.modules.knowledge_base.store import KnowledgeStore
from tests.unit.test_brain_service import FakeLLM

RENT = (
  "Rent Agreement\n\nThis rental agreement is between Ayush (tenant) and Mr. Sharma (owner).\n\n"
  "The monthly rent is Rs 18,500, due on the 5th of every month. The agreement ends on "
  "31 March 2027. A security deposit of Rs 40,000 is held by the owner."
)
INSURANCE = "Car insurance\n\nPolicy number: HDFC-ERGO-7781-2290. Renewal date is 14 August 2026."
HINDI = "दवाई की सूची\n\nसुबह: विटामिन डी। रात: कैल्शियम की गोली खाने के बाद।"


def _write(path: Path, text: str) -> Path:
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(text, encoding="utf-8")
  return path


def _docx(path: Path, paragraphs: list[str]) -> Path:
  body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
  xml = (
    '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
    f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
  )
  with zipfile.ZipFile(path, "w") as z:
    z.writestr("word/document.xml", xml)
  return path


def _pptx(path: Path, slides: list[str]) -> Path:
  with zipfile.ZipFile(path, "w") as z:
    for number, text in enumerate(slides, start=1):
      z.writestr(
        f"ppt/slides/slide{number}.xml",
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp>'
        f"<p:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>",
      )
  return path


def _xlsx(path: Path) -> Path:
  s = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
  r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
  with zipfile.ZipFile(path, "w") as z:
    z.writestr("xl/workbook.xml", f'<workbook xmlns="{s}" xmlns:r="{r}"><sheets>'
               '<sheet name="Budget" sheetId="1" r:id="rId1"/></sheets></workbook>')
    z.writestr("xl/_rels/workbook.xml.rels",
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
    z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{s}"><si><t>Groceries</t></si><si><t>Electricity</t></si></sst>')
    z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{s}"><sheetData>'
               '<row><c t="s"><v>0</v></c><c><v>6200</v></c></row>'
               '<row><c t="s"><v>1</v></c><c><v>1450</v></c></row></sheetData></worksheet>')
  return path


@pytest.fixture
def service(tmp_path: Path) -> KnowledgeService:
  storage = SqliteStorage(tmp_path / "kb.db")
  yield KnowledgeService(KnowledgeStore(storage))
  storage.close()


@pytest.fixture
def docs(tmp_path: Path) -> Path:
  root = tmp_path / "Documents"
  _write(root / "home" / "rent agreement.txt", RENT)
  _write(root / "car" / "insurance.md", INSURANCE)
  _write(root / "health" / "dawai.txt", HINDI)
  _write(root / "node_modules" / "junk.txt", "rent rent rent rent")  # never indexed
  _write(root / ".hidden" / "secret.txt", "rent")
  (root / "photo.bin").write_bytes(b"\x00\x01")
  return root


# --- reading files ------------------------------------------------------------------------

def test_reads_office_html_and_text(tmp_path) -> None:
  word = extract_sections(_docx(tmp_path / "a.docx", ["Leave policy", "Twenty days paid leave."]))
  assert word[0].text == "Leave policy\nTwenty days paid leave."
  slides = extract_sections(_pptx(tmp_path / "b.pptx", ["Q3 plan", "Hire two engineers"]))
  assert [(s.location, s.text) for s in slides] == [("slide 1", "Q3 plan"), ("slide 2", "Hire two engineers")]
  sheet = extract_sections(_xlsx(tmp_path / "c.xlsx"))
  assert sheet[0].location == "sheet Budget" and "Groceries | 6200" in sheet[0].text
  html = _write(tmp_path / "d.html", "<html><head><style>x{}</style></head><body><p>Hello</p><script>bad()</script>"
                "<p>World &amp; more</p></body></html>")
  assert extract_sections(html)[0].text == "Hello\n\nWorld & more"
  utf16 = tmp_path / "e.txt"
  utf16.write_bytes("नमस्ते".encode("utf-16"))
  assert extract_sections(utf16)[0].text == "नमस्ते"


def test_reads_pdf_pages(tmp_path) -> None:
  fitz = pytest.importorskip("fitz")
  pdf = fitz.open()
  for text in ("First page about salary slips", "Second page: PF number MH/12345"):
    pdf.new_page().insert_text((72, 72), text)
  path = tmp_path / "f.pdf"
  pdf.save(path)
  sections = extract_sections(path)
  assert [s.location for s in sections] == ["page 1", "page 2"]
  assert "MH/12345" in sections[1].text


def test_supported_types() -> None:
  assert is_supported(Path("x.PDF")) and is_supported(Path("notes.md")) and is_supported(Path("a.py"))
  assert not is_supported(Path("movie.mp4")) and not is_supported(Path("photo.jpg"))
  assert is_supported(Path("photo.jpg"), ocr=True)


def test_chunks_fit_and_overlap() -> None:
  text = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(20))
  chunks = chunk_sections([Section(text, "page 2")], target=500, overlap=80)
  assert len(chunks) > 5
  assert all(len(c.text) <= 500 + 80 + 1 for c in chunks)
  assert all(c.location == "page 2" for c in chunks)
  assert [c.ord for c in chunks] == list(range(len(chunks)))
  # Overlap: each chunk starts with the end of the previous one.
  assert chunks[1].text[:20] in chunks[0].text
  long_line = chunk_sections([Section("x" * 2000)], target=500, overlap=0)
  assert [len(c.text) for c in long_line] == [500, 500, 500, 500]


def test_query_terms_drop_filler_words() -> None:
  assert query_terms("What is my rent agreement end date?") == ["rent", "agreement", "end", "date"]
  assert query_terms("mera kiraya kitna hai") == ["kiraya"]
  assert query_terms("hi how are you") == ["hi"]


# --- indexing ----------------------------------------------------------------------------------

def test_add_folder_indexes_supported_files_only(service, docs) -> None:
  result = service.add(str(docs))
  assert result.ok
  (source,) = service.sources()
  assert source.kind == "folder" and source.documents == 3 and source.failed == 0
  assert "3 file(s)" in service.state_of(source)
  found = service.search("rent agreement end date")
  assert found[0].title == "rent agreement.txt"
  assert all("junk" not in p.document_path and "secret" not in p.document_path for p in found)


def test_reindex_picks_up_changes_and_deletions(service, docs) -> None:
  service.add(str(docs))
  assert service.search("passport") == []
  _write(docs / "passport.txt", "Passport number Z1234567, valid till 2031.")
  (docs / "car" / "insurance.md").unlink()
  rent = docs / "home" / "rent agreement.txt"
  rent.write_text(RENT.replace("18,500", "21,000"), encoding="utf-8")
  os.utime(rent, (time.time() + 5, time.time() + 5))
  updated, removed, failed = service.index_source(service.sources()[0])
  assert (updated, removed, failed) == (2, 1, 0)
  assert service.search("passport number")[0].title == "passport.txt"
  assert service.search("HDFC policy") == []
  assert "21,000" in service.search("monthly rent")[0].text
  # Nothing changed: nothing is re-read.
  assert service.index_source(service.sources()[0]) == (0, 0, 0)


def test_unreadable_and_big_files_are_reported(service, tmp_path) -> None:
  root = tmp_path / "mixed"
  _write(root / "ok.txt", "fine text about budgets")
  (root / "broken.docx").write_bytes(b"not a zip")
  _write(root / "big.txt", "x" * (2 * 1024 * 1024))
  service.max_file_mb = 1
  service.add(str(root))
  (source,) = service.sources()
  assert source.failed == 2
  errors = dict(service.store.failed_documents(source.id))
  assert "bigger than 1 MB" in errors[str(root / "big.txt")]
  assert "cannot open" in errors[str(root / "broken.docx")]


def test_add_validates_and_avoids_duplicates(service, docs) -> None:
  assert not service.add("").ok
  assert "can't find" in service.add(str(docs / "missing")).message
  assert service.add(str(docs)).ok
  assert "already in" in service.add(str(docs)).message
  assert "already covered" in service.add(str(docs / "home")).message
  assert "can't read" in service.add(str(docs / "photo.bin")).message


def test_remove_forgets_everything_from_a_source(service, docs) -> None:
  service.add(str(docs))
  source = service.find_source("1")
  assert source is not None and service.find_source("Documents") == source
  assert service.remove(source.id)
  assert service.sources() == [] and service.store.totals() == (0, 0)
  assert service.search("rent") == []


def test_background_thread_indexes(service, docs) -> None:
  service.start()
  try:
    service.add(str(docs))
    deadline = time.time() + 10
    while time.time() < deadline and not service.search("insurance policy"):
      time.sleep(0.05)
    assert service.search("insurance policy")[0].title == "insurance.md"
  finally:
    service.stop()


# --- answering ---------------------------------------------------------------------------------

def test_context_only_when_the_documents_really_match(service, docs) -> None:
  service.add(str(docs))
  context = service.context_for("when does my rent agreement end?")
  assert context is not None
  assert "31 March 2027" in context.prompt and "rent agreement.txt" in context.prompt
  assert context.sources_line == "📄 Sources: rent agreement.txt"
  assert service.context_for("hello, how are you today?") is None
  assert service.context_for("write a poem about the moon") is None
  # Hindi works too.
  hindi = service.context_for("रात को कौन सी गोली")
  assert hindi is not None and "कैल्शियम" in hindi.prompt
  # Explicit requests use even a weak match; auto-use can be switched off.
  service.auto_use = False
  assert service.context_for("when does my rent agreement end?") is None
  assert service.context_for("deposit", explicit=True) is not None


def test_context_respects_the_budget(service, tmp_path) -> None:
  root = tmp_path / "big"
  for i in range(6):
    _write(root / f"manual{i}.txt", "Warranty claim process for the washing machine. " * 40)
  service.add(str(root))
  service.max_chars = 1000
  context = service.context_for("washing machine warranty claim")
  assert context is not None
  body = context.prompt.split("<<<USER_DOCUMENTS>>>")[1]
  assert len(body) < 1200
  voice = service.context_for("washing machine warranty claim", voice=True)
  assert len(voice.passages) <= 2


def test_rerank_uses_an_embedding_model_when_present(tmp_path, docs) -> None:
  class Encoder:
    def is_available(self) -> bool:
      return True

    def encode(self, text: str) -> list[float]:
      return self.encode_batch([text])[0]

    def encode_batch(self, texts: list[str]) -> list[list[float]]:
      # "Meaning": does the text talk about money?
      return [[1.0, 0.0] if ("rent" in t.lower() or "rs " in t.lower()) else [0.0, 1.0] for t in texts]

  storage = SqliteStorage(tmp_path / "kb2.db")
  service = KnowledgeService(KnowledgeStore(storage), encoder=Encoder())
  service.add(str(docs))
  assert service.search("rent amount")[0].title == "rent agreement.txt"
  storage.close()


# --- chat commands -------------------------------------------------------------------------------

def test_chat_commands(service, docs) -> None:
  chat = KnowledgeChat(service)
  assert "empty" in chat.handle("my documents").text
  assert chat.handle(f"add {docs} to knowledge").text.startswith("Added")
  assert "1 source(s), 3 file(s)" in chat.handle("knowledge list").text
  assert "rent agreement.txt" in chat.handle("search docs security deposit").text
  assert chat.handle("ask docs: what is the deposit?").ask == "what is the deposit?"
  assert chat.handle("mere documents me policy number kya hai").ask == "policy number kya hai"
  assert chat.handle("reindex knowledge").text.startswith("Re-reading")
  assert "No knowledge source" in chat.handle("knowledge remove 9").text
  assert chat.handle("knowledge remove 1").text.startswith("Removed")
  # Not commands: left for the planner / the AI.
  assert chat.handle("add milk to my documents") is None
  assert chat.handle("what is the capital of France") is None
  assert chat.handle("add task buy milk") is None


# --- through the brain ---------------------------------------------------------------------------

class RecordingLLM(FakeLLM):
  def __init__(self, reply: str = "The agreement ends on 31 March 2027.") -> None:
    super().__init__()
    self.reply = reply
    self.options: list[dict | None] = []

  def chat_stream(self, messages: Sequence[dict[str, str]], *, options: dict | None = None) -> Iterator[str]:
    self.calls.append(list(messages))
    self.options.append(options)
    yield self.reply


@pytest.fixture
def brain_setup(tmp_path, service, docs):
  storage = SqliteStorage(tmp_path / "brain.db")
  apply_migrations(storage)
  bus = EventBus()
  done: list[str] = []
  used: list = []
  bus.subscribe(TOPIC_COMPLETE, lambda p: done.append(p["content"]))
  bus.subscribe("knowledge.used", lambda p: used.append(p["sources"]))
  llm = RecordingLLM()
  service.add(str(docs))
  brain = BrainService(llm, bus, ConversationRepository(storage), knowledge=service)
  yield brain, llm, done, used
  storage.close()


def test_brain_answers_from_documents_and_cites_them(brain_setup) -> None:
  brain, llm, done, used = brain_setup
  brain.send_message("when does my rent agreement end?")
  system = llm.calls[0][0]["content"]
  assert "<<<USER_DOCUMENTS>>>" in system and "31 March 2027" in system
  assert llm.options[0]["num_ctx"] == 8192
  assert done[-1] == "The agreement ends on 31 March 2027.\n\n📄 Sources: rent agreement.txt"
  assert used == [["rent agreement.txt"]]


def test_brain_small_talk_does_not_touch_documents(brain_setup) -> None:
  brain, llm, done, used = brain_setup
  brain.send_message("how are you?")
  assert "<<<USER_DOCUMENTS>>>" not in llm.calls[0][0]["content"]
  assert "num_ctx" not in (llm.options[0] or {}) and used == []
  assert "Sources" not in done[-1]


def test_brain_commands_and_explicit_questions(brain_setup) -> None:
  brain, llm, done, _used = brain_setup
  brain.send_message("my documents")
  assert llm.calls == [] and "3 file(s)" in done[-1]
  brain.send_message("ask docs what is the weather in Goa")
  assert llm.calls == [] and "couldn't find anything" in done[-1]
  # "tomorrow" inside an ask-docs question must not create a reminder.
  brain.send_message("ask docs is rent due tomorrow? check the deposit")
  assert len(llm.calls) == 1 and "<<<USER_DOCUMENTS>>>" in llm.calls[0][0]["content"]


def test_brain_voice_gets_short_context_without_sources_line(brain_setup) -> None:
  brain, llm, done, _used = brain_setup
  brain.send_message("when does my rent agreement end", voice=True)
  assert "<<<USER_DOCUMENTS>>>" in llm.calls[0][0]["content"]
  assert "Sources" not in done[-1]
