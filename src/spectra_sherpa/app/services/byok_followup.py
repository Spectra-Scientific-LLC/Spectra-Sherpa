"""One short, process-local follow-up for the interactive OSS BYOK chat."""

from collections import OrderedDict
from hashlib import sha256
from time import monotonic
from uuid import uuid4

from spectra_sherpa.app.services.chat_providers.base import ChatEndpointConfig

_turns: OrderedDict[str, tuple[float, tuple, tuple[str, str]]] = OrderedDict()
TTL_SECONDS = 900
MAX_CHARS = 600


def scope(owner: int, project: int, config: ChatEndpointConfig, evidence: str) -> tuple:
    # Bind to the exact destination, grant context and currently shareable evidence.
    return owner, project, sha256(repr(config).encode()).digest(), sha256(evidence.encode()).digest()


def remember(identity: tuple, question: str, answer: str) -> str:
    now = monotonic()
    while _turns and (len(_turns) >= 32 or next(iter(_turns.values()))[0] <= now):
        _turns.popitem(last=False)
    token = uuid4().hex
    _turns[token] = (now + TTL_SECONDS, identity, (question[:MAX_CHARS], answer[:MAX_CHARS]))
    return token


def recall(token: str, identity: tuple) -> tuple[str, str] | None:
    item = _turns.pop(token, None)
    if item and item[0] > monotonic() and item[1] == identity:
        return item[2]
    return None
