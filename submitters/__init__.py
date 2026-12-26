"""حزمة التقديم الذكي الآمن عبر Playwright لجميع المنصات العربية الست."""

from submitters.bahr_submitter import BahrSubmitter
from submitters.kafiil_submitter import KafiilSubmitter
from submitters.khamsat_submitter import KhamsatSubmitter
from submitters.mostaql_submitter import MostaqlSubmitter
from submitters.nafezly_submitter import NafezlySubmitter
from submitters.ureed_submitter import UreedSubmitter

SUBMITTER_REGISTRY = {
    "mostaql": MostaqlSubmitter,
    "nafezly": NafezlySubmitter,
    "kafiil": KafiilSubmitter,
    "khamsat": KhamsatSubmitter,
    "bahr": BahrSubmitter,
    "ureed": UreedSubmitter,
}

__all__ = [
    "MostaqlSubmitter",
    "NafezlySubmitter",
    "KafiilSubmitter",
    "KhamsatSubmitter",
    "BahrSubmitter",
    "UreedSubmitter",
    "SUBMITTER_REGISTRY",
]
