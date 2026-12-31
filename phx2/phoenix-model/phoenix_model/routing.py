"""Offline hybrid planning only. No transport, prompts, keys or model loading."""
from enum import Enum


class Route(Enum):
    LOCAL = "local"
    ASK = "ask_for_this_request"
    REMOTE_CANDIDATE = "remote_candidate"
    UNAVAILABLE = "unavailable"


def plan(*, local_ready: bool, shareable: bool = False,
         trusted_server_ready: bool = False, verified_free: bool = False,
         consent: bool | None = None) -> Route:
    """Call anew for each request. Unknown cost or privacy blocks offload.

    A candidate is a UI hint only. The caller must enforce consent bound
    to the exact payload and destination before any future transmission.
    """
    if local_ready is True:
        return Route.LOCAL
    if (local_ready is not False or shareable is not True
            or trusted_server_ready is not True or verified_free is not True):
        return Route.UNAVAILABLE
    if consent is None:
        return Route.ASK
    return Route.REMOTE_CANDIDATE if consent is True else Route.UNAVAILABLE
