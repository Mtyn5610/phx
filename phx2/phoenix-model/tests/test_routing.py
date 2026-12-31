import unittest
from itertools import product
from phoenix_model.routing import Route, plan


class RoutingTests(unittest.TestCase):
    def test_prefer_local(self):
        self.assertIs(plan(local_ready=True, shareable=True, trusted_server_ready=True,
                           verified_free=True, consent=True), Route.LOCAL)

    def test_missing_requirements_block_remote(self):
        for flags in product((False, True, None, 1, "yes"), repeat=3):
            if all(x is True for x in flags):
                continue
            self.assertIs(plan(local_ready=False, shareable=flags[0],
                               trusted_server_ready=flags[1], verified_free=flags[2],
                               consent=True), Route.UNAVAILABLE)

    def test_consent_is_never_remembered(self):
        eligible = dict(local_ready=False, shareable=True, trusted_server_ready=True,
                        verified_free=True)
        self.assertIs(plan(**eligible, consent=True), Route.REMOTE_CANDIDATE)
        self.assertIs(plan(**eligible), Route.ASK)
        for value in (False, 1, "yes"):
            self.assertIs(plan(**eligible, consent=value), Route.UNAVAILABLE)
        self.assertIs(plan(local_ready=False), Route.UNAVAILABLE)
