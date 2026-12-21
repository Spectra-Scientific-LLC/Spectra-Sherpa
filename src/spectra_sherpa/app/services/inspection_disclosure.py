"""Which recorded attribute values may leave through MCP, and as what.

Each categorical attribute is open (sent as recorded) or coded (sent as a code
derived from a key that belongs to one connection). The scientist chooses with
a tick per attribute; identity attributes and grouping columns are coded by
default. Connections made before this policy existed send no attribute values.

Readers pass every attribute value through ``Disclosure.value``. The bridge then
checks the encoded response once more for every coded value a read touched,
so a value that reached a label or an error by another path is still replaced.
"""

from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import re
import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

POLICY_SCHEMA = "sherpa-attribute-policy/1"
WITHHELD = "[withheld]"
Kind = Literal["open", "coded"]

# Words that make an attribute an identity of a sample, a physical object or a source file.
_IDENTITY_TOKENS = {
    "sample": "SMP",
    "specimen": "SPC",
    "lot": "LOT",
    "wafer": "WAF",
    "target": "TGT",
    "measurement": "MEA",
    "acquisition": "ACQ",
    "subject": "SUB",
    "patient": "PAT",
    "donor": "DON",
    "batch": "BAT",
    "barcode": "BAR",
    "serial": "SER",
    "filename": "FIL",
    "file": "FIL",
    "path": "FIL",
}
# A file word is always an identity. Other words are, alone or with one of these: lot_id, target_name.
_FILE_TOKENS = {"filename", "file", "path"}
_IDENTIFYING = {"id", "ids", "uid", "key", "name", "names", "label", "labels", "code", "barcode", "serial", "number"}
MAX_OVERRIDES = 256
_ATTRIBUTE = re.compile(r"^[^\x00-\x1f\x7f]{1,255}$")


def _tokens(name: str) -> list[str]:
    return [token for token in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", name).casefold()) if token]


def default_kind(attribute: str) -> Kind:
    """Identity attributes are coded unless the scientist opens them."""
    tokens = _tokens(attribute)
    if any(token in _FILE_TOKENS for token in tokens):
        return "coded"
    if not any(token in _IDENTITY_TOKENS for token in tokens):
        return "open"
    # measurement_step or wafer_sequence describe context; measurement_id or a bare "wafer" identify.
    return "coded" if len(tokens) == 1 or any(token in _IDENTIFYING for token in tokens) else "open"


def code_prefix(attribute: str) -> str:
    for token in _tokens(attribute):
        if token in _IDENTITY_TOKENS:
            return _IDENTITY_TOKENS[token]
    return "VAL"


def new_policy(overrides: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The stored policy of a new connection: a fresh key and the scientist's ticks."""
    checked = validate_overrides(overrides or {})
    return {"schema": POLICY_SCHEMA, "key": secrets.token_hex(32), "overrides": checked}


def validate_overrides(overrides: Mapping[str, str]) -> dict[str, Kind]:
    if not isinstance(overrides, Mapping) or len(overrides) > MAX_OVERRIDES:
        raise ValueError("Attribute choices must be a bounded mapping")
    checked: dict[str, Kind] = {}
    for name, kind in overrides.items():
        if not isinstance(name, str) or not _ATTRIBUTE.fullmatch(name) or kind not in ("open", "coded"):
            raise ValueError("Each attribute choice must be open or coded")
        # Keep every explicit tick: a grouping column is coded even where its name is not.
        checked[name] = kind
    return dict(sorted(checked.items()))


@dataclass
class AttributePolicy:
    """One connection's choices. ``key`` is None for a connection made before this policy."""

    key: bytes | None
    overrides: Mapping[str, Kind] = field(default_factory=dict)

    @classmethod
    def from_stored(cls, stored: object) -> AttributePolicy:
        if stored is None:
            return cls(None)
        if not isinstance(stored, dict) or stored.get("schema") != POLICY_SCHEMA:
            raise ValueError("Unknown attribute policy")
        key = bytes.fromhex(stored["key"])
        if len(key) != 32:
            raise ValueError("Invalid attribute policy key")
        return cls(key, validate_overrides(stored.get("overrides", {})))

    @property
    def legacy(self) -> bool:
        return self.key is None

    def kind(self, attribute: str, *, grouping: bool = False) -> Kind:
        if attribute in self.overrides:
            return self.overrides[attribute]
        return "coded" if grouping else default_kind(attribute)

    def code(self, attribute: str, value: str) -> str:
        """The same recorded value has the same code body in every attribute of one connection."""
        if self.key is None:
            raise ValueError("A connection without a policy has no codes")
        digest = hmac.new(self.key, value.encode(), hashlib.sha256).digest()
        return f"{code_prefix(attribute)}-{base64.b32encode(digest[:5]).decode()}"


@dataclass
class Disclosure:
    """Per-call release state. Every attribute value passes through ``value``."""

    policy: AttributePolicy
    # Grouping columns a read met. Their values are coded unless the scientist opened them.
    grouping: set[str] = field(default_factory=set)
    released: dict[str, str] = field(default_factory=dict)

    def value(self, attribute: str, value: object) -> object:
        if value is None or isinstance(value, bool):
            return value
        text = value if isinstance(value, str) else str(value)
        if self.policy.legacy:
            self.released.setdefault(text, WITHHELD)
            return None
        if self.policy.kind(attribute, grouping=attribute in self.grouping) == "open":
            return value
        coded = self.policy.code(attribute, text)
        self.released[text] = coded
        return coded

    def values(self, attribute: str, values: Iterable[object]) -> list[object]:
        return [self.value(attribute, value) for value in values]

    def kind(self, attribute: str) -> str:
        if self.policy.legacy:
            return "withheld"
        return self.policy.kind(attribute, grouping=attribute in self.grouping)

    def release(self, response: Any) -> Any:
        """Remove every coded value that is still present anywhere in the response.

        A string that is exactly a coded value becomes its code. Inside longer
        text, a distinctive value (three or more characters, not only digits)
        is replaced by its code. A short or all-digit value cannot be told
        apart from a count, a channel or an ordinary word, so any text that
        contains one as a separate token is withheld whole. Numbers sent as
        numbers are never changed.
        """
        if not self.released:
            return response
        distinctive = sorted((v for v in self.released if _distinctive(v)), key=len, reverse=True)
        replace = (
            re.compile("(?<![A-Za-z0-9])(" + "|".join(map(re.escape, distinctive)) + ")(?![A-Za-z0-9])")
            if distinctive
            else None
        )
        ambiguous = sorted((v for v in self.released if v and not _distinctive(v)), key=len, reverse=True)
        # A separate token: not inside a word or a decimal number such as 7.5 or 0.7.
        hidden = (
            re.compile(r"(?<![A-Za-z0-9.])(?:" + "|".join(map(re.escape, ambiguous)) + r")(?![A-Za-z0-9]|\.\d)")
            if ambiguous
            else None
        )
        withheld_keys = 0

        def text(item: str) -> str:
            if item in self.released:
                return self.released[item]
            if hidden is not None and hidden.search(item):
                return WITHHELD
            return replace.sub(lambda match: self.released[match.group(1)], item) if replace else item

        def key(item: str) -> str:
            nonlocal withheld_keys
            released = text(item)
            if released != WITHHELD:
                return released
            withheld_keys += 1
            return f"{WITHHELD} {withheld_keys}"

        def walk(item: Any) -> Any:
            if isinstance(item, str):
                return text(item)
            if isinstance(item, (list, tuple)):
                return [walk(part) for part in item]
            if isinstance(item, dict):
                return {key(name) if isinstance(name, str) else name: walk(part) for name, part in item.items()}
            return item

        return walk(response)


def _distinctive(value: str) -> bool:
    return len(value) >= 3 and not value.isdigit()


_current: contextvars.ContextVar[Disclosure | None] = contextvars.ContextVar("inspection_disclosure", default=None)


def for_identity(identity) -> Disclosure:
    import json

    stored = getattr(identity, "attribute_policy", None)
    return Disclosure(AttributePolicy.from_stored(None if stored is None else json.loads(stored)))


def current() -> Disclosure:
    """The call's disclosure. Outside an MCP call nothing identifying is released."""
    return _current.get() or Disclosure(AttributePolicy(None))


def bind(disclosure: Disclosure) -> contextvars.Token:
    return _current.set(disclosure)


def unbind(token: contextvars.Token) -> None:
    _current.reset(token)
