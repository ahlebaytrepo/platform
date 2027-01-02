"""The tools that read the library and the books, written once for the two connectors: the board's, for members, and the open one (public.py). Nothing here knows of the board."""
from collections.abc import Callable, Coroutine
from typing import Annotated, Any, Literal

import books
import library
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
Collection = Literal["alvahy", "bakri", "kol", "fiqh", "hadith", "quran", "duas"]


def add(server: MCPServer, allow: Callable[[str], object], full_books: bool) -> None:
    """allow(tool) raises ToolError when this call may not be made now. full_books: also the tools that find, read and search whole books."""

    async def from_library(tool: str, **question: Any) -> str:
        allow(tool)
        try:
            return await library.ask(tool, question)
        except (library.Unavailable, library.NotAccepted) as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=READ, structured_output=False)
    async def search_library(
        query: Annotated[str, Field(description="Words or a phrase, Arabic first", min_length=1, max_length=300)],
        collection: Annotated[Collection | None, Field(description="alvahy: narrations of the Ahlul Bait (a.s.) on the Quran. bakri: Bakri books and tafseers. kol: King of Links, passages from Bakri sources filed by topic. fiqh: jurisprudence. hadith: hadith books such as Behaar al-Anwaar. quran: verses. duas: duas and ziyaraat, by title. Leave it out to search alvahy, bakri, kol and fiqh together: that leaves out hadith, so search with collection hadith as well")] = None,
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
        start: Annotated[int, Field(description="Skip this many results", ge=0, le=9900)] = 0,
    ) -> str:
        """Search the library of Quran, hadith, tafseer, fiqh, duas and Bakri books. It does not search the board. Results are short snippets, each with an id that read_passage takes to read the whole passage. `topics` are King of Links subjects close in meaning to an English query; read_passage lists their passages."""
        return await from_library("search", query=query, collection=collection, limit=limit, start=start)

    @server.tool(annotations=READ, structured_output=False)
    async def read_passage(
        id: Annotated[str, Field(description="An id from search_library; or a verse such as 2:255, which gives the verse and the narrations on it (2:255/bakri for the Bakri tafseers); or a surah number such as 103", min_length=1, max_length=250)],
        start: Annotated[int, Field(description="Where to go on, as `more` says", ge=0, le=5_000_000)] = 0,
    ) -> str:
        """Read one passage, hadith, dua, topic, verse or surah of the library in full, with its citation and permanent url."""
        return await from_library("fetch", id=id, start=start)

    if full_books:
        add_books(server, allow)


def add_books(server: MCPServer, allow: Callable[[str], object]) -> None:
    """Find a book, read its page, search inside the books."""

    async def from_books(asked: Coroutine[Any, Any, dict[str, Any]]) -> dict[str, Any]:
        try:
            return await asked
        except (books.NotFound, books.Unavailable, books.BadPattern) as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=READ)
    async def find_book(title: Annotated[str, Field(description="Words of the title or the author, in Arabic or English, such as مجمع البيان or al-Mizan", min_length=2, max_length=100)]) -> dict[str, Any]:
        """Find a book held page by page, to read it with read_page. The dictionaries, such as Lisaan al-Arab, are among them. Use it when you have a book, volume and page, or search_library does not give the book you need."""
        allow("find_book")
        return await from_books(books.find(title))

    @server.tool(annotations=READ)
    async def read_page(
        book: Annotated[str, Field(description="The book's number, from find_book", max_length=10)],
        page: Annotated[int, Field(ge=0, le=100_000)],
        volume: Annotated[int, Field(description="1 for a book in one volume", ge=0, le=999)] = 1,
    ) -> dict[str, Any]:
        """Read one page of a book by volume and page, with its citation, and its permanent url or its edition. The text can run on to the next page. Page numbers differ between editions: name the edition when you cite."""
        allow("read_page")
        return await from_books(books.read(book, volume, page))

    @server.tool(annotations=READ)
    async def grep_books(
        pattern: Annotated[str, Field(description="A ripgrep regular expression, such as فساد التقليد or برهان.{0,60}التمانع . Write it without vowel marks. Latin letters match in either case", min_length=2, max_length=200)],
        book: Annotated[list[str] | None, Field(description="Numbers from find_book, to search only these. Leave it out to search every book", max_length=20)] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 30,
        start: Annotated[int, Field(description="Skip this many matches", ge=0, le=5000)] = 0,
    ) -> dict[str, Any]:
        """Grep the words inside the books: every page of the books that find_book gives. The Arabic word for and (و) is found with or without a space after it. A line is a paragraph, so a pattern does not run from one page to the next. Gives how many lines match in each book, and each match with its volume and page."""
        allow("grep_books")
        return await from_books(books.grep(pattern, book or [], limit, start))
