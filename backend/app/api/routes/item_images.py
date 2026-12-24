"""POST /api/item-images — a photo for cards that have none, or whose photo
didn't load: older saved results, and pictures that disappeared since."""

from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from ...schemas.request import PlaceName
from ...services import item_images

router = APIRouter()

Text = Annotated[str, StringConstraints(max_length=300)]
Url = Annotated[str, StringConstraints(max_length=2048)]


class ImageItem(BaseModel):
    # No link is taken from the caller: only what names the item
    name: Text = Field(min_length=1)
    city: PlaceName | None = None
    location: Text | None = None
    neighborhood: Text | None = None
    neighbourhood: Text | None = None
    venue: Text | None = None
    category: Text | None = None


class ItemImagesRequest(BaseModel):
    section: Literal["hotels", "activities", "places_to_see", "events"]
    destination: PlaceName = ""
    items: list[ImageItem] = Field(min_length=1, max_length=24)
    # Addresses that didn't load for this caller: never answered again
    failed_urls: list[Url] = Field(default_factory=list, max_length=48)


@router.post("/item-images")
async def find_item_images(body: ItemImagesRequest):
    """``{"images": [image | null, …]}`` in the order of ``items``."""
    data = {"results": [i.model_dump(exclude_none=True) for i in body.items]}
    out = await item_images.attach_images(
        body.section,
        data,
        SimpleNamespace(destination=body.destination, destinations=None),
        avoid=frozenset(body.failed_urls),
        budget_s=item_images.ROUTE_BUDGET_S,
    )
    return {"images": [item.get("image") for item in out["results"]]}
