"""The board's web server: checks who is signed in, then applies board.py. Settings come from the environment; run_local.sh sets them for this computer."""
import hashlib
import json
import os
import urllib.error
import urllib.request
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

import connector
from access import SCOPE, Access
from board import FILE_LIMIT, NOTE_LIMIT, Board, Person, Refused
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from forms import NewSource, Parts, SourceText, Text, Title
from mcp.server.auth.routes import build_metadata, create_protected_resource_routes
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl, BaseModel, Field

HERE = Path(__file__).parent
BASE = "/kalam/checklist"
LOOKUP_SECONDS = 5
FIREBASE = {"apiKey": os.environ["FIREBASE_API_KEY"], "projectId": os.environ["FIREBASE_PROJECT"], "authDomain": os.environ["FIREBASE_AUTH_DOMAIN"]}
EMULATOR = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "")  # such as 127.0.0.1:9099, never set on a real server
if EMULATOR and not FIREBASE["projectId"].startswith("demo-"):
    raise SystemExit("The sign-in emulator may only be used with a demo- project.")
PEOPLE = Path(os.environ["CHECKLIST_PEOPLE"])
SELF = os.environ["CHECKLIST_ADDRESS"] + BASE  # as the outside sees it
AGENTS = SELF + "/mcp"
FILE = SELF + "/file"


def people() -> dict[str, dict[str, str]]:
    """The people taking part, by email. Read each time, so that a change to the list holds at once."""
    return {p["email"].lower(): p for p in json.loads(PEOPLE.read_text(encoding="utf-8"))}


def names() -> dict[str, str]:
    return {email: p["name"] for email, p in people().items()}


def members() -> dict[str, bool]:
    return {p["name"]: p["role"] == "lead" for p in people().values()}


def person_of(email: str, agent: bool = False) -> Person | None:
    found = people().get(email)
    return Person(email, found["name"], agent, found["role"] == "lead") if found else None


board = Board(Path(os.environ["CHECKLIST_ROADMAP"]), Path(os.environ["CHECKLIST_DATABASE"]), members)


access = Access(Path(os.environ["CHECKLIST_AGENTS"]), AGENTS, SELF + "/connect", names)
agents = connector.make(board, access, lambda email: person_of(email, agent=True), SELF, AGENTS, FILE)
# No check of the Host header: every call needs a key that a browser never sends by itself
agents_app = agents.streamable_http_app(stateless_http=True, json_response=True, transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


class New(Text):
    submitted_by: str = Field(default="", max_length=100)  # another member; only the lead may fill it in


class Change(New):
    version: int


class Step(BaseModel):
    action: str = Field(max_length=20)
    version: int | None = None  # the text the person was looking at
    last_file: int | None = None  # and the files
    note: str = Field(default="", max_length=NOTE_LIMIT)


def account(token: str) -> dict[str, Any]:
    """Ask Firebase whose sign-in this is. It answers only for a valid token of this project."""
    host = f"http://{EMULATOR}/identitytoolkit.googleapis.com" if EMULATOR else "https://identitytoolkit.googleapis.com"
    request = urllib.request.Request(
        f"{host}/v1/accounts:lookup?key={FIREBASE['apiKey']}",
        data=json.dumps({"idToken": token}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=LOOKUP_SECONDS) as answer:
            users = json.load(answer).get("users", [])
    except urllib.error.HTTPError as error:
        if error.code == 400:
            raise HTTPException(401, "Please sign in again.") from error
        raise HTTPException(503, "Sign-in could not be checked. Try again in a minute.") from error
    except (OSError, ValueError) as error:
        raise HTTPException(503, "Sign-in could not be checked. Try again in a minute.") from error
    if len(users) != 1:
        raise HTTPException(401, "Please sign in again.")
    found: dict[str, Any] = users[0]
    return found


def signed_in(authorization: Annotated[str, Header()] = "") -> Person:
    """The invited person behind the request. Being signed in is not enough: the verified email must be on our list."""
    kind, _, token = authorization.partition(" ")
    if kind != "Bearer" or not token:
        raise HTTPException(401, "Please sign in.")
    user = account(token)
    email = str(user.get("email", "")).lower()
    person = person_of(email)
    if user.get("disabled") or not user.get("emailVerified") or person is None:
        raise HTTPException(403, "Taking part is by invitation, and this account is not on the list. You can still look at the board.")
    return person


@asynccontextmanager
async def running(_app: FastAPI) -> AsyncIterator[None]:
    async with agents.session_manager.run():
        yield


app = FastAPI(lifespan=running, docs_url=None, redoc_url=None, openapi_url=None)
SignedIn = Annotated[Person, Depends(signed_in)]


async def sent_file(request: Request) -> bytes:
    """The body as it is, read only up to the limit."""
    data = b""
    async for part in request.stream():
        data += part
        if len(data) > FILE_LIMIT:
            raise HTTPException(413, f"A file can have at most {FILE_LIMIT // 1_000_000} MB.")
    return data


SentFile = Annotated[bytes, Depends(sent_file)]


def as_download(found: tuple[str, str]) -> PlainTextResponse:
    """Always plain text to save, never a page that a browser would run. board.py allows only safe names."""
    return PlainTextResponse(found[1], headers={"Content-Disposition": f'attachment; filename="{found[0]}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@app.exception_handler(Refused)
def refused(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 409)


@app.get(BASE + "/api/config")
def config() -> dict[str, Any]:
    """What the page needs to offer sign-in. None of it is secret."""
    return {"firebase": FIREBASE, "emulator": f"http://{EMULATOR}" if EMULATOR else None}


@app.get(BASE + "/api/pieces")
def pieces(person: SignedIn) -> dict[str, Any]:
    every, groups = board.view(person)
    return {"you": person.name, "agents": access.connected(person.email), "pieces": every, "groups": groups} | ({"members": list(members())} if person.lead else {})


@app.get(BASE + "/api/pieces/{no}/history")
def history(no: str, person: SignedIn) -> dict[str, list[dict[str, Any]]]:
    return board.history(no, person)


@app.post(BASE + "/api/pieces/{no}")
def act(no: str, step: Step, person: SignedIn) -> dict[str, Any]:
    board.act(no, step.action, step.note, person, step.version, step.last_file)
    return pieces(person)


@app.post(BASE + "/api/items")
def add(text: New, person: SignedIn) -> dict[str, Any]:
    return {"added": board.add(text.item(), person, text.submitted_by)} | pieces(person)


@app.post(BASE + "/api/groups")
def add_group(given: Title, person: SignedIn) -> dict[str, Any]:
    return {"added": board.add_group(given.title, person)} | pieces(person)


@app.put(BASE + "/api/groups/{key}")
def rename_group(key: str, given: Title, person: SignedIn) -> dict[str, Any]:
    board.rename_group(key, given.title, person)
    return pieces(person)


@app.post(BASE + "/api/groups/{key}/remove")
def remove_group(key: str, person: SignedIn) -> dict[str, Any]:
    board.remove_group(key, person)
    return pieces(person)


@app.post(BASE + "/api/sources")
def add_source(given: NewSource, person: SignedIn) -> dict[str, Any]:
    return {"added": board.add_source(given.source(), person, given.volumes)} | pieces(person)


@app.put(BASE + "/api/sources/{key}")
def change_source(key: str, given: SourceText, person: SignedIn) -> dict[str, Any]:
    board.change_source(key, given.source(), person)
    return pieces(person)


@app.post(BASE + "/api/sources/{key}/parts")
def add_parts(key: str, given: Parts, person: SignedIn) -> dict[str, Any]:
    board.add_parts(key, given.all_names(), person)
    return pieces(person)


@app.put(BASE + "/api/pieces/{no}")
def change(no: str, text: Change, person: SignedIn) -> dict[str, Any]:
    board.change(no, text.item(), text.version, person, text.submitted_by, keep_attack=text.attack is None)
    return pieces(person)


@app.post(BASE + "/api/pieces/{no}/files")
def add_file(no: str, person: SignedIn, data: SentFile, name: Annotated[str, Query(max_length=100)]) -> dict[str, Any]:
    board.add_file(no, name, data, person)
    return pieces(person)


@app.get(BASE + "/api/pieces/{no}/files/{file_id}")
def open_file(no: str, file_id: int, _person: SignedIn) -> PlainTextResponse:
    return as_download(board.file(no, file_id))


@app.post(BASE + "/api/pieces/{no}/comments/{step_id}/take-back")
def take_back(no: str, step_id: int, person: SignedIn) -> dict[str, Any]:
    board.take_back(no, step_id, person)
    return pieces(person)


@app.post(BASE + "/api/pieces/{no}/files/{file_id}/withdraw")
def withdraw_file(no: str, file_id: int, person: SignedIn) -> dict[str, Any]:
    board.withdraw_file(no, file_id, person)
    return pieces(person)


def passed(authorization: str, purpose: str) -> tuple[Person, dict[str, Any]]:
    """The agent that got this pass from the connector a moment ago."""
    found = access.use_pass(authorization.removeprefix("Bearer "), purpose)
    if found is None:
        raise HTTPException(401, "This pass was used already, or has run out. Ask the connector for a new one.")
    person = person_of(found[0], agent=True)
    if person is None:
        raise HTTPException(403, "This person is not on the list of people taking part.")
    return person, found[1]


@app.post(BASE + "/file")
def file_from_agent(data: SentFile, authorization: Annotated[str, Header()] = "") -> dict[str, Any]:
    person, details = passed(authorization, "send")
    return {"kept_with": details["no"], "file": details["file"], "version": board.add_file(details["no"], details["file"], data, person), "bytes": len(data)}


@app.get(BASE + "/file")
def file_for_agent(authorization: Annotated[str, Header()] = "") -> PlainTextResponse:
    _person, details = passed(authorization, "open")
    return as_download(board.file(details["no"], details["file_id"]))


@app.post(BASE + "/api/pieces/{no}/restore/{version}")
def restore(no: str, version: int, person: SignedIn) -> dict[str, Any]:
    board.restore(no, version, person)
    return pieces(person)


@app.post(BASE + "/api/pieces/{no}/{action}")
def mark(no: str, action: Literal["remove", "bring_back"], person: SignedIn) -> dict[str, Any]:
    board.mark(no, action, person)
    return pieces(person)


class Answer(BaseModel):
    ask: str = Field(max_length=100)
    allow: bool


@app.get(BASE + "/api/agents/asks/{ask}")
def who_asks(ask: str, person: SignedIn) -> dict[str, str]:
    asks = access.who_asks(ask)
    if asks is None:
        raise HTTPException(404, "This request has run out. Start again from your AI app.")
    return asks | {"you": person.name}


@app.post(BASE + "/api/agents/answer")
def answer(given: Answer, person: SignedIn) -> dict[str, str]:
    go = access.answer(given.ask, person.email, given.allow)
    if go is None:
        raise HTTPException(404, "This request has run out. Start again from your AI app.")
    return {"go": go}


@app.post(BASE + "/api/agents/disconnect")
def disconnect(person: SignedIn) -> dict[str, Any]:
    access.disconnect(person.email)
    return pieces(person)


@app.get("/kalam/roadmap/roadmap.json")
@app.get(BASE + "/roadmap.json")
def roadmap() -> dict[str, Any]:
    """Open to all: the roadmap as it is now, without names. The skill reads it at the first address."""
    return board.roadmap()


def with_script(name: str, headers: dict[str, str] | None = None) -> HTMLResponse:
    """A page whose script's address changes when the script does, since caches keep the old copy for hours."""
    mark = hashlib.sha256((HERE / f"{name}.js").read_bytes()).hexdigest()[:10]
    return HTMLResponse((HERE / f"{name}.html").read_text(encoding="utf-8").replace(f'src="{name}.js"', f'src="{name}.js?v={mark}"'), headers=headers)


@app.get(BASE + "/")
def page() -> HTMLResponse:
    return with_script("page")


@app.get(BASE + "/agent")
def set_up_agent() -> PlainTextResponse:
    """The one link a person gives to an agent. Open to all, since an agent has no sign-in yet; it holds nothing about people."""
    text = (HERE / "agent.txt").read_text(encoding="utf-8")
    for mark, address in {"{board}": SELF + "/", "{connector}": AGENTS, "{skill}": os.environ["CHECKLIST_ADDRESS"] + board.roadmap()["skill"]}.items():
        text = text.replace(mark, address)
    return PlainTextResponse(text)


@app.get(BASE + "/connect")
def connect_page() -> HTMLResponse:
    """Where a person allows an agent. No other site may show this page inside its own."""
    return with_script("connect", {"Content-Security-Policy": "frame-ancestors 'none'", "X-Frame-Options": "DENY"})


@app.get(BASE + "/connect.js")
def connect_script() -> FileResponse:
    return FileResponse(HERE / "connect.js")


@app.get("/.well-known/oauth-authorization-server" + BASE)
def sign_in_facts() -> JSONResponse:
    """Tells an agent's app where to sign in. The standard puts this address at the root of the site."""
    facts = build_metadata(AnyHttpUrl(SELF), None, ClientRegistrationOptions(enabled=True, valid_scopes=[SCOPE]), RevocationOptions(enabled=True))
    return JSONResponse(facts.model_dump(mode="json", exclude_none=True))


@app.get(BASE + "/page.js")
def script() -> FileResponse:
    return FileResponse(HERE / "page.js")


@app.get(BASE + "/api/take-part")
def take_part(_person: SignedIn) -> dict[str, str]:
    """How to take part, only for people on the list. roadmap.json names the newest skill file."""
    return {"text": (HERE / "take-part.html").read_text(encoding="utf-8"), "skill": board.roadmap()["skill"]}


app.router.routes.extend(create_protected_resource_routes(AnyHttpUrl(AGENTS), [AnyHttpUrl(SELF)], [SCOPE], "Kalam board"))
app.mount(BASE, agents_app)  # /mcp, and the sign-in steps /register, /authorize, /token and /revoke
if os.environ.get("CHECKLIST_SITE"):  # on this computer only: the built site around the page
    app.mount("/", StaticFiles(directory=os.environ["CHECKLIST_SITE"], html=True))
