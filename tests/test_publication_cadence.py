import tempfile
import unittest
from unittest import mock

from brain.memory import MemoryEngine
from brain.publication_cadence import PublicationCadence
from brain.tools import ActionLevel, ToolLifecycle, ToolRegistry


class PublicationCadenceTests(unittest.TestCase):
    @mock.patch("brain.publishing_mode.PublishingMode.facebook_cadence", return_value=(1, 0.0))
    def test_successful_feed_post_uses_that_platform_daily_slot(self, _cadence):
        with tempfile.TemporaryDirectory() as root:
            memory = MemoryEngine(root=root)
            registry = ToolRegistry()
            registry.register("post_to_facebook", lambda message: {"id": "safe"}, ActionLevel.HIGH_RISK)
            lifecycle = ToolLifecycle(memory, registry=registry)
            proposed = lifecycle.propose("post_to_facebook", {"message": "hello"}, source="test")
            approved = lifecycle.approve(proposed["id"], "reviewer")
            lifecycle.execute(approved["id"])
            self.assertFalse(PublicationCadence(memory).has_slot("facebook"))
            self.assertTrue(PublicationCadence(memory).has_slot("instagram"))
