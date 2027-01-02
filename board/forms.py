"""What an item has to look like, whether a person or an agent writes it."""
from typing import Annotated, Literal

from board import PARTS_AT_ONCE, Item, Source, numbered
from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["Question", "Verse or narration", "Argument", "Book", "Article or blog", "Video", "Other collection", "Piece of work"]
Section = Annotated[str, Field(pattern=r"^([QMSPAO]|G[1-9][0-9]{0,2})$")]
SourceType = Literal["Book", "Channel", "Blog", "Site", "Videos", "Paper", "Writer"]
Stance = Literal["", "Attacks Shia beliefs", "Attacks the Holy Quran"]
LINK = r"^(https?://[^\s\\]+|/[^/\s\\][^\s\\]*)?$"
LINE = r"^[^\r\n]*$"


class Text(BaseModel):
    """An item as a person writes it."""

    model_config = ConfigDict(str_strip_whitespace=True)
    kind: Kind
    section: Section
    what: str = Field(min_length=5, max_length=500)
    where: str = Field(default="", max_length=300)
    link: str = Field(default="", max_length=500, pattern=LINK)
    attack: str | None = Field(default=None, max_length=500)  # None: not sent, so an item keeps what it has

    def item(self) -> Item:
        return Item(self.kind, self.section, self.what, self.where, self.link, self.attack or "")


class Title(BaseModel):
    """The name of a group."""

    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=100, pattern=r"^[^\r\n]+$")


class SourceText(BaseModel):
    """A source as a person writes it."""

    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=100, pattern=LINE)
    type: SourceType
    author: str = Field(default="", max_length=200, pattern=LINE)
    about: str = Field(default="", max_length=500)
    link: str = Field(default="", max_length=500, pattern=LINK)
    book_link: str = Field(default="", max_length=500, pattern=LINK)
    stance: Stance = ""

    def source(self) -> Source:
        return Source(self.title, self.type, self.author, self.about, self.link, self.book_link, self.stance)


class NewSource(SourceText):
    volumes: int = Field(default=0, ge=0, le=PARTS_AT_ONCE)  # for a book: one part for each


class Parts(BaseModel):
    """New parts of a source: a list of names, or a word with the first and the last number."""

    model_config = ConfigDict(str_strip_whitespace=True)
    names: list[Annotated[str, Field(max_length=300, pattern=LINE)]] = Field(default=[], max_length=PARTS_AT_ONCE)
    word: str = Field(default="", max_length=30, pattern=LINE)
    first: int = Field(default=0, ge=0, le=100_000)
    last: int = Field(default=0, ge=0, le=100_000)

    def all_names(self) -> list[str]:
        return [name for name in self.names if name] or numbered(self.word, self.first, self.last)
