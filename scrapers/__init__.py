"""حزمة راصد الفرص (Scrapers) لجميع المنصات العربية الست."""

from scrapers.bahr_scraper import BahrScraper
from scrapers.kafiil_scraper import KafiilScraper
from scrapers.khamsat_scraper import KhamsatScraper
from scrapers.mostaql_scraper import MostaqlScraper
from scrapers.nafezly_scraper import NafezlyScraper
from scrapers.ureed_scraper import UreedScraper

SCRAPER_REGISTRY = {
    "mostaql": MostaqlScraper,
    "nafezly": NafezlyScraper,
    "kafiil": KafiilScraper,
    "khamsat": KhamsatScraper,
    "bahr": BahrScraper,
    "ureed": UreedScraper,
}

__all__ = [
    "MostaqlScraper",
    "NafezlyScraper",
    "KafiilScraper",
    "KhamsatScraper",
    "BahrScraper",
    "UreedScraper",
    "SCRAPER_REGISTRY",
]
