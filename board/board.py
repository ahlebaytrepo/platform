"""The board's rules and its store. The first pieces come from roadmap.json, which is only read. What people add, change and do is kept in SQLite tables that are only added to, so every version can be brought back."""
import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

NOTE_LIMIT = 2000
HISTORY_LIMIT = 200
ITEMS_LIMIT = 5000
GROUPS_LIMIT = 200  # that people add
PARTS_AT_ONCE = 120
TYPES = ("Book", "Channel", "Blog", "Site", "Videos", "Paper", "Writer")  # of a source; a group without a type is no source
STANCES = ("", "Attacks Shia beliefs", "Attacks the Holy Quran")
SOURCE_FIELDS = ("type", "author", "about", "link", "book_link", "stance")
INDEXED = ("Needs checking", "Done")
WHOLE = "compile the whole book"
WHOLE_WHERE = "Read the files of all the parts. Finish About the source and Style of argumentation from the style notes of each part."
FILE_LIMIT = 1_000_000  # bytes
FILES_LIMIT = 100  # versions kept with one piece
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()-]{0,80}\.(md|csv|txt)")  # what the skill makes; safe in an address, a command and a download
WAIT_SECONDS = 5
KINDS = {"Verse": "Verse or narration", "Argument": "Argument", "Topic": "Question", "Book": "Book"}  # of the finds in roadmap.json
SECTIONS = {
    "Q": "The arguments of Allah in the Holy Quran",
    "M": "The arguments of the Prophet (s.a.w.a.) and the Ahlul Bait (a.s.) in the Noble Sunnah",
    "S": "The arguments of Shia scholars in books",
    "A": "Attacks on Shia beliefs",
    "P": "The arguments of Shia scholars on other platforms",
    "O": "Other questions and finds",
}  # the groups the board starts with; people can rename and remove them, and add others, G1, G2
ONLY_PEOPLE = ("checked", "reopen", "remove", "bring_back")
START = 0  # the version number of a piece as roadmap.json has it

TABLES = (
    """create table if not exists steps (
    id integer primary key, piece text not null, action text not null, status text not null,
    holder text, email text not null, name text not null, note text not null, at text not null)""",
    """create table if not exists versions (
    id integer primary key, piece text not null, action text not null, kind text not null, section text not null,
    what text not null, place text not null, link text not null, removed integer not null,
    email text not null, name text not null, at text not null)""",
    # the same name again is a new version of that file; a row without text takes the file away
    """create table if not exists files (
    id integer primary key, piece text not null, file text not null, text text,
    email text not null, name text not null, agent integer not null, at text not null)""",
    # a later row with the same key is a new name for that group, or takes it away
    """create table if not exists groups (
    id integer primary key, key text not null, title text not null, removed integer not null,
    email text not null, name text not null, agent integer not null, at text not null)""",
    # comments that their writer took back; the text stays in steps, and no page or agent gets it
    """create table if not exists taken_back (
    step integer primary key, agent integer not null, at text not null)""",
)


class Refused(Exception):
    """The rules do not allow this step. The message is shown to the person."""


@dataclass(frozen=True)
class Person:
    email: str
    name: str
    agent: bool = False  # their AI agent is doing it for them
    lead: bool = False  # may write down who submitted a piece


@dataclass(frozen=True)
class Item:
    """What people can change."""

    kind: str
    section: str  # the key of a group: Q, M, S, A, O, or one that people added
    what: str
    where: str
    link: str
    attack: str = ""  # the attack or claim that is being responded to; empty when it is not written down


@dataclass(frozen=True)
class Source:
    """What people can say about a source, which is a group with a type."""

    title: str
    type: str
    author: str = ""
    about: str = ""
    link: str = ""  # its research page
    book_link: str = ""  # its entry in Key Books
    stance: str = ""


@dataclass(frozen=True)
class State:
    status: str
    holder: str | None = None  # email
    worker: str | None = None  # email of whoever sent it for checking


@dataclass
class Piece:
    """One piece as it is now, put together from the file and the tables."""

    no: str
    item: Item
    state: State
    removed: bool = False
    found: bool = False  # along the way, in roadmap.json
    version: int = START
    by: str | None = None  # who submitted it; nobody named means the lead, who wrote the first pieces
    added: bool = False  # on the board, so it is not in roadmap.json
    whole: bool = False  # compiles its source from all the other parts
    changed_by: str | None = None
    at: str | None = None  # of the last thing that happened
    comments: int = 0
    checked: Item | None = None  # the text as it was when it was checked
    files: int = 0  # how many it has now
    last_file: int = 0  # the id of the last thing done with its files
    checked_file: int = 0  # the same, when it was checked
    changers: set[str] = field(default_factory=set)  # emails of those who changed the text or a file since it was last sent for checking


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def other_checker(piece: Piece, person: Person) -> None:
    """Nobody checks their own work: neither the piece they did, nor a change they made after it was sent for checking."""
    if piece.state.worker == person.email:
        raise Refused("You did this piece, so another person has to check it.")
    if person.email in piece.changers:
        raise Refused("You changed this after it was sent for checking, so another person has to check it. If you have it now, give it back.")


def check_take(state: State, person: Person, names: dict[str, str]) -> State:
    if state.holder:
        raise Refused(f"{names[state.holder]} already has this piece.")
    if state.status not in ("Open", "Needs checking"):
        raise Refused(f"This piece cannot be taken now. Its status is: {state.status}.")
    return State("In progress" if state.status == "Open" else state.status, person.email, state.worker)


def holder_step(action: str, state: State, person: Person) -> State:
    if state.holder != person.email:
        raise Refused("Only the person who has this piece can do that.")
    checking = state.status == "Needs checking"
    if action == "give_back":
        return State(state.status if checking else "Open", None, state.worker)
    if action == "ready" and not checking:
        return State("Needs checking", None, person.email)
    if action == "checked" and checking:
        return State("Done", None, state.worker)
    raise Refused(f"That does not fit a piece whose status is: {state.status}.")


def next_state(action: str, state: State, person: Person, names: dict[str, str]) -> State:
    if action == "comment":
        return state
    if action == "take":
        return check_take(state, person, names)
    if action == "reopen":
        return State("Open")
    if action == "later":
        if state.status != "Open":
            raise Refused(f"Only an open piece can be kept for later. Its status is: {state.status}.")
        return State("Later")
    if action in ("give_back", "ready", "checked"):
        return holder_step(action, state, person)
    raise Refused("Unknown step.")


def replay(state: State, row: sqlite3.Row) -> State:
    worker = {"ready": row["email"], "reopen": None}.get(row["action"], state.worker)
    return State(row["status"], row["holder"], worker)


def from_file(road: dict[str, Any]) -> dict[str, Piece]:
    """What the board starts with: the pieces, then the finds (F1, F2) and the topics (T1, T2). New ones may only be added at the end of their list, since the numbers go by the order."""
    pieces = {}
    for p in road["pieces"]:
        item = Item("Piece of work", p["no"][0], p["what"], p["where"], p.get("link", ""))
        pieces[p["no"]] = Piece(p["no"], item, State(p["status"]), checked=item if p["status"] == "Done" else None)
    for n, find in enumerate(road.get("finds", []), 1):
        belongs = re.match(r"For ([QMSA])\d", find["where"])
        pieces[f"F{n}"] = Piece(f"F{n}", Item(KINDS[find["kind"]], belongs[1] if belongs else "O", find["what"], find["where"], ""), State("Open"), found=True)
    for n, topic in enumerate(road.get("topics", []), 1):
        pieces[f"T{n}"] = Piece(f"T{n}", Item("Question", "O", topic, "", ""), State("Open"))
    return pieces


def changed(piece: Piece) -> bool:
    """Whether the text or the files of a finished piece are others than those that were checked."""
    return piece.state.status == "Done" and piece.checked is not None and (piece.item, piece.last_file) != (piece.checked, piece.checked_file)


def is_new(piece: Piece) -> bool:
    """Added by a person or found along the way, and nobody has checked it yet."""
    return bool(piece.added or piece.found) and piece.state.status != "Done"


def parts_of(key: str, pieces: dict[str, Piece]) -> tuple[list[Piece], Piece | None]:
    """The parts of a group that are not removed, and apart from them the piece that compiles it."""
    inside = [p for p in pieces.values() if p.item.section == key and not p.removed]
    return [p for p in inside if not p.whole], next((p for p in inside if p.whole), None)


def all_indexed(parts: list[Piece]) -> bool:
    return len(parts) > 1 and all(p.state.status in INDEXED for p in parts)


def source_state(parts: list[Piece], whole: Piece | None) -> dict[str, Any]:
    """Where a source stands. The page and the connector both show this, so it is worked out only here."""
    needed = whole if len(parts) > 1 else None  # a source with one part needs no compiling
    every = [*parts, needed] if needed else parts
    indexed = sum(p.state.status in INDEXED for p in parts)
    if every and all(p.state.status in INDEXED for p in every):
        status = "indexed"
    elif indexed or any(p.state.status == "In progress" for p in every):
        status = "progress"
    else:
        status = "pending"
    compiling = ""  # "open" or "taken": all parts are indexed, and the compiling is not
    if needed and all_indexed(parts) and needed.state.status not in INDEXED:
        compiling = "taken" if needed.state.holder else "open"
    return {"status": status, "checked": status == "indexed" and all(p.state.status == "Done" for p in every), "parts": len(parts), "indexed": indexed, "compiling": compiling}


def waits(piece: Piece, pieces: dict[str, Piece]) -> bool:
    """Whether the compiling piece cannot be started yet."""
    return piece.whole and piece.state.status == "Open" and not all_indexed(parts_of(piece.item.section, pieces)[0])


def numbered(word: str, first: int, last: int) -> list[str]:
    """The names of a range of parts, such as Volume 1 to Volume 50."""
    if not word.strip() or first < 0 or last < first:
        raise Refused("Give a word such as Volume, and a first and a last number.")
    if last - first >= PARTS_AT_ONCE:
        raise Refused(f"At most {PARTS_AT_ONCE} parts can be added at once.")
    return [f"{word.strip()} {n}" for n in range(first, last + 1)]


def check_source(source: Source) -> None:
    if source.type not in TYPES:
        raise Refused(f"The type of a source is one of: {', '.join(TYPES)}.")
    if source.stance not in STANCES:
        raise Refused(f"The mark of a source is empty, or one of: {', '.join(STANCES[1:])}.")


def item_of(row: sqlite3.Row) -> Item:
    return Item(row["kind"], row["section"], row["what"], row["place"], row["link"], row["attack"])


def mark_changers(db: sqlite3.Connection, pieces: dict[str, Piece], starts: dict[str, Item]) -> None:
    """Find for each piece who changed its text or its files after it was last sent for checking."""
    sent = {row["piece"]: (row["version"], row["last_file"]) for row in db.execute("select piece, version, last_file from steps where action = 'ready' order by id")}
    texts = dict(starts)
    for row in db.execute("select * from versions order by id"):
        before, texts[row["piece"]] = texts.get(row["piece"]), item_of(row)
        if row["piece"] in pieces and row["id"] > sent.get(row["piece"], (START, 0))[0] and before not in (None, texts[row["piece"]]):
            pieces[row["piece"]].changers.add(row["email"])
    for row in db.execute("select piece, id, email from files"):
        if row["piece"] in pieces and row["id"] > sent.get(row["piece"], (START, 0))[1]:
            pieces[row["piece"]].changers.add(row["email"])


def only_people(action: str, person: Person) -> None:
    if person.agent and action in ONLY_PEOPLE:
        raise Refused("An agent cannot do that. A person has to do it on the board.")


class Board:
    def __init__(self, roadmap: Path, database: Path, members: Callable[[], dict[str, bool]] = dict) -> None:
        """members: the names of the people taking part now, and whether each is a lead."""
        self._roadmap = roadmap
        self._database = database
        self._members = members
        with self._open() as db:
            self._migrate(db)

    @staticmethod
    def _migrate(db: sqlite3.Connection) -> None:
        """Make the tables, and add the columns that a database from an earlier board lacks."""
        def missing(table: str, column: str) -> bool:
            return column not in [c["name"] for c in db.execute(f"pragma table_info({table})")]

        for table in TABLES:
            db.execute(table)
        added = [("steps", "agent", "integer not null default 0"), ("versions", "agent", "integer not null default 0"), ("versions", "submitter", "text"),  # a name; empty when it stays as it was
                 ("versions", "attack", "text not null default ''"), ("steps", "version", "integer not null default 0"), ("steps", "last_file", "integer not null default 0"), ("versions", "whole", "integer not null default 0")]
        for table, column, kind in [*added, *(("groups", name, "text not null default ''") for name in SOURCE_FIELDS)]:
            if missing(table, column):
                db.execute(f"alter table {table} add column {column} {kind}")

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        """One transaction that takes the write lock first, so two people cannot take one piece."""
        db = sqlite3.connect(self._database, timeout=WAIT_SECONDS, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("begin immediate")
            yield db
            db.execute("commit")
        finally:
            db.close()  # a transaction left open is rolled back

    def _road(self) -> dict[str, Any]:
        road: dict[str, Any] = json.loads(self._roadmap.read_text(encoding="utf-8"))
        return road

    def _all(self, db: sqlite3.Connection) -> tuple[dict[str, Piece], dict[str, str]]:
        """Every piece as it is now, and the names behind the emails."""
        pieces = from_file(self._road())
        starts = {no: piece.item for no, piece in pieces.items()}
        texts: dict[int, Item] = {}
        names: dict[str, str] = {}
        for row in db.execute("select * from versions order by id"):
            texts[row["id"]] = item_of(row)
            names[row["email"]] = row["name"]
            piece = pieces.get(row["piece"])
            if piece is None:
                if row["action"] != "add":
                    continue  # its piece has left roadmap.json
                piece = pieces[row["piece"]] = Piece(row["piece"], item_of(row), State("Open"), by=row["name"], added=True, whole=bool(row["whole"]))
            piece.by = row["submitter"] or piece.by
            piece.item, piece.version, piece.changed_by, piece.at = item_of(row), row["id"], row["name"], row["at"]
            piece.removed = bool(row["removed"])
        for row in db.execute("select steps.*, step is not null as taken_back from steps left join taken_back on step = id order by id"):
            names[row["email"]] = row["name"]
            piece = pieces.get(row["piece"])
            if piece is None:
                continue
            piece.state = replay(piece.state, row)
            piece.at = max(piece.at or "", row["at"])
            piece.comments += bool(row["note"]) and not row["taken_back"]
            if row["action"] == "checked":
                piece.checked, piece.checked_file = texts.get(row["version"], starts.get(piece.no)), row["last_file"]
        for row in db.execute("select piece, sum(kept) as kept, max(last) as last, max(at) as at from (select piece, text is not null as kept, max(id) as last, at from files group by piece, file) group by piece"):
            piece = pieces.get(row["piece"])
            if piece:
                piece.files, piece.last_file, piece.at = row["kept"], row["last"], max(piece.at or "", row["at"])
        mark_changers(db, pieces, starts)
        return pieces, names

    def _find(self, db: sqlite3.Connection, no: str) -> tuple[Piece, dict[str, str]]:
        pieces, names = self._all(db)
        if no not in pieces:
            raise Refused("There is no such piece.")
        return pieces[no], names

    @staticmethod
    def _keep(db: sqlite3.Connection, piece: Piece, action: str, person: Person, submitter: str | None = None) -> None:
        item = piece.item
        db.execute(
            "insert into versions (piece, action, kind, section, what, place, link, attack, removed, whole, email, name, agent, at, submitter) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (piece.no, action, item.kind, item.section, item.what, item.where, item.link, item.attack, piece.removed, piece.whole, person.email, person.name, person.agent, now(), submitter),
        )

    def _submitter(self, name: str, person: Person) -> str | None:
        """The name of another member, which only a lead may write down."""
        if not name:
            return None
        if not person.lead:
            raise Refused("Only the lead can add something in another person's name.")
        if name not in self._members():
            raise Refused(f"This name is not on the list. The names are: {', '.join(self._members())}.")
        return name

    @staticmethod
    def _groups(db: sqlite3.Connection) -> dict[str, dict[str, Any]]:
        """Every group by key. A removed one stays in the list, since an item in it may be brought back."""
        empty = dict.fromkeys(SOURCE_FIELDS, "")
        groups: dict[str, dict[str, Any]] = {key: {"key": key, "title": title, "by": None, "removed": False, **empty} for key, title in SECTIONS.items()}
        for row in db.execute("select * from groups order by id"):
            by = groups[row["key"]]["by"] if row["key"] in groups else row["name"]
            groups[row["key"]] = {"key": row["key"], "title": row["title"], "by": by, "removed": bool(row["removed"]), **{name: row[name] for name in SOURCE_FIELDS}}
        return groups

    @staticmethod
    def _with_state(groups: dict[str, dict[str, Any]], pieces: dict[str, Piece]) -> list[dict[str, Any]]:
        inside: dict[str, dict[str, Piece]] = {}
        for p in pieces.values():
            inside.setdefault(p.item.section, {})[p.no] = p
        return [g | {"state": source_state(*parts_of(g["key"], inside.get(g["key"], {}))) if g["type"] else None} for g in groups.values()]

    def groups(self) -> list[dict[str, Any]]:
        with self._open() as db:
            return self._with_state(self._groups(db), self._all(db)[0])

    def _keep_group(self, db: sqlite3.Connection, group: dict[str, Any], person: Person) -> None:
        names = ("key", "title", "removed", *SOURCE_FIELDS)
        db.execute(
            f"insert into groups ({', '.join(names)}, email, name, agent, at) values ({','.join('?' * (len(names) + 4))})",  # noqa: S608  the names are our own
            (*(group[name] for name in names), person.email, person.name, person.agent, now()),
        )

    @staticmethod
    def _fresh_title(title: str, groups: dict[str, dict[str, Any]], key: str = "") -> None:
        if any(g["title"].casefold() == title.casefold() and not g["removed"] and g["key"] != key for g in groups.values()):
            raise Refused("There is already a source or group with this name.")

    @staticmethod
    def _own_group(key: str, groups: dict[str, dict[str, Any]]) -> dict[str, Any]:
        if key not in groups or groups[key]["removed"]:
            raise Refused("There is no such group.")
        return groups[key]

    def _new_group(self, db: sqlite3.Connection, fields: dict[str, Any], person: Person) -> str:
        groups = self._groups(db)
        count = len(groups) - len(SECTIONS)
        if count >= GROUPS_LIMIT:
            raise Refused("The board has no room for more sources or groups.")
        self._fresh_title(fields["title"], groups)
        key = f"G{count + 1}"
        self._keep_group(db, dict.fromkeys(SOURCE_FIELDS, "") | fields | {"key": key, "removed": False}, person)
        return key

    def add_group(self, title: str, person: Person) -> str:
        with self._open() as db:
            return self._new_group(db, {"title": title}, person)

    def rename_group(self, key: str, title: str, person: Person) -> None:
        with self._open() as db:
            groups = self._groups(db)
            group = self._own_group(key, groups)
            self._fresh_title(title, groups, key)
            self._keep_group(db, group | {"title": title}, person)

    def remove_group(self, key: str, person: Person) -> None:
        """Remove an empty group or source."""
        only_people("remove", person)
        with self._open() as db:
            group = self._own_group(key, self._groups(db))
            if any(p.item.section == key and not p.removed for p in self._all(db)[0].values()):
                raise Refused("Move the items of this group first. Only an empty group can be removed.")
            self._keep_group(db, group | {"removed": True}, person)

    def add_source(self, source: Source, person: Person, volumes: int = 0) -> str:
        """A new source. volumes: for a book, how many parts to make, one for each volume."""
        check_source(source)
        if volumes and source.type != "Book":
            raise Refused("Only a book has volumes.")
        with self._open() as db:
            key = self._new_group(db, asdict(source), person)
            if volumes:
                self._add_parts(db, key, numbered("Volume", 1, volumes), person)
        return key

    def change_source(self, key: str, source: Source, person: Person) -> None:
        """Change what is said about a source, or make a group that people added into a source."""
        check_source(source)
        with self._open() as db:
            groups = self._groups(db)
            group = self._own_group(key, groups)
            if key in SECTIONS:
                raise Refused("This group cannot be a source.")
            self._fresh_title(source.title, groups, key)
            if any(group[name] != value for name, value in asdict(source).items()):
                self._keep_group(db, group | asdict(source), person)
            self._ensure_whole(db, key, person)

    def add_parts(self, key: str, names: list[str], person: Person) -> list[str]:
        """Add parts to a source, by their names: chapters, volumes, episodes. All of them or none."""
        with self._open() as db:
            return self._add_parts(db, key, names, person)

    def _add_parts(self, db: sqlite3.Connection, key: str, names: list[str], person: Person) -> list[str]:
        names = [name.strip() for name in names if name.strip()]
        group = self._own_group(key, self._groups(db))
        if not group["type"]:
            raise Refused("There is no such source.")
        if not 0 < len(names) <= PARTS_AT_ONCE:
            raise Refused(f"Add from 1 to {PARTS_AT_ONCE} parts at once.")
        texts = [f"{group['title']}: {name}" for name in names]
        if any(len(text) > 500 for text in texts):
            raise Refused("The name of a part is too long.")
        there = {p.item.what.casefold() for p in parts_of(key, self._all(db)[0])[0]}
        again = [name for name, text in zip(names, texts, strict=True) if text.casefold() in there]
        if again or len({text.casefold() for text in texts}) < len(texts):
            raise Refused(f"Some of these parts are there already, or are named twice: {', '.join(again[:5]) or 'see the list'}.")
        added = [self._add(db, Item("Piece of work", key, text, "", ""), person) for text in texts]
        self._ensure_whole(db, key, person)
        return added

    def _add(self, db: sqlite3.Connection, item: Item, person: Person, submitter: str | None = None, whole: bool = False) -> str:
        count = db.execute("select count(*) from versions where action = 'add'").fetchone()[0]
        if count >= ITEMS_LIMIT:
            raise Refused("The board is full.")
        no = f"N{count + 1}"
        self._keep(db, Piece(no, item, State("Open"), whole=whole), "add", person, submitter)
        return no

    def _ensure_whole(self, db: sqlite3.Connection, key: str, person: Person) -> None:
        """A source with a second part gets its piece that compiles the whole of it."""
        group = self._groups(db)[key]
        if not group["type"] or group["removed"]:
            return
        parts, whole = parts_of(key, self._all(db)[0])
        if len(parts) > 1 and whole is None:
            self._add(db, Item("Piece of work", key, f"{group['title']}: {WHOLE}", WHOLE_WHERE, ""), person, whole=True)

    def _check_group(self, db: sqlite3.Connection, key: str) -> None:
        groups = self._groups(db)
        if key not in groups or groups[key]["removed"]:
            raise Refused(f"There is no such group. The groups are: {', '.join(g['key'] + ' ' + g['title'] for g in groups.values() if not g['removed'])}.")

    def add(self, item: Item, person: Person, submitted_by: str = "") -> str:
        submitter = None if submitted_by == person.name else self._submitter(submitted_by, person)
        with self._open() as db:
            self._check_group(db, item.section)
            no = self._add(db, item, person, submitter)
            self._ensure_whole(db, item.section, person)
        return no

    def change(self, no: str, item: Item, version: int, person: Person, submitted_by: str = "", keep_attack: bool = False) -> None:
        """version is the one the person was looking at, so that nobody writes over a change they have not seen. keep_attack: the sender did not say anything about the attack, as agents and pages from before that field."""
        submitter = self._submitter(submitted_by, person)
        with self._open() as db:
            piece, _ = self._find(db, no)
            if piece.version != version:
                raise Refused(f"{piece.changed_by} changed this while you were writing. Look at the new version first.")
            if keep_attack:
                item = replace(item, attack=piece.item.attack)
            if item.section != piece.item.section:
                if piece.whole:
                    raise Refused("This piece compiles its source, so it stays with it.")
                self._check_group(db, item.section)
            if submitter == (piece.by or self._lead()):
                submitter = None  # as it was
            if piece.item != item or submitter:
                self._keep(db, replace(piece, item=item), "edit", person, submitter)
                self._ensure_whole(db, item.section, person)

    def restore(self, no: str, version: int, person: Person) -> None:
        with self._open() as db:
            piece, _ = self._find(db, no)
            row = db.execute("select * from versions where id = ? and piece = ?", (version, no)).fetchone()
            start = from_file(self._road()).get(no) if version == START else None
            item = item_of(row) if row else start.item if start else None
            if item is None:
                raise Refused("There is no such version.")
            self._keep(db, replace(piece, item=item), "restore", person)
            self._ensure_whole(db, item.section, person)

    def mark(self, no: str, action: str, person: Person) -> None:
        """Remove an item, or bring it back."""
        only_people(action, person)
        with self._open() as db:
            piece, names = self._find(db, no)
            holder = piece.state.holder
            if action == "remove" and holder and holder != person.email:
                raise Refused(f"{names[holder]} is working on this, so it cannot be removed now.")
            if action not in ("remove", "bring_back"):
                raise Refused("Unknown step.")
            if piece.whole:
                self._check_whole(db, piece, action)
            self._keep(db, replace(piece, removed=action == "remove"), action, person)
            self._ensure_whole(db, piece.item.section, person)

    def _check_whole(self, db: sqlite3.Connection, piece: Piece, action: str) -> None:
        parts, whole = parts_of(piece.item.section, self._all(db)[0])
        if action == "remove" and len(parts) > 1:
            raise Refused("The board keeps this piece while its source has more than one part.")
        if action == "bring_back" and whole and whole.no != piece.no:
            raise Refused("This source has such a piece already.")

    def act(self, no: str, action: str, note: str, person: Person, seen: int | None = None, seen_file: int | None = None) -> None:
        """seen and seen_file are what the person was looking at; a check counts only for the text and the files as they are now."""
        note = note.strip()
        if len(note) > NOTE_LIMIT:
            raise Refused(f"A comment can have at most {NOTE_LIMIT} characters.")
        if action == "comment" and not note:
            raise Refused("Write a comment first.")
        only_people(action, person)
        with self._open() as db:
            piece, names = self._find(db, no)
            if piece.removed:
                raise Refused("This was removed. Bring it back first.")
            if action == "checked" and seen != piece.version:
                raise Refused(f"{piece.changed_by or 'Someone'} changed this while you were checking. Look at the new version first.")
            if action == "checked" and seen_file != piece.last_file:
                raise Refused("The files changed while you were checking. Look at the new ones first.")
            if piece.state.status == "Needs checking" and action in ("take", "checked") and piece.state.holder in (None, person.email):
                other_checker(piece, person)
            new = next_state(action, piece.state, person, names)
            starting = action == "ready" or (action == "take" and piece.state.status == "Open")
            if piece.whole and starting and not all_indexed(parts_of(piece.item.section, self._all(db)[0])[0]):
                raise Refused("This waits for the other parts: they have to be indexed first.")
            db.execute(
                "insert into steps (piece, action, status, holder, email, name, note, agent, version, last_file, at) values (?,?,?,?,?,?,?,?,?,?,?)",
                (no, action, new.status, new.holder, person.email, person.name, note, person.agent, piece.version, piece.last_file, now()),
            )

    def take_back(self, no: str, step: int, person: Person) -> None:
        """Take back a comment that this person, or an agent of theirs, wrote. What else was done in that step stays."""
        with self._open() as db:
            row = db.execute("select email, note from steps where id = ? and piece = ?", (step, no)).fetchone()
            if row is None or not row["note"]:
                raise Refused("There is no such comment.")
            if row["email"] != person.email:
                raise Refused("Only the person who wrote a comment can take it back.")
            db.execute("insert or ignore into taken_back (step, agent, at) values (?,?,?)", (step, person.agent, now()))

    def _keep_file(self, no: str, file: str, text: str | None, person: Person) -> int:
        with self._open() as db:
            piece, _ = self._find(db, no)
            if piece.removed:
                raise Refused("This was removed. Bring it back first.")
            if text is None:
                if db.execute("select text from files where piece = ? and file = ? order by id desc limit 1", (no, file)).fetchone()["text"] is None:
                    raise Refused("This file was already taken away.")
            elif db.execute("select count(*) from files where piece = ? and text is not null", (no,)).fetchone()[0] >= FILES_LIMIT:
                raise Refused("This piece cannot take more files.")
            row = db.execute("insert into files (piece, file, text, email, name, agent, at) values (?,?,?,?,?,?,?)", (no, file, text, person.email, person.name, person.agent, now()))
            return int(row.lastrowid or 0)

    def add_file(self, no: str, file: str, data: bytes, person: Person) -> int:
        """Keep a file with a piece. The same name again is a new version."""
        if not FILE_NAME.fullmatch(file):
            raise Refused("The file's name must end in .md, .csv or .txt, and have only English letters, numbers, spaces, dots, brackets and dashes.")
        if len(data) > FILE_LIMIT:
            raise Refused(f"A file can have at most {FILE_LIMIT // 1_000_000} MB.")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise Refused("This is not a text file. Save it as plain text (UTF-8).") from error
        if "\0" in text:
            raise Refused("This is not a text file. Save it as plain text (UTF-8).")
        if not text.strip():  # a file without text would look like one that was taken away
            raise Refused("There is nothing in this file.")
        return self._keep_file(no, file, text, person)

    def withdraw_file(self, no: str, file_id: int, person: Person) -> None:
        """Take a file away from a piece. Its versions stay in the history."""
        only_people("remove", person)
        file, _ = self.file(no, file_id)
        self._keep_file(no, file, None, person)

    def file(self, no: str, file_id: int) -> tuple[str, str]:
        """A version of a file: its name and its text."""
        with self._open() as db:
            row = db.execute("select file, text from files where id = ? and piece = ? and text is not null", (file_id, no)).fetchone()
        if row is None:
            raise Refused("There is no such file.")
        return row["file"], row["text"]

    def _lead(self) -> str | None:
        return next((name for name, lead in self._members().items() if lead), None)

    def pieces(self, viewer: Person | None = None) -> list[dict[str, Any]]:
        """Every piece as it is now, for people who are signed in. Emails are left out."""
        return self.view(viewer)[0]

    def view(self, viewer: Person | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The pieces and the groups as they are at one moment."""
        with self._open() as db:
            pieces, names = self._all(db)
            groups = self._with_state(self._groups(db), pieces)
        me = viewer.email if viewer else ""
        lead = self._lead()
        waiting = {p.no for p in pieces.values() if waits(p, pieces)}
        return [
            {"no": p.no, **asdict(p.item), "status": p.state.status, "whole": p.whole, "waits": p.no in waiting}
            | {"holder": names[p.state.holder] if p.state.holder else None, "done_by": names[p.state.worker] if p.state.worker else None}
            | {"mine": p.state.holder == me, "my_work": p.state.worker == me, "by": p.by or lead, "changed_by": p.changed_by, "version": p.version}
            | {"new": is_new(p), "changed": changed(p), "removed": p.removed, "comments": p.comments, "files": p.files, "last_file": p.last_file, "at": p.at}
            for p in pieces.values()
        ], groups

    def history(self, no: str, viewer: Person | None = None) -> dict[str, list[dict[str, Any]]]:
        """What was said and done, and every version of the text; newest first."""
        with self._open() as db:
            self._find(db, no)
            steps = db.execute(
                """select id, action, name, steps.agent, iif(step is null, note, '') as note, steps.at, email = ? as mine, step is not null as taken_back
                from steps left join taken_back on step = id where piece = ? order by id desc limit ?""",
                (viewer.email if viewer else "", no, HISTORY_LIMIT),
            ).fetchall()
            rows = db.execute("select * from versions where piece = ? order by id desc limit ?", (no, HISTORY_LIMIT)).fetchall()
            files = db.execute("select id, file, length(cast(text as blob)) as size, name, agent, at, id = max(id) over (partition by file) as current from files where piece = ? order by id desc", (no,)).fetchall()
        versions = [{"id": r["id"], "action": r["action"], "name": r["name"], "agent": bool(r["agent"]), "at": r["at"], "submitter": r["submitter"], **asdict(item_of(r))} for r in rows]
        start = from_file(self._road()).get(no)
        return {"files": [{**f, "agent": bool(f["agent"]), "current": bool(f["current"])} for f in map(dict, files)], "steps": [{**s, "agent": bool(s["agent"]), "mine": bool(s["mine"]), "taken_back": bool(s["taken_back"])} for s in map(dict, steps)], "versions": [*versions, {"id": START, "action": "start", "name": None, "agent": False, "at": None, "submitter": None, **asdict(start.item)}] if start else versions}

    def guide(self) -> dict[str, str]:
        """The pages of the skill that say how the work is done, by name. They come with the published roadmap, and are written only there."""
        pages: dict[str, str] = self._road().get("guide", {})
        return pages

    def roadmap(self) -> dict[str, Any]:
        """roadmap.json as the roadmap page and the skill read it, live, and with nothing about people."""
        road = self._road()
        road.pop("guide", None)  # only for agents, through the connector
        with self._open() as db:
            pieces, _ = self._all(db)
            groups = self._groups(db)
        used = {p.item.section for p in pieces.values() if not p.removed}
        road["groups"] = [{name: g[name] for name in ("key", "title", *SOURCE_FIELDS, "state")} for g in self._with_state(groups, pieces) if not g["removed"] or g["key"] in used]
        road["pieces"] = [
            {"no": p.no, "what": p.item.what, "where": p.item.where, "status": p.state.status, "section": p.item.section} | ({"link": p.item.link} if p.item.link else {}) | ({"attack": p.item.attack} if p.item.attack else {}) | ({"new": True} if is_new(p) else {}) | ({"changed": True} if changed(p) else {}) | ({"whole": True} if p.whole else {}) | ({"waits": True} if waits(p, pieces) else {})
            for p in pieces.values()
            if not p.removed
        ]
        return road
