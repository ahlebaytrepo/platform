"""What an item has to look like, whether a person or an agent writes it."""
from typing import Annotated, Literal

from board import Item
from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["Question", "Verse or narration", "Argument", "Book", "Article or blog", "Video", "Other collection", "Piece of work"]
Section = Annotated[str, Field(pattern=r"^([QMSPAO]|G[1-9][0-9]{0,2})$")]


class Text(BaseModel):
    """An item as a person writes it."""

    model_config = ConfigDict(str_strip_whitespace=True)
    kind: Kind
    section: Section
    what: str = Field(min_length=5, max_length=500)
    where: str = Field(default="", max_length=300)
    link: str = Field(default="", max_length=500, pattern=r"^(https?://[^\s\\]+|/[^/\s\\][^\s\\]*)?$")
    attack: str | None = Field(default=None, max_length=500)  # None: not sent, so an item keeps what it has

    def item(self) -> Item:
        return Item(self.kind, self.section, self.what, self.where, self.link, self.attack or "")


class Title(BaseModel):
    """The name of a group."""

    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=100, pattern=r"^[^\r\n]+$")
