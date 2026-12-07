"""catalog.csv: one row per document, and the only place a document's identity lives.

Every document has an `id`: a random UUID4, given once when it's added, never changed and never
reused. It is the document's identity everywhere (the reading log, the search index, the page,
the reading view, every API); nothing else identifies a document. The `slug`
(shannon-1997-art-science-optical-design) is only its human-readable name: the base of its file
and folder names. `file` and `notes` are where its PDF and notes are. Renaming a document
changes those three and nothing else.

A document taken out of the library (merged into another, or removed) leaves a tombstone in
retired-documents.json next to the catalog, so a reference to its id still says what became of
it (resolve). An id is either in the catalog or retired, never both.

Plain CSV so it opens in Excel, greps easily and diffs cleanly in git. Loading checks the ids
(each one valid and unique) and refuses a catalog that breaks them, rather than guessing: an
edit in Excel that copies a row or clears an id is reported, never "fixed".
"""

import csv
import io
import re
import uuid
from datetime import date
from pathlib import Path

import safe_io

COLUMNS = [
    "id",  # the document's identity: a UUID4, never changed (see above)
    "slug",  # its name: the base of its file and folder names, nothing more
    "type",  # "book" (or empty: a book), "paper" or "thesis"
    "title",
    "authors",
    "year",
    "publisher",
    "isbn",
    "journal",  # papers: journal, volume, issue, pages, DOI
    "volume",
    "issue",
    "page_range",
    "doi",
    "degree",  # theses: PhD / Master / Bachelor / Diploma, university, supervisors
    "institution",
    "supervisors",
    "pages",
    "chapters",
    "subjects",
    "keywords",  # papers and theses: their own keywords, "laser; weed control"
    "field",  # subject (OpenAlex): field, "Engineering"; topic; how sure OpenAlex is (0-1)
    "topic",
    "topic_score",
    "shelves",  # your own grouping, e.g. "Optics; Lasers"
    "file",
    "notes",
    "added",
    "openlibrary",
    "metadata_sources",
]

ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


class CatalogError(ValueError):
    """catalog.csv breaks a rule (a missing, malformed or repeated id, a repeated name)."""


class NotMigrated(CatalogError):
    """catalog.csv is in the old format (documents known by their name, without ids)."""


def new_id() -> str:
    return str(uuid.uuid4())


def is_id(value: str) -> bool:
    return bool(ID_RE.match(value or ""))


# --- reading and writing ---------------------------------------------------------------------


def read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """(header, rows) exactly as in the file, whatever its format (also the old one: the
    migration reads it with this)."""
    text = safe_io.read_bytes(path).decode("utf-8-sig")  # waits out a write in progress
    reader = csv.DictReader(io.StringIO(text, newline=""))
    rows = list(reader)
    return list(reader.fieldnames or []), rows


# --- strict reading, for transaction evidence (B46 T3) -------------------------------------------
#
# Ordinary reading (read_rows, load) stays as lenient as Python's csv module: a hand-edited
# catalog keeps opening. A transaction decides from evidence instead (a row verified absent
# settles a removal), so it reads only a file that parses exactly as written: RFC 4180 with
# the catalog's own dialect (comma, double quote, CRLF or LF records), nothing repaired, nothing
# skipped.

# The columns T3 compares and records (dumps always writes them)
REQUIRED_COLUMNS = ("id", "slug", "file", "notes")


class CatalogUnverified(CatalogError):
    """catalog.csv can't serve as evidence: not exactly parseable, or structurally invalid."""


def _strict_records(text: str) -> list[list[str]]:
    """RFC 4180 records, refusing everything a lenient reader would repair or drop: a quote
    inside an unquoted field, anything but a comma or line end after a closing quote, an
    unterminated quote, a bare CR outside quotes, a NUL, and an empty line (an empty record)."""
    if "\x00" in text:
        raise CatalogUnverified("a NUL character")
    records, record, field, i, n = [], [], [], 0, len(text)
    while i < n:
        if text[i] == '"':  # a quoted field: up to its closing quote ("" is one quote)
            i += 1
            while True:
                j = text.find('"', i)
                if j < 0:
                    raise CatalogUnverified("an unterminated quote")
                field.append(text[i:j])
                if text.startswith('""', j):
                    field.append('"')
                    i = j + 2
                    continue
                i = j + 1
                break
            if i < n and text[i] not in ",\r\n":
                raise CatalogUnverified(f"{text[i]!r} after a closing quote")
        else:  # an unquoted field: up to a comma or a line end, never a quote or bare CR
            j = i
            while j < n and text[j] not in ',\r\n"':
                j += 1
            if j < n and text[j] == '"':
                raise CatalogUnverified("a quote inside an unquoted field")
            field.append(text[i:j])
            i = j
        record.append("".join(field))
        field = []
        if i < n and text[i] == ",":
            i += 1
            if i < n:
                continue
            record.append("")  # (a last empty field, without a line end: the record ends)
        elif text.startswith("\r\n", i):
            i += 2
        elif i < n and text[i] == "\n":
            i += 1
        elif i < n:
            raise CatalogUnverified("a bare CR outside quotes")
        if record == [""]:
            raise CatalogUnverified("an empty line")
        records.append(record)
        record = []
    return records


def verified_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """(header, rows) of an active catalog that is exactly parseable and structurally valid:
    UTF-8 (one optional BOM); RFC 4180 (_strict_records), agreeing with Python's own strict
    reader; a header naming each column once, REQUIRED_COLUMNS among them; every row with
    exactly the header's cells; valid, unique ids and names (problems). Raises
    CatalogUnverified (FileNotFoundError and other OSErrors pass through: the caller tells
    missing and unreadable apart). Never a backup, never a side effect."""
    raw = safe_io.read_bytes(path)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise CatalogUnverified(f"not UTF-8 ({e.reason})") from None
    records = _strict_records(text)
    try:  # (two independent readers must agree on every cell)
        agreed = list(csv.reader(io.StringIO(text, newline=""), strict=True)) == records
    except csv.Error:
        agreed = False
    if not agreed:
        raise CatalogUnverified("the CSV readers disagree")
    if not records:
        raise CatalogUnverified("no header")
    header, body = records[0], records[1:]
    if len(set(header)) != len(header):
        raise CatalogUnverified("a column named twice")
    if missing := [c for c in REQUIRED_COLUMNS if c not in header]:
        raise CatalogUnverified(f"no {', '.join(missing)} column")
    for n, record in enumerate(body, 2):
        if len(record) != len(header):
            raise CatalogUnverified(f"record {n} has {len(record)} cells, not {len(header)}")
    rows = [dict(zip(header, record, strict=True)) for record in body]
    if found := problems(rows):
        raise CatalogUnverified("; ".join(found[:3]))
    return header, rows


def remove_verified(path: Path, doc_id: str, matches) -> str:
    """B46 T3's row removal: read, validate, compare and write as one step under the catalog's
    lock, from the active file only. "removed" when the row was there and `matches(row)`;
    "absent" (verified, nothing written) or "changed" (nothing written) otherwise. Raises
    CatalogUnverified or OSError (a missing file: FileNotFoundError) with nothing written.
    The remaining rows are written as remove() writes them."""
    with safe_io.lock_for(path), safe_io.critical():
        _header, rows = verified_rows(path)
        found = [r for r in rows if r["id"] == doc_id]
        if not found:
            return "absent"
        if not matches(found[0]):
            return "changed"
        _write(path, {r["id"]: r for r in rows if r["id"] != doc_id})
        return "removed"


def patch_verified(path: Path, doc_id: str, file: str, before: dict, after: dict) -> str:
    """B46 Batch 2 (dormant: the T1 replacement's catalog reconciliation; no production
    caller): read, validate, compare and write as one step under the catalog's lock, from the
    active file only, as remove_verified. The row must exist with this id and `file`.
    "applied" (it held exactly `before`, now `after`), "already" (it already holds `after`:
    nothing written), "changed" (neither, or the row or its file differ: nothing written).
    Raises CatalogUnverified or OSError with nothing written. The caller holds the
    catalog-binding lock, so no cooperating writer interleaves; the result is re-read by
    the caller."""
    with safe_io.lock_for(path), safe_io.critical():
        _header, rows = verified_rows(path)
        found = [r for r in rows if r["id"] == doc_id]
        if not found or found[0].get("file") != file:
            return "changed"
        row = found[0]
        if any(field not in row for field in after):
            return "changed"
        if all(row[k] == v for k, v in after.items()):
            return "already"
        if not all(row[k] == v for k, v in before.items()):
            return "changed"
        row.update(after)
        _write(path, {r["id"]: r for r in rows})
        return "applied"


def problems(rows: list[dict[str, str]]) -> list[str]:
    """What's wrong with a catalog's ids and names (empty if nothing)."""
    found, ids, names = [], {}, {}
    for n, row in enumerate(rows, 2):  # line 1 is the header
        doc_id, slug = row.get("id") or "", row.get("slug") or ""
        where = f"line {n} ({slug or 'no name'})"
        if not is_id(doc_id):
            found.append(f"{where}: {'no id' if not doc_id else f'not a valid id: {doc_id!r}'}")
        elif doc_id in ids:
            found.append(f"{where}: the same id as line {ids[doc_id]}")
        else:
            ids[doc_id] = n
        if not slug:
            found.append(f"{where}: no name (slug)")
        elif slug in names:
            found.append(f"{where}: the same name as line {names[slug]}")
        else:
            names[slug] = n
    return found


def load(path: Path) -> dict[str, dict[str, str]]:
    """{id: row}. Raises NotMigrated for an old-format catalog, CatalogError for broken ids."""
    # Always a whole file: it's only ever replaced in one go (safe_io), never rewritten in place
    if not path.exists():
        return {}
    header, rows = read_rows(path)
    if header and "id" not in header:
        raise NotMigrated(
            f"{path.name} is in the old format (documents without permanent ids). Run the "
            "one-time migration first: uv run scripts/migrate_ids.py --library <folder>"
        )
    if found := problems(rows):
        raise CatalogError(
            f"{path.name} can't be used: " + "; ".join(found[:5])
            + (f"; and {len(found) - 5} more" if len(found) > 5 else "")
            + ". Fix it in a text editor or Excel (each document needs its own id), or restore "
            "it from a backup."
        )  # fmt: skip
    return {row["id"]: row for row in rows}


def dumps(rows) -> str:
    """The catalog as CSV text (rows sorted by name, so diffs stay small)."""
    rows = list(rows.values()) if isinstance(rows, dict) else list(rows)
    # Columns you added yourself (e.g. in Excel) are kept, after the tool's own
    extra = list(dict.fromkeys(k for r in rows for k in r if k and k not in COLUMNS))
    out = io.StringIO(newline="")
    # extrasaction: a row with more cells than the header has them under None; dropped as before
    writer = csv.DictWriter(out, fieldnames=COLUMNS + extra, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(sorted(rows, key=lambda r: r["slug"]))
    return out.getvalue()


def _write(path: Path, rows: dict[str, dict[str, str]]) -> None:
    if found := problems(list(rows.values())):  # a bug must never write a broken catalog
        raise CatalogError("not written: " + "; ".join(found[:5]))
    # utf-8-sig so Excel shows accents (e.g. Sasián) correctly
    safe_io.write_text(path, dumps(rows), encoding="utf-8-sig", newline="")


def _change(path: Path, change):
    """Load, change, write catalog.csv as one step: one writer at a time, so concurrent jobs
    (several uploads, Refresh, Shelves) never lose each other's rows."""
    with safe_io.lock_for(path), safe_io.critical():
        rows = load(path)
        result = change(rows)
        if result is not False:
            _write(path, rows)
        return result


# --- changing entries ------------------------------------------------------------------------


def add(path: Path, row: dict[str, str]) -> str:
    """Add a new document; it gets its permanent id here. Returns the id."""
    if not row.get("slug"):
        raise ValueError("a document needs a name (slug)")
    doc_id = new_id()

    def change(rows):
        if by_slug(rows, row["slug"]):
            raise ValueError(f"the name {row['slug']} is already another document's")
        rows[doc_id] = {c: row.get(c) or "" for c in COLUMNS} | {"id": doc_id}
        rows[doc_id]["notes"] = rows[doc_id]["notes"] or f"notes/{row['slug']}/"  # the usual

    _change(path, change)
    return doc_id


def update(path: Path, doc_id: str, fields: dict[str, str]) -> None:
    """Fill in or change some columns of one document; empty values leave a column as it is
    (set_field can empty one), the original 'added' date stays, and the id never changes."""
    if fields.get("id", doc_id) != doc_id:
        raise ValueError("a document's id never changes")

    def change(rows):
        old = rows.get(doc_id)
        if old is None:
            raise KeyError(doc_id)
        rows[doc_id] = (
            old  # your own columns stay
            | {c: fields.get(c) or old.get(c, "") for c in COLUMNS}
            | {"id": doc_id, "added": old.get("added") or fields.get("added", "")}
        )

    _change(path, change)


def set_field(path: Path, doc_id: str, field: str, value: str) -> None:
    """Set one column of one document, even to an empty value (update keeps old values)."""
    if field not in COLUMNS or field == "id":
        raise ValueError(f"can't set column {field}")

    def change(rows):
        if doc_id not in rows:
            raise KeyError(doc_id)
        rows[doc_id][field] = value

    _change(path, change)


def set_fields(path: Path, doc_id: str, fields: dict[str, str]) -> None:
    """Set several columns of one document in one write, even to empty values."""
    if "id" in fields or any(f not in COLUMNS for f in fields):
        raise ValueError(f"can't set columns {', '.join(fields)}")

    def change(rows):
        if doc_id not in rows:
            raise KeyError(doc_id)
        rows[doc_id].update(fields)

    _change(path, change)


def remove(path: Path, doc_id: str) -> dict[str, str] | None:
    """Take a document's row out (see retire for what's kept of it); returns the row."""
    removed = {}

    def change(rows):
        if doc_id not in rows:
            return False
        removed.update(rows.pop(doc_id))

    _change(path, change)
    return removed or None


def by_slug(rows: dict, slug: str) -> dict | None:
    """The document named `slug` (names are unique), e.g. for a file named after it."""
    return next((r for r in rows.values() if r.get("slug") == slug), None)


def by_file(rows: dict, file: str) -> dict | None:
    """The document whose PDF is `file` (books/<name>.pdf, ...)."""
    return next((r for r in rows.values() if r.get("file") == file), None)


def split_list(value: str) -> list[str]:
    """'Optics; Lasers' -> ['Optics', 'Lasers'] (also accepts commas)."""
    seen: list[str] = []
    for part in value.replace(",", ";").split(";"):
        part = " ".join(part.split())
        if part and part.lower() not in (s.lower() for s in seen):
            seen.append(part)
    return seen


# --- retired ids (tombstones) ----------------------------------------------------------------


def retired_path(path: Path) -> Path:
    """retired-documents.json next to catalog.csv."""
    return path.with_name("retired-documents.json")


def retired(path: Path) -> dict[str, dict]:
    """{id: tombstone} of documents no longer in the library."""
    return safe_io.load_json(retired_path(path), {})


def tombstone_entry(event: str, row: dict, into: str = "", day: str | None = None) -> dict:
    """The tombstone retire() writes for this document (B46 T3 records it before writing)."""
    if event not in ("merged", "removed") or (event == "merged") != bool(into):
        raise ValueError(f"bad tombstone: {event} {into}")
    return {
        "event": event,
        "into": into,
        "date": day or date.today().isoformat(),
        "title": row.get("title", ""),
        "slug": row.get("slug", ""),
        "file": row.get("file", ""),
    }


def retire(path: Path, doc_id: str, event: str, row: dict, into: str = "",
           day: str | None = None) -> None:  # fmt: skip
    """Leave a tombstone for a document leaving the library: "merged" (into: the id that kept
    its work) or "removed". Written before the row is taken out of the catalog, so a reference
    to it is never left without an answer. Its title and name are kept to show in histories.
    `day` (default today) lets a caller that recorded the entry first write exactly it."""
    entry = tombstone_entry(event, row, into, day)
    safe_io.update_json(retired_path(path), lambda s: s.__setitem__(doc_id, dict(entry)), {},
                        backup=True, ensure_ascii=False, indent=1, sort_keys=True)  # fmt: skip


# B46 T3's tombstone changes: read, validate, compare and write as one step under the file's
# lock (the one update_json takes), from the active file only. Never its .bak (load_json's
# fallback would let a backup stand in for damaged evidence and then replace it), never a side
# copy; a damaged or unreadable file is left exactly as it is.


class TombstoneUnverified(ValueError):
    """retired-documents.json can't serve as evidence (damaged, or not a JSON object)."""


class TombstoneExists(TombstoneUnverified):
    """retire_exact: the id has an entry already (left as it is)."""


class TombstoneChanged(TombstoneUnverified):
    """unretire_exact: the id's entry isn't exactly the one expected (left as it is)."""


def peek_retired_strict(path: Path) -> tuple[dict | None, str]:
    """({id: entry}, "ok"), (None, "missing") or (None, "damaged"), from the active file only
    (safe_io.peek_json strict: a repeated key or NaN is damage; anything but an object too).
    An OSError (unreadable) is raised."""
    stones, status = safe_io.peek_json(retired_path(path), strict=True)
    if status == "ok" and not isinstance(stones, dict):
        return None, "damaged"
    return stones, status


def _write_retired(path: Path, stones: dict, had_file: bool) -> None:
    # (.bak keeps the version just verified, as retire's update_json would)
    safe_io.write_json(retired_path(path), stones, backup=had_file, ensure_ascii=False,
                       indent=1, sort_keys=True)  # fmt: skip


def retire_exact(path: Path, doc_id: str, entry: dict) -> None:
    """Add exactly `entry` for `doc_id`, only while the active file verifiably has no entry for
    it (a missing file counts as none). Raises TombstoneExists or TombstoneUnverified (or
    OSError) with nothing written."""
    with safe_io.lock_for(retired_path(path)), safe_io.critical():
        stones, status = peek_retired_strict(path)
        if status == "missing":
            stones = {}
        elif status != "ok":
            raise TombstoneUnverified(f"{retired_path(path).name} is {status}")
        if doc_id in stones:
            raise TombstoneExists(f"{doc_id} already has a tombstone entry")
        stones[doc_id] = dict(entry)
        _write_retired(path, stones, status == "ok")


def unretire_exact(path: Path, doc_id: str, entry: dict) -> str:
    """Take back `doc_id`'s entry only if the active file holds exactly `entry` for it:
    "removed", or "absent" (verified: there is no entry, nothing written). Raises
    TombstoneChanged (another entry) or TombstoneUnverified (missing counts as absent;
    damaged; or OSError) with nothing written."""
    with safe_io.lock_for(retired_path(path)), safe_io.critical():
        stones, status = peek_retired_strict(path)
        if status == "missing":
            return "absent"
        if status != "ok":
            raise TombstoneUnverified(f"{retired_path(path).name} is {status}")
        if doc_id not in stones:
            return "absent"
        if stones[doc_id] != entry:
            raise TombstoneChanged(f"{doc_id}'s tombstone entry isn't the one recorded")
        del stones[doc_id]
        _write_retired(path, stones, True)
        return "removed"


def unretire(path: Path, doc_id: str) -> None:
    """Take a tombstone back (an operation that was rolled back)."""
    if retired_path(path).exists():
        safe_io.update_json(retired_path(path), lambda s: s.pop(doc_id, None), {}, backup=True,
                            ensure_ascii=False, indent=1, sort_keys=True)  # fmt: skip


def resolve(path: Path, doc_id: str) -> dict:
    """What a document id refers to now: {"status": "live", "row"} for a document in the
    library; a merged one is followed to the document that kept its work ({"status": "live",
    "row", "via": [the retired ids]}); {"status": "removed", "tombstone"}; {"status":
    "unknown"}."""
    rows = load(path)
    stones = retired(path) if retired_path(path).exists() else {}
    return _resolve(rows, stones, doc_id)


def peek_retired(path: Path) -> tuple[dict, str]:
    """({id: tombstone}, status) read without changing anything (M7: following a reference
    link writes nothing): a damaged file is neither copied nor replaced; its previous version
    (.bak) is read instead if it reads ("previous-version"), else ({}, "damaged"). status is
    "ok", "missing", "previous-version" or "damaged"."""

    def peek(file: Path) -> tuple[dict, str]:
        stones, status = safe_io.peek_json(file)
        if status == "ok" and not isinstance(stones, dict):
            return {}, "damaged"
        return (stones if status == "ok" else {}), status

    stones, status = peek(retired_path(path))
    if status == "damaged":
        stones, previous = peek(retired_path(path).with_name("retired-documents.json.bak"))
        status = "previous-version" if previous == "ok" else "damaged"
    return stones, status


def peek_resolve(path: Path, doc_id: str) -> dict:
    """resolve() through peek_retired: the same answer, nothing written."""
    return _resolve(load(path), peek_retired(path)[0], doc_id)


def merged_into(path: Path, doc_id: str) -> list[str]:
    """The retired ids whose merges lead to `doc_id` (read-only, as peek_resolve)."""
    rows, stones = load(path), peek_retired(path)[0]
    return sorted(
        old for old in stones
        if old not in rows and (found := _resolve(rows, stones, old))["status"] == "live"
        and found["row"].get("id") == doc_id
    )  # fmt: skip


def _resolve(rows: dict, stones: dict, doc_id: str) -> dict:
    via, current = [], doc_id
    while current not in rows:
        stone = stones.get(current)
        if not stone or not isinstance(stone, dict):  # (a hand-edited file: nothing to follow)
            return {"status": "unknown", "via": via}
        if stone["event"] == "removed":
            return {"status": "removed", "tombstone": stone, "via": via}
        via.append(current)
        current = stone["into"]
        if current in via or len(via) > 50:  # a loop can only come from a hand edit
            return {"status": "unknown", "via": via}
    return {"status": "live", "row": rows[current], "via": via}


def check(path: Path) -> list[str]:
    """Everything wrong with the identities in this library (empty if nothing): the catalog's
    ids and names, and the tombstones (an id both live and retired, a merge into nothing)."""
    if not path.exists():
        return []
    header, rows = read_rows(path)
    if header and "id" not in header:
        return ["catalog.csv is in the old format: run the one-time migration"]
    found = problems(rows)
    live = {r.get("id") for r in rows}
    if retired_path(path).exists():
        for doc_id, stone in retired(path).items():
            if doc_id in live:
                found.append(f"{doc_id} is both in the catalog and retired")
            if stone.get("event") == "merged" and resolve(path, doc_id)["status"] != "live":
                found.append(f"{doc_id} was merged into {stone.get('into')}, which isn't found")
    return found
