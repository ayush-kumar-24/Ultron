"""Knowledge base module — local document corpus and search.

Indexes the user's folders and files for full-text (SQLite FTS5) retrieval,
re-ranked by meaning when an embedding model is installed. Implements
``core.interfaces.knowledge``.
"""
