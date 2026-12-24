"""Which pictures we never show: stock libraries' watermarked previews.

Stock libraries publish their catalogue with a watermark across the picture and
rank high in every image search, so they are refused by site before anything is
downloaded. Copies that travelled elsewhere are caught by looking at the picture
(``image_review``). The web and Android clients carry the same site list for
images saved in older plans.
"""

import re
from urllib.parse import urlsplit

# Brand names that identify a stock library anywhere in a host name
# ("c8.alamy.com", "media.gettyimages.co.uk", "thumbs.dreamstime.com")
_STOCK_BRANDS = (
    "agefotostock",
    "alamy",
    "bigstock",
    "bridgemanimages",
    "canstockphoto",
    "colourbox",
    "crushpixel",
    "depositphotos",
    "dreamstime",
    "featurepics",
    "focusedcollection",
    "fotolia",
    "fotosearch",
    "freepik",
    "gettyimages",
    "gograph",
    "imago-images",
    "istockphoto",
    "masterfile",
    "mauritius-images",
    "photocase",
    "photoshelter",
    "picfair",
    "pixtastock",
    "plainpicture",
    "robertharding",
    "sciencephoto",
    "shutterstock",
    "stockfood",
    "stockfresh",
    "stocklib",
    "stockphoto",
    "stocksy",
    "superstock",
    "vectorstock",
    "vecteezy",
    "westend61",
)
_STOCK_DOMAINS = (
    "123rf.com",
    "500px.com",
    "500px.org",
    "adobestock.com",
    "apimages.com",
    "dissolve.com",
    "epa.eu",
    "eyeem.com",
    "fineartamerica.com",
    "ftcdn.net",  # Adobe Stock previews
    "lookphotos.com",
    "offset.com",
    "photo-ac.com",
    "pixels.com",
    "pond5.com",
    "reutersconnect.com",
    "stock.adobe.com",
    "viewbug.com",
)
_STOCK_TEXT = re.compile(
    r"\b(alamy|shutterstock|getty ?images|i ?stock ?photo|istock|depositphotos|"
    r"dreamstime|123rf|adobe ?stock|stock[- ](photo|image|picture|illustration|"
    r"vector|footage)(s|graphy)?|royalty[- ]free|watermark(ed)?)\b",
    re.IGNORECASE,
)


def is_stock_url(url: object) -> bool:
    """The picture or page sits on a stock library's site."""
    if not isinstance(url, str) or not url:
        return False
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return any(b in host for b in _STOCK_BRANDS) or any(
        host == d or host.endswith("." + d) for d in _STOCK_DOMAINS
    )


def is_stock_text(*texts: object) -> bool:
    """A caption, site name or category that says "stock photo"."""
    return any(isinstance(t, str) and _STOCK_TEXT.search(t) for t in texts)
