# myLibrary

## Shared AI development rules (read first)

@docs/AI_DEVELOPMENT.md

- Claude Code and Codex follow the same shared development rules in `docs/AI_DEVELOPMENT.md`
  (roles, approval gates, code style, tests, handoff); `AGENTS.md` is Codex's entry point to it.
- Both agents also respect this file's myLibrary architecture and data-safety rules below; where
  two rules differ, the stricter data-safety rule wins and the conflict is reported to the owner.
- Only one agent writes to the working tree at a time (the Implementer); the other acts as the
  Independent Reviewer and does not edit it.
- Commits and pushes always need the owner's separate, explicit approval, each one.

The rest of this file is the project-specific reference and is unchanged by the shared rules.

A general study tool for learning from your own PDF books (any subject): reading view with
English–Chinese lookup and subject glossaries, book search, progress, shelves, notes, topic notes,
and per-chapter Python scripts for checking a book's worked examples. No marimo/notebooks.
Keep the tool subject-neutral: nothing in `scripts/` should assume optics. The repo is public;
the books never go in it. See README.md (the project homepage) and docs/USER_GUIDE.md (the
full bilingual manual). Its three pillars are learning, reading and note-taking; executable
learning (chapter scripts, `code/`) is an optional differentiator, never a required path.

## Working on this project (always apply)

**Where things are (restructured 2026-11-09):**
- `ROADMAP.md`: the active plan. Section 2 names **the current approved milestone**; section
  11 is the current list of open bugs and limitations (IDs like D18, B5, L20).
- `docs/history/ROADMAP_HISTORY.md`: the earlier roadmap, kept unchanged: the architecture
  and gap analysis of 2026-11-06, full bug descriptions, task designs (task 4's section 5:
  notes and passages, approved decisions), verification records. Read the parts the current
  milestone needs.
- `DEVELOPMENT_SPEC.md`: the product and technical spec (pillars, requirements FR-*, the
  anchor model, data safety, non-goals); `docs/history/DEVELOPMENT_SPEC_v1.md` is the original
  brief.
- `docs/COMPETITIVE_ANALYSIS.md`: the qualified comparison with BookxNote Pro, MarginNote 5,
  Zotero 10, Zotero + Obsidian, Readwise Reader and ReadPaper (sources, verification dates;
  facts, secondary sources, inferences and hypotheses labelled apart). Don't add competitor
  claims without a source, and never present a hypothesis as proven demand: it is desk
  research, not a user survey (validation plan: DEVELOPMENT_SPEC section 16).
- `docs/USER_GUIDE.md`: the user manual (formerly the README); `docs/LIBRARIES.md`: several
  libraries and the Test & Demo library.

At the start of any development session, read ROADMAP.md, and DEVELOPMENT_SPEC.md for the
goals, principles and constraints (local-first, offline-first, optional network and AI, no
destructive migrations, no rewrites). Work through the current milestone (ROADMAP section 2)
in order; don't start the next milestone, the later priorities (P2–P5) or the proposed new
items (E1–E4, R1–R3; G1, X1, U1–U3 are approved planning directions, not started), or features
outside it, unless the user asks; a competitor's feature is
no reason to change the order. Keep ROADMAP.md current in the same change as the code: tick
finished items with their commit, add bugs and limitations you find to section 11 (name the
function or file; line numbers drift), move ones you fix to "fixed", and update DEVELOPMENT_SPEC
when the architecture changes. Never edit the history files except to fix a broken link. If a
plan changes, change the file rather than leaving it stale. Don't claim a feature works unless
it was verified; say when browser, Windows-specific or package testing wasn't done. Keep the
user guide's feature-status table (section 15) in step.

**Document identity: the UUID, and only the UUID (v0.3 task 3).**
- Every document has a permanent UUID4 in `catalog.csv`'s `id` column. `catalog.load()`
  returns `{id: row}`.
- The id is the only identity:
  - every per-document API takes `id`;
  - the reading log is keyed by id;
  - the search index, chapter-page cache and jobs (`doc_id`) use it;
  - the reader gets `&id=`;
  - `/read/<id>` is the lasting link;
  - all new references (anchors, annotations, topic links) use it.
- The `slug` is only the human-readable name: the base of the file and folder names
  (`books/<slug>.pdf`, `notes/<slug>/`, `examples/<slug>/`). Find a document's paths through
  its row (`file`, `notes`; `add_book.notes_dir_of`, `examples_dir_of`), never by building them
  from a slug you were given. `catalog.by_slug` is only for a name a person typed, or a file's
  own name.
- A document leaving the library leaves a tombstone in `retired-documents.json`
  (`catalog.retire` before `catalog.remove`):
  - merged into another: `resolve()` follows it, and its reading history counts for the kept
    document, with the records never rewritten;
  - removed: it keeps its title.
- Renaming (`add_book.rename_document`) is journaled in `.myLibrary/operations/`.
  `recover_operations()` at start rolls back an interrupted one.
- An old-format catalog (no `id`) is refused, never upgraded silently: the one-time
  `scripts/migrate_ids.py` (dry run, `--apply`, `--resume`, `--rollback`, `--check`; journal and
  backups in `.myLibrary/migrations/`) converts it. Never add a slug-keyed reference or a
  compatibility layer back.

**Protect the user's data.** Notes, vocabulary, topic notes, reading log, review progress,
marks in PDFs, `catalog.csv` and `library.toml` are the user's work. Never delete them; move to
the library's `archive/` (`add_book.move_to_archive`, which refuses anything outside the
library's folders).

**Write files through `scripts/safe_io.py`, never with `Path.write_text` or `open("w")`:**
- `write_text`/`write_bytes` are atomic, also past Windows' 260-character path limit
  (`safe_io._os_path` at the OS call). Checking or following a path that may be long goes
  through `safe_io.exists`/`is_file`/`real_path`, not `Path.exists`/`resolve`.
- A read-change-write goes through `update_text`/`update_json` (they take the file's lock), or
  holds `safe_io.lock_for(path)`.
- Catalog changes go through `catalog.upsert`/`set_field`/`remove`.
- JSON goes through `load_json`: `cache=True` for rebuildable caches; user data keeps a `.bak`
  and raises `DamagedFile` rather than being replaced.
- Several threads write at once (one per job, plus request threads).
- Steps that move PDFs or take a name hold `add_book.FILING`. Keep anything slow or online out
  of it.
- Multi-step operations that must not be cut off by Quit run inside `safe_io.critical()`.
- Long jobs check `library_jobs._stopping` at safe points.
- B46 (Phase 0 accepted: `0b21d95`, CI run 46421197521): `scripts/fsguard.py` and
  `scripts/safe_move.py` are the shared filesystem-safety foundation (contract v10, frozen in
  `.cache/m7.1-evidence/approved/`). Phase 1 batch 1 (done and accepted: `b734c1e`, CI run
  46660559622 attempt 2; audit trail in `.cache/m7.1-evidence/b46-phase1/batch1/`): `move_to_archive`, `remove_book` (T3,
  `scripts/document_removal.py`) and `recover_operations` go through them;
  T1/T2 and PDF-route/backup admission follow. Archive moves, installs, rollbacks and operation
  records go through them; never add a pathname rename, copy-and-delete or overwrite fallback.
  A record retires only inside the LIVE_GAP session (`retire_record` requires it); T3 decides
  only from authoritative catalog evidence (`document_removal.CatalogEvidence`, never a .bak):
  a row is absent only in a strictly parsed, valid catalog (`catalog.verified_rows`); a present
  tombstone key with a malformed value (null too) is damage; the row and the tombstone change
  only from the active version just verified, under their locks (`catalog.remove_verified`,
  `retire_exact`, `unretire_exact`; ordinary reads and writes stay as they are); its record
  accounts for all three candidates (moved or verified absent), each bound to the document
  (`document_removal.candidate_places`; an archived target only where its placement evidence
  says, on the document's archive folder), and retires inside its LIVE_GAP session (owner
  decision, 2026-11-30). Records and the verdict map are read only through
  `fsguard.Operations.read`, decoded strictly (`safe_io.strict_loads`); remnant content keeps
  v10's own reading (`remnant_evidence`). Terminal admission (`removal_settled`) and recovery
  share one held-object check (`fsguard.hold_verified`: identity, final path, one link),
  held through the decision.
  Standalone placements own `LIVE_GAP` (scoped ones also their `DocTxnLock`) from before
  INTENT through retirement accounting (owner decision, 2026-11-30; Codex Round 3);
  a `GapSession` comes only from `live_gap()`, and a source only from the session's own
  `open_source()` (or `open_staged()` under a one-use `StagedAuthority`: one replacement
  attempt's approved output, issued only by the hold that created the attempt folder and
  valid only while that hold is kept, consumed by that record's install to its destination;
  admission, pin and consumption are one transition under `OwnedDir.lock`, a leaf lock).
  Phase 1 batch 2 (accepted as a dormant implementation: `f3cc0a4`, CI run 47814198220
  attempt 1, all six original High findings closed in five review rounds, the required
  native CI passed without mandatory skips; next: Batch 3 planning, owner-authorized only;
  activation needs A1–A14 and a separate approval; power-loss durability unverified): the T1/T2
  replacement transaction `scripts/pdf_replacement.py` (+ `pdf_correspondence.py`) is
  **dormant until Batch 3**: no production caller (static test), its recovery resolver
  registered only by tests; production start-up keeps replacement records (`place-` with
  `transaction: "replace"`) as they are and reports them, never routing them to the
  standalone resolver. The legacy OCR/bookmarks replacement paths and their risks stay until
  activation. `fsguard.binding_lock` (cross-process, leaf after `LIVE_GAP`) is used only by the
  dormant code: no production catalog exclusion until gate A11. Evidence and the normative
  Round 4 corrections: `.cache/m7.1-evidence/b46-phase1/batch2/`.

**The user's standing rules for development (2026-11-06):**
- Never modify, delete, migrate or overwrite files in the user's real library (outside the
  repository, see below) or in the showcase `library/`.
- Test destructive, concurrency, damage and recovery cases only in temporary folders with
  invented data.
- Don't reset, clean or normalize changes git shows under `library/`, and don't revert
  anything there, unless the user asks for that file explicitly (as on 2026-11-09, after
  checking that their external copy held the change).
- No broad staging (`git add -A`, `git add .`).
- No automatic commits or pushes.
- Explain any production data migration and get agreement before implementing it.

**Checks before calling a change done:** `uv run pytest`, `uv run ruff check .`,
`uv run ruff format --check .` (CI runs the same on Windows). Add or update tests for every
behavior change; test with a temporary library (see `tests/conftest.py`), never the real one.
For reader changes (`reader_static/`, `/read`, saving marks), run and extend the browser tests:
`uv sync --group browser`, then `uv run pytest tests/browser` (Edge; each test on its own
temporary library, settings and server; CI job `browser`, in four parts: `--shard 1/3`,
`--shard 2/3`, `--shard 3/3` (whole files, `tests/browser/shards.py`) and `--notes-closed`). Plain `pytest`
leaves them out.
The library page's JavaScript (`library_page.py`) has few tests (browser: Settings saving
`test_settings_save.py`, the folder picker, rendering, library switching): try it in the browser with
`uv run scripts/library_server.py --port <other port>` and say what you checked.

**Documentation Sync Gate (before every feature, bug-fix or milestone commit; owner, 2026-11-23):**
1. Review `ROADMAP.md`, `docs/USER_GUIDE.md`, `DEVELOPMENT_SPEC.md`, `README.md` and `CLAUDE.md`
   for consistency with the actual implementation.
2. Update only the affected documents.
3. Record the audit in the final implementation report, including each unchanged file and why.
4. Preserve historical audit failures, unresolved limitations and CI evidence.
5. Never claim code is committed, pushed or CI-verified before that has actually succeeded.
6. After CI succeeds, record the exact commit SHA, workflow run ID, attempt number and job results
   in ROADMAP at the next separately approved documentation update.
7. Never create an extra commit automatically just to record CI results.

**Environment:** Windows, Python 3.14 via uv (installed with winget). A terminal opened before
uv was installed won't find it; restart VS Code. Use forward-slash paths and UTF-8 explicitly
when reading/writing text.

**Versions:** `pyproject.toml` `version` is the package version; bump it and rebuild the
package only when the user asks for a package release.

## Product direction: a desktop app later, packaging-friendly now (always apply)

myLibrary is a local-first academic PDF reading, annotation and notes application. It keeps
its Python backend and HTML/CSS/JS frontend (PDF.js, Markdown notes, SQLite and local files,
UUID identity), and will later ship as a Windows desktop app (EXE/installer, a webview window)
**without rewriting the interface**.
- No Electron, React, Qt or other framework switch without a specific reason and the user's
  approval.
- No EXE, installer, desktop-window or licence work until the packaging milestone (ROADMAP
  section 9; details in the history's section 8).
- Core features come first.

Rules for all new code:
- **Resources:**
  - Find the tool's files through `paths.APP`, never the working directory or absolute
    paths.
  - Bundled resources are read-only: PDF.js, Markdown and maths renderers, CSS, fonts.
  - Frontend assets are local files, pinned and checksum-verified, loaded without a network.
    No CDNs at runtime, and no build step.
- **User data:**
  - Data lives only in the library (`paths.LIBRARY`) or the settings file. That covers
    PDFs, notes, marks, vocabulary, reading history, catalog and ids, indexes and caches,
    settings, reference metadata, and migration journals and backups.
  - Never write into the installation folder or a temporary extraction folder.
  - Updates and reinstalls must leave it untouched.
  - Moving the data elsewhere later needs an explicit, verified, backed-up and reversible
    migration, agreed first.
- **Server:**
  - It listens on 127.0.0.1 only, with a configurable port. The port is never part of a
    stored identity: links are found by the `/read/<id>` path, whatever the host and port.
  - It must keep working from a browser (development) and when started by a future desktop
    wrapper: clean startup and shutdown, and the existing duplicate-instance check.
- **Dependencies:** light, pinned, no global tools assumed. Without PDF.js in development,
  the plain-PDF fallback stays.

## Tool vs. library (always keep them apart)

- **The tool**: `scripts/`, `tests/`, docs, `pyproject.toml`. Its own cache (`.cache/reader/`:
  PDF.js + ECDICT) is shared by every library.
- **A library**: one folder with everything personal, for all subjects. `scripts/paths.py`
  decides which: `--library`, env `MYLIBRARY_LIBRARY`, `local.toml` (gitignored), else a new
  `Documents/myLibrary Library` (created and remembered on first start). Scripts use
  `paths.LIBRARY` for data and `paths.APP` for the tool; never build data paths from the
  script's own location.
- **The user's own library is outside the repository** (since 2026-11-09): its folder is the
  default in each computer's `local.toml` (not in git) and may differ between computers. Their
  subject is optical design.
- **`library/` in this repository is a frozen public showcase** (the author's example library,
  as committed): the app never opens or changes it. `paths.FROZEN` lists it with the canonical
  `test_library/`; `paths.ensure_library` refuses both (the server and add_book.py), every
  `safe_io` write into them raises `safe_io.FrozenLocation`, and every script that writes into
  a library calls `paths.refuse_frozen()` first (`tests/test_showcase.py`). Its git tracking
  stays as it is; changing it is a separate, explicit decision of the user's.

**Settings** (`paths.load_settings()` / `save_settings()`): library, `editor` (vscode / notepad /
system / custom + `editor_command` with `{file}`), `python_features`. Stored in `local.toml`, or
in the package in `%APPDATA%/myLibrary/settings.toml`. Notes always open through
`library_server.open_in_editor()`, never a hard-wired editor; never open a `.py` with its default
app (that can run it). Anything that differs between operating systems (opening a file for
editing, the folder dialog, the package's user-data folder `user_data_dir()`) goes in
`scripts/platform_services.py`: Windows behaviour stays as it is, programs get argument lists
(no shell), and its macOS branches are tested with mocks only (ROADMAP X1). The library page's ⚙ Settings edits them; changing the library restarts
the server (`restart_later`). Saving settings (M7.1 S3, DEVELOPMENT_SPEC DS-9): only through
`paths.update_settings` / `save_settings` (one transaction: thread lock + OS lock on
`.myLibrary-local/<name>.lock` beside the real settings file, one 5 s deadline, reread under the
locks, `settings_toml.edit` changes only the given values losslessly or refuses, then
`safe_io.write_bytes`); never regenerate the file. Values are checked as sent, never coerced
(`SETTINGS_TYPES`, `library_server._check_page_settings`); the page sends only changed fields.
`SETTINGS_SOURCE` "explicit" (MYLIBRARY_SETTINGS) may never be missing; reads never turn a
failure into `{}`. One physical destination (`_follow_existing`: same device and file id; Windows
names whose meaning the ordinary form changes refused) for reads, both locks and the write;
read-only wins over "in use"; D3 only when read back unchanged. The start check creates
nothing and takes only "not found" as absence (`lstat`, never `isdir`). Settings symlink tests
use `tests/link_policy.symlink_or_skip` (skips locally only for Windows' missing privilege, 1314;
fails under `MYLIBRARY_REQUIRE_LINK_TESTS=1`). Windows-only checks
(case-sensitive folders, the in-use probe) are in
`platform_services`; `safe_io.ReplaceBlocked` marks exhausted replacement retries.

**The library page does everything without a terminal**: ＋ Add (upload →
`library_jobs.py`: identify, name, register in the background; never asks: `book_meta.fill_gaps`
fills a missing title/year/author from the PDF itself; a name this tool gave before is not
trusted (`OUR_NAME_RE`); repeats (`add_book.repeat_of`: only an identical file by SHA-256 with
size prefilter; a name or title alone never is, see Task 2 in docs/history/ROADMAP_HISTORY.md; nor
a shared ISBN, L21, or DOI, B29: they name a publication or a work, not what a PDF holds, so such
PDFs are kept apart as separate documents and said so, `add_book.sharing_note`; never add an
ISBN or DOI back as proof, nor replace, archive or merge on them) always go
to `archive/` from every path, CLI included, details merge (`fill_details`); no automatic proof
shows two different files to be one document, so nothing replaces a library PDF on its own
(`replace_pdf` stays for a replacement the user confirms, task 6); Refresh runs
`catalog_repeats` for identical files (keeps the richer entry, `info_score`, ties: the older),
`merge_into` copies the other's work (ticks, Last read, written notes into the matching
chapter template, vocabulary, scripts, shelves) before archiving it; both with work: report only; Settings → Clear archive (`library_jobs.clear_archive`) deletes only
documents (.pdf/.djvu/.epub), empty note templates and .gitkeep, and keeps everything else; ⟳ Refresh = `library_jobs.refresh`;
`cryptography` is a core dependency because publisher PDFs are often AES-encrypted),
OCR button for scans (background, progress), ☁ Back up (`scripts/backup.py`: **paused**,
`backup.DEFERRED`, since 2026-11-12: it commits, pushes and changes nothing in git and only says
so, shown as "☁ Back up (paused)" when the library is in a repo with an upstream; the dormant
implementation is kept for a security redesign with five High findings open, ROADMAP L29;
never switch it back on without that redesign and the owner's approval), 💾 Back up
(`scripts/folder_backup.py`: dated zip of everything but PDFs/archive/caches in the Settings
`backup_folder`, `KEEP` 30; with `backup_pdfs`, on in the package, PDFs copied into `PDFs/`
when new or changed, never deleted there; `auto_backup` once a day at start, only if something
changed; shown without git, with a folder set, or while ☁ Back up is paused; M7.1 S2 rules,
DEVELOPMENT_SPEC DS-8: "the same" means the same bytes, never size or time; one backup per
folder at a time (`_one_backup_at_a_time`); everything listed and every name checked before
anything is published; zips never published over another; old zips pruned only after full
success; its writes into the backup folder use its own staging, check and no-overwrite
publication, not `safe_io` (whose swap replaces), and the `\\?\` form for the files it backs up
and writes), Settings (incl. `openalex_key`: sent as a Bearer
header to api.openalex.org only, checked on save; never ask OpenAlex for a key on the user's
behalf), Quit. Keep it that way: every feature the
package needs must work from the page.

**The ready-to-use package** (paid, 9.9 RMB): `uv run scripts/build_package.py` builds
`dist/myLibrary-<version>-win64.zip` from `package/` (launcher `launch.py` with pythonw + log,
`Start myLibrary.cmd`, bilingual `README.txt`, ECDICT license) plus a portable Python with only
the core dependencies, PDF.js and the dictionary. `package.toml` marks package mode
(`paths.IS_PACKAGE`): Python features off. Test a build unzipped in a clean environment (no uv
on PATH, its own USERPROFILE/APPDATA) before calling it done. The launcher's shortcuts go to
the real Desktop and Start menu whatever the profile, so first write the unzipped folder's
path to `<test APPDATA>/myLibrary/shortcuts-for.txt` (skips them), use another `--port`, and
Quit the test server afterwards.

Inside a library: `library.toml` (name, `[shelves]` labels like `Optics = "光学 Optics"`),
`catalog.csv`, `books/` (never in git), `notes/<slug>/`, `notes/topics/<topic>.md`,
`glossaries/<name>.csv` + `glossaries.toml`, `examples/<slug>/chNN_*.py`, `code/` (reusable code
by subject, e.g. `code/optics/paraxial.py`, with `code/tests/`; on pytest's path),
`library.html`, `archive/` and `.cache/` (local only).

**Chinese always comes with English (always apply).** Wherever Chinese appears in the UI, docs,
messages, file headers or config (buttons, labels, tooltips, README examples, glossary and shelf
labels), put its English translation next to it: in the popup use `bi(zh, en)` / `biEl(...)` in
`lookup.js` (Chinese, then the English smaller and grey); in text write e.g.
"**加入生词本** (Save word)" or "光阑 (aperture stop)". The glossary's `zh` column is the Chinese
term itself (its English is the `term` column); its `note` and `definition` texts are still
Chinese only.

## New books: naming convention (always apply)

When a new book file appears in the library's `books/` (or the user mentions adding one), run:

```
uv run scripts/add_book.py --dry-run   # check the proposed slug first
uv run scripts/add_book.py
```

Each book gets one slug, `<first-author-surname>-<year>-<short-title>`, lowercase ASCII,
hyphen-separated, stop words (a, the, of, and, ...) dropped, subtitle dropped, at most 5 title words.
Example: `shannon-1997-art-science-optical-design`. The slug is the document's name, never its
identity (that's its `id`, see above). Inside the library it's the base of:

- `books/<slug>.pdf` (the book itself; never commit or push a book: `.gitignore` excludes every
  PDF, don't undo that; its one narrow exception is the public, synthetic `test_library/`,
  see docs/LIBRARIES.md and test_library/README.md)
- `notes/<slug>/README.md` (metadata + reading progress, incl. the "Last read" line) and
  `notes/<slug>/chNN-<chapter>.md`
- `examples/<slug>/` (plain Python scripts `chNN_<topic>.py`, created only when the user clicks
  "Script" on a chapter; the template puts the library's `code/` on the import path)

- `catalog.csv` (one row per book: title, authors, year, publisher, ISBN, pages, chapters,
  subjects, shelves, where each field came from; the original download file name is
  deliberately not recorded). After adding a book, suggest shelves for it (the user's are in
  `library/library.toml`). The user browses it with `uv run scripts/library_server.py` (local
  server: shelf bar; Read/Continue opens the PDF at the chapter page with the chapter's notes in
  the reader's 📝 panel, plus its script in the editor if one exists (the notes open in the
  editor too only without the reading view: task 4 M4 decision D5); "Script" creates/opens the chapter script; "Shelves"
  edits a book's shelves; ticking chapters edits notes READMEs).
  The server opens PDFs in PDF.js with a word lookup for the user (a Chinese reader):
  `scripts/reader.py` + `scripts/reader_static/`. Glossaries rank first when they match the book's shelves, subject or field by word (`reader.book_subject_words`: "Advanced optical system
  design" matches the `optics` glossary; the user's is `optics.csv`, label "光学 Optics": extend
  it with real optics terms). Full-text search of all books per page: `scripts/book_search.py` (index in the
  library's `.cache/books.db`). Marks made with PDF.js's
  editor tools are saved into the library's PDF (`lookup.js` `keepMarks`: `saveDocument()` a
  few seconds after the annotation hash stops changing → `/api/save-marks` →
  `reader.save_marks`: whole PDF, same page count, original kept once in
  `archive/before-marks/`). 📈 Reading log: `lookup.js`
  `trackReading` (active time: visible + activity within 2 min; pages seen) → `/api/reading` →
  `scripts/reading_log.py` → the library's `notes/reading-log.json`; the stats line links to
  the log (`/api/reading-log`). Saved words: `notes/<slug>/vocabulary.md`;
  📇 Review words (library page, `scripts/vocab_review.py`, `/api/review`) turns them into
  spaced-repetition cards (one per word across books; Leitner boxes `BOX_DAYS`; progress in
  the library's `notes/vocabulary-review.json`; never edits the vocabulary files). Topic notes
  (📝 主题笔记 / Topic note in the popup): `notes/topics/<term>.md`, created with book + page
  references only (never book text). These are the user's own work: never delete them.
  📝 Notes panel (task 4 M3, M4: editing as Markdown source): `reader_static/notes.js` +
  `notes.css`, beside PDF.js (`--ml-notes-space` narrows `#outerContainer`; PDF.js gets an
  explicit `resize` event; container queries mirror PDF.js's toolbar breakpoints). The text
  and its saving are `note_session.js`'s `NoteSession` (one per note: revisions, one save in
  flight, base versions and 409 conflicts, retries, offline, a restarted server (403: reload
  needed), recovery drafts in `localStorage`, version checks). Future preview and visual modes
  are views of the same session, never a second save path, and never lossy. The formatting
  toolbar (M5c) is `format.js` (text in, one replacement out; no page access), applied by
  `notes.js` through one `insertText` per action, so Undo and the session see it as typing;
  display preferences live in `localStorage` only. It uses
  lookup.js's `window.myLibraryReader` and only `/api/notes/list|get|version|save|keep-copy|open`,
  by document id and note key, never a path. Opening or viewing writes nothing; never position
  or reading time; lookup.js leaves the panel alone (`inNotes`). Browser tests:
  `test_notes_panel.py`, `test_notes_content.py`, `test_notes_editing.py`,
  `test_notes_failures.py`, `test_notes_conflicts.py`; `--notes-closed` runs any of them with
  the panel closed. A browser test is stopped after 180 s (pyproject `faulthandler_timeout`);
  test servers start through `tests/browser/owned_processes.py` (a job object: never orphaned).
  ↩ Back to the passage (task 4 M7): `reader_static/navigate.js` follows a reference link
  (`anchors.parseReference`) in place for this document (never touching notes.js or the
  session), else in a new preview tab; finding is read-only (`/api/references/get`,
  `/api/document/ids`, `references.peek`, `safe_io.peek_json`). "Last read" is decided only by
  a verified reading move of your own or Continue/Start reading (`lookup.js` `tracking`),
  ordered by the server (`library_server.ordered_position`); browser tests:
  `test_reference_nav.py`. Rules: DEVELOPMENT_SPEC 9.2.
  `library.html` is the static read-only copy (built by `scripts/library_page.py`, rebuilt by
  add_book.py). Chapter start pages are cached in the library's `.cache/chapter_pages.json`
  (`--refresh-chapters` clears a book's entry automatically).
- To take a book out, use `uv run scripts/add_book.py --remove <name or id>`: it moves the PDF, notes
  and scripts to the library's `archive/` and drops the catalog row. Never delete notes or
  scripts outright; they hold the user's own work. Rebuild the page after changing catalog or
  notes. If the user corrects a book's details, update its catalog row and notes README too.

**Papers** live in the library's `papers/` folder (catalog `type` = paper, `file` =
`papers/<slug>.pdf`, plus journal / volume / issue / page_range / doi). `book_meta.identify`
tries, in order: a DOI in the PDF metadata and first two pages only (never the references) →
Crossref (`crossref()`; types in `PAPER_TYPES` are papers, others books); an arXiv number →
`arxiv()` (journal version if published); for files in `papers/` or that look like papers, the
top of page 1 → `crossref_search()` (accepted only if the whole title is on the page). A PDF in
`papers/` is always a paper (`identify(..., paper=True)`); recognised papers move to `papers/`.
PDFs are served from `/books/` and `/papers/`; links use the catalog's `file`. A paper's notes: README with one checklist item
`library_page.PAPER_ITEM` ("Read the paper", counts as chapter 1) + `notes.md`. Citations
(Cite button): `scripts/citation.py` (BibTeX).

**Theses** live in the library's `theses/` folder (catalog `type` = thesis, plus `degree`
PhD/Master/Bachelor/Diploma, `institution`, `supervisors`; `publisher` stays empty).
`scripts/thesis_meta.py` recognises one by its title page (`find_title_page`: formulas such as
"thesis submitted", "Dissertation zur Erlangung", "Proefschrift", "博士学位论文" (doctoral
dissertation), on a sparse page or as a line of its own) and fills details from: a DOI →
Crossref (`dissertation` type) or DataCite (`doi_csl`); arXiv (its comment); OpenAlex
`type:dissertation`; the title page (title = largest font, author after "by"/"von"/"door",
degree, university, supervisors). The page's printed year and spelling win when they agree.
A thesis has chapters like a book. A PDF in `theses/` is always a thesis.

**Subjects**: `scripts/subjects.py`: OpenAlex topics (DOI, else title search filtered by
title and author, all matching records' topic scores added up) -> catalog `field`, `topic`,
`topic_score`; `SURE` = 0.5 makes the topic a shelf (`shelves.add_topic_shelf`, and first in
`auto_shelve`, where other subjects' shelves are then left out). Looked up when adding (online)
and by Refresh for items without one (`.cache/subjects_tried.json` avoids asking again).
No record: `similar_works` (main topics of the works found for title + keywords, share >=
`VOTE` 0.3). In `auto_shelve`, after the sure topic and the user's own shelves: a less sure topic
(>= `LESS_SURE` 0.3), then `closest_shelf` (similarity >= `CLOSEST`, 2+ shared words, twice the
runner-up). The user's old hand-made shelves (Optics, Lens design, ...) were removed on
2026-11-06 at their request: shelves are now the subjects. `FIELDS_ZH`: the 26 fields in
Chinese. tests/conftest.py stubs `subjects.lookup`.

**Shelves for new items**: `scripts/shelves.py` (`auto_shelve`, called from
`add_book.setup_book` for items on no shelf; never overrides the user's shelves, never invents
one): shelf name in title/keywords/subjects/journal (stemmed), similarity to the shelf's items
(words typical of the shelf vs the rest, shelves with 2+ items, 2+ shared words), glossary
specialist terms (multi-word or 8+ letters, 2+ needed) for the glossary's shelf, and shelves
always used together (3+ items, 90%). Pass the library/catalog paths in (tests).

**🔎 Find online** (library page; `scripts/find_online.py`, `/api/find-online`): a DOI →
Crossref/DataCite + OpenAlex (free copy); arXiv number → arXiv; ISBN → Open Library; other text →
OpenAlex works search, the matching author's works (only if every typed word is in the name),
and Open Library books. Results are marked "in your library" (DOI, ISBN, or title + year).
"＋ Add to library" (`/api/download`, `library_jobs.start_download`) only for legal open-access
PDFs; a link that returns a web page is refused with a message, never scraped. Never add
shadow-library sources (Sci-Hub, LibGen, Anna's Archive).

Books are always PDFs (the user's choice; don't add DjVu/EPUB tooling). The script reads the
PDF's table of contents (bookmarks, else the printed Contents pages; for image-only scans the
Contents pages are read with OCR by `scripts/book_ocr.py`, cached in the library's `.cache/ocr/`;
better: `scripts/ocr_pdf.py` gives a scan a real invisible text layer, which add_book.py offers
for new scans, original kept in `archive/books/`; every add_book.py run ends by asking about each
scan still in `books/`, as the user asked) and writes one empty notes
template per chapter with the section headings. Templates hold headings only: never paste book
text into notes; the user writes the notes in their own words. If the chapter list looks wrong
(missing or placeholder "Chapter N" titles), fix the templates by checking the book's contents.

Filenames vary wildly, so `scripts/book_meta.py` identifies the book from, in order: an ISBN in
the filename or on the first pages (looked up on Open Library), the PDF metadata, the cleaned
filename, the copyright line, and finally an Open Library title search. The dry run prints where
each field came from; double-check anything marked "filename" or "check the edition".

If the script can't identify the book, or the slug looks bad (wrong author, edition year instead
of first publication, awkward title), check the real title/author/year and rerun with
`uv run scripts/add_book.py "<library>/books/<file>" --author .. --year .. --title ..`.
Prefer the year of the edition actually on disk; different editions get different slugs.

Files open in VS Code can be stale: if the user has a note open while you change it, their next
save can overwrite your change. After editing notes, check the file on disk again later.
