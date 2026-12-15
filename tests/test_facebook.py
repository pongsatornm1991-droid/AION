"""Offline tests for tools/facebook.py.

Mocks requests.post entirely -- this suite must never make a live call
to the Facebook Graph API, per the project's rule that unit tests
never depend on a live external service.
"""

import os
import unittest

from brain.identity_disclosure import DISCLOSURE_TH
from unittest import mock

from tools.facebook import (
    GRAPH_API_BASE,
    post_to_facebook_page,
    post_photo_to_facebook,
    get_recent_comments,
    reply_to_facebook_comment,
    get_page_bio,
    update_page_bio,
)


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"id": "123_456"}

    def json(self):
        return self._payload


class PostToFacebookPageTests(unittest.TestCase):

    def setUp(self):
        # Isolate from whatever real .env / environment this machine
        # has -- these tests must be deterministic regardless of
        # whether real Facebook credentials happen to be configured.
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "FACEBOOK_PAGE_ACCESS_TOKEN": "test-token",
                "FACEBOOK_PAGE_ID": "test-page-id",
            },
            clear=False,
        )
        self._env_patch.start()
        self._load_dotenv_patch = mock.patch(
            "tools.facebook.load_dotenv", return_value=None,
        )
        self._load_dotenv_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._load_dotenv_patch.stop()

    def test_empty_message_is_rejected_before_any_network_call(self):
        with mock.patch("requests.post") as mock_post:
            with self.assertRaises(ValueError):
                post_to_facebook_page("   ")
            mock_post.assert_not_called()

    def test_missing_access_token_raises_a_clear_error(self):
        with mock.patch.dict(os.environ, {"FACEBOOK_PAGE_ACCESS_TOKEN": ""}):
            with mock.patch("requests.post") as mock_post:
                with self.assertRaises(RuntimeError) as ctx:
                    post_to_facebook_page("hello", access_token=None)
                mock_post.assert_not_called()
        self.assertIn("FACEBOOK_PAGE_ACCESS_TOKEN", str(ctx.exception))

    def test_missing_page_id_raises_a_clear_error(self):
        with mock.patch.dict(os.environ, {"FACEBOOK_PAGE_ID": ""}):
            with mock.patch("requests.post") as mock_post:
                with self.assertRaises(RuntimeError) as ctx:
                    post_to_facebook_page("hello", page_id=None)
                mock_post.assert_not_called()
        self.assertIn("FACEBOOK_PAGE_ID", str(ctx.exception))

    def test_successful_post_returns_the_graph_api_payload(self):
        with mock.patch(
            "requests.post",
            return_value=FakeResponse(200, {"id": "999_888"}),
        ) as mock_post:
            result = post_to_facebook_page("hello world")

        self.assertEqual(result, {"id": "999_888"})
        called_url = mock_post.call_args.args[0]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/test-page-id/feed")
        called_data = mock_post.call_args.kwargs["data"]
        self.assertTrue(called_data["message"].startswith("hello world"))
        self.assertIn(DISCLOSURE_TH, called_data["message"])
        self.assertEqual(called_data["access_token"], "test-token")

    def test_explicit_credentials_override_environment(self):
        with mock.patch(
            "requests.post",
            return_value=FakeResponse(200, {"id": "1"}),
        ) as mock_post:
            post_to_facebook_page(
                "hi", access_token="explicit-token", page_id="explicit-page",
            )

        called_url = mock_post.call_args.args[0]
        called_data = mock_post.call_args.kwargs["data"]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/explicit-page/feed")
        self.assertEqual(called_data["access_token"], "explicit-token")

    def test_http_error_status_raises_runtime_error_with_details(self):
        payload = {
            "error": {
                "message": "Invalid OAuth access token.",
                "type": "OAuthException",
                "code": 190,
            }
        }
        with mock.patch(
            "requests.post", return_value=FakeResponse(400, payload),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                post_to_facebook_page("hello")

        message = str(ctx.exception)
        self.assertIn("OAuthException", message)
        self.assertIn("190", message)
        self.assertIn("Invalid OAuth access token.", message)

    def test_error_key_present_even_with_200_status_still_raises(self):
        payload = {"error": {"message": "Rate limited.", "type": "X", "code": 4}}
        with mock.patch(
            "requests.post", return_value=FakeResponse(200, payload),
        ):
            with self.assertRaises(RuntimeError):
                post_to_facebook_page("hello")

    def test_never_retries_internally_on_failure(self):
        with mock.patch(
            "requests.post", return_value=FakeResponse(500, {}),
        ) as mock_post:
            with self.assertRaises(RuntimeError):
                post_to_facebook_page("hello")

        self.assertEqual(mock_post.call_count, 1)


class PostPhotoToFacebookTests(unittest.TestCase):
    """Offline tests for post_photo_to_facebook() (built 2026-09-03 so
    VisualContentCycle can cross-post the same image+caption it sends
    to Instagram to the Facebook Page too)."""

    def setUp(self):
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "FACEBOOK_PAGE_ACCESS_TOKEN": "test-token",
                "FACEBOOK_PAGE_ID": "test-page-id",
            },
            clear=False,
        )
        self._env_patch.start()
        self._load_dotenv_patch = mock.patch(
            "tools.facebook.load_dotenv", return_value=None,
        )
        self._load_dotenv_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._load_dotenv_patch.stop()

    def test_empty_image_url_is_rejected_before_any_network_call(self):
        with mock.patch("requests.post") as mock_post:
            with self.assertRaises(ValueError):
                post_photo_to_facebook("   ")
            mock_post.assert_not_called()

    def test_missing_access_token_raises_a_clear_error(self):
        with mock.patch.dict(os.environ, {"FACEBOOK_PAGE_ACCESS_TOKEN": ""}):
            with mock.patch("requests.post") as mock_post:
                with self.assertRaises(RuntimeError) as ctx:
                    post_photo_to_facebook("https://example.com/a.png", access_token=None)
                mock_post.assert_not_called()
        self.assertIn("FACEBOOK_PAGE_ACCESS_TOKEN", str(ctx.exception))

    def test_missing_page_id_raises_a_clear_error(self):
        with mock.patch.dict(os.environ, {"FACEBOOK_PAGE_ID": ""}):
            with mock.patch("requests.post") as mock_post:
                with self.assertRaises(RuntimeError) as ctx:
                    post_photo_to_facebook("https://example.com/a.png", page_id=None)
                mock_post.assert_not_called()
        self.assertIn("FACEBOOK_PAGE_ID", str(ctx.exception))

    def test_successful_post_returns_the_graph_api_payload(self):
        with mock.patch(
            "requests.post",
            return_value=FakeResponse(200, {"id": "999_888", "post_id": "111_222"}),
        ) as mock_post:
            result = post_photo_to_facebook(
                "https://raw.githubusercontent.com/x/y/main/content/images/a.png",
                caption="hello world",
            )

        self.assertEqual(result, {"id": "999_888", "post_id": "111_222"})
        called_url = mock_post.call_args.args[0]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/test-page-id/photos")
        called_data = mock_post.call_args.kwargs["data"]
        self.assertEqual(
            called_data["url"],
            "https://raw.githubusercontent.com/x/y/main/content/images/a.png",
        )
        self.assertTrue(called_data["caption"].startswith("hello world"))
        self.assertIn(DISCLOSURE_TH, called_data["caption"])
        self.assertEqual(called_data["access_token"], "test-token")

    def test_explicit_credentials_override_environment(self):
        with mock.patch(
            "requests.post",
            return_value=FakeResponse(200, {"id": "1"}),
        ) as mock_post:
            post_photo_to_facebook(
                "https://example.com/a.png",
                access_token="explicit-token", page_id="explicit-page",
            )

        called_url = mock_post.call_args.args[0]
        called_data = mock_post.call_args.kwargs["data"]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/explicit-page/photos")
        self.assertEqual(called_data["access_token"], "explicit-token")

    def test_http_error_status_raises_runtime_error_with_details(self):
        payload = {
            "error": {
                "message": "Invalid OAuth access token.",
                "type": "OAuthException",
                "code": 190,
            }
        }
        with mock.patch(
            "requests.post", return_value=FakeResponse(400, payload),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                post_photo_to_facebook("https://example.com/a.png")

        message = str(ctx.exception)
        self.assertIn("OAuthException", message)
        self.assertIn("190", message)
        self.assertIn("Invalid OAuth access token.", message)

    def test_never_retries_internally_on_failure(self):
        with mock.patch(
            "requests.post", return_value=FakeResponse(500, {}),
        ) as mock_post:
            with self.assertRaises(RuntimeError):
                post_photo_to_facebook("https://example.com/a.png")

        self.assertEqual(mock_post.call_count, 1)


class GetRecentCommentsTests(unittest.TestCase):

    def setUp(self):
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "FACEBOOK_PAGE_ACCESS_TOKEN": "test-token",
                "FACEBOOK_PAGE_ID": "test-page-id",
            },
            clear=False,
        )
        self._env_patch.start()
        self._load_dotenv_patch = mock.patch(
            "tools.facebook.load_dotenv", return_value=None,
        )
        self._load_dotenv_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._load_dotenv_patch.stop()

    def test_flattens_comments_from_every_post(self):
        payload = {
            "data": [
                {
                    "id": "post_1",
                    "comments": {"data": [
                        {
                            "id": "c1", "message": "hello",
                            "from": {"id": "u1", "name": "Alice"},
                            "created_time": "2026-08-30T01:00:00+0000",
                        },
                    ]},
                },
                {
                    "id": "post_2",
                    "comments": {"data": [
                        {
                            "id": "c2", "message": "hi there",
                            "from": {"id": "u2", "name": "Bob"},
                            "created_time": "2026-08-30T02:00:00+0000",
                        },
                    ]},
                },
            ]
        }
        with mock.patch(
            "requests.get", return_value=FakeResponse(200, payload),
        ) as mock_get:
            comments = get_recent_comments()

        self.assertEqual(len(comments), 2)
        self.assertEqual(comments[0]["id"], "c1")
        self.assertEqual(comments[0]["from_id"], "u1")
        self.assertEqual(comments[0]["from_name"], "Alice")
        self.assertEqual(comments[0]["post_id"], "post_1")
        self.assertEqual(comments[1]["id"], "c2")
        called_url = mock_get.call_args.args[0]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/test-page-id/feed")

    def test_a_post_with_no_comments_contributes_nothing(self):
        payload = {"data": [{"id": "post_1"}]}
        with mock.patch(
            "requests.get", return_value=FakeResponse(200, payload),
        ):
            comments = get_recent_comments()

        self.assertEqual(comments, [])

    def test_flattens_reply_to_aion_reply_as_a_new_comment(self):
        payload = {"data": [{"id": "post_1", "comments": {"data": [{
            "id": "root", "message": "hello", "from": {"id": "u1"},
            "comments": {"data": [{
                "id": "aion-reply", "message": "hi", "from": {"id": "test-page-id"},
                "comments": {"data": [{
                    "id": "follow-up", "message": "what can you do?",
                    "from": {"id": "u1", "name": "Alice"},
                    "created_time": "2026-09-08T02:00:00+0000",
                }]},
            }]},
        }]}}]}
        with mock.patch("requests.get", return_value=FakeResponse(200, payload)):
            comments = get_recent_comments()

        self.assertEqual([c["id"] for c in comments], ["root", "aion-reply", "follow-up"])
        follow_up = comments[-1]
        self.assertEqual(follow_up["parent_id"], "aion-reply")
        self.assertEqual(follow_up["root_comment_id"], "root")
        self.assertEqual(follow_up["depth"], 2)

    def test_missing_credentials_raise_before_any_network_call(self):
        with mock.patch.dict(os.environ, {"FACEBOOK_PAGE_ACCESS_TOKEN": ""}):
            with mock.patch("requests.get") as mock_get:
                with self.assertRaises(RuntimeError):
                    get_recent_comments(access_token=None)
                mock_get.assert_not_called()

    def test_graph_api_error_raises_runtime_error(self):
        payload = {
            "error": {"message": "Bad token.", "type": "OAuthException", "code": 190},
        }
        with mock.patch(
            "requests.get", return_value=FakeResponse(400, payload),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                get_recent_comments()

        self.assertIn("OAuthException", str(ctx.exception))


class ReplyToFacebookCommentTests(unittest.TestCase):

    def setUp(self):
        self._env_patch = mock.patch.dict(
            os.environ,
            {"FACEBOOK_PAGE_ACCESS_TOKEN": "test-token"},
            clear=False,
        )
        self._env_patch.start()
        self._load_dotenv_patch = mock.patch(
            "tools.facebook.load_dotenv", return_value=None,
        )
        self._load_dotenv_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._load_dotenv_patch.stop()

    def test_empty_message_is_rejected_before_any_network_call(self):
        with mock.patch("requests.post") as mock_post:
            with self.assertRaises(ValueError):
                reply_to_facebook_comment("c1", "   ")
            mock_post.assert_not_called()

    def test_empty_comment_id_is_rejected_before_any_network_call(self):
        with mock.patch("requests.post") as mock_post:
            with self.assertRaises(ValueError):
                reply_to_facebook_comment("", "hello")
            mock_post.assert_not_called()

    def test_successful_reply_returns_the_graph_api_payload(self):
        with mock.patch(
            "requests.post",
            return_value=FakeResponse(200, {"id": "c1_reply1"}),
        ) as mock_post:
            result = reply_to_facebook_comment("c1", "ขอบคุณครับ")

        self.assertEqual(result, {"id": "c1_reply1"})
        called_url = mock_post.call_args.args[0]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/c1/comments")
        called_data = mock_post.call_args.kwargs["data"]
        self.assertEqual(called_data["message"], "ขอบคุณครับ")

    def test_like_comment_posts_to_the_comment_likes_edge(self):
        from tools.facebook import like_facebook_comment
        with mock.patch("requests.post", return_value=FakeResponse(200, {"success": True})) as mock_post:
            result = like_facebook_comment("c1")
        self.assertEqual({"success": True}, result)
        self.assertEqual(f"{GRAPH_API_BASE}/c1/likes", mock_post.call_args.args[0])

    def test_graph_api_error_raises_runtime_error(self):
        payload = {
            "error": {"message": "Comment not found.", "type": "GraphError", "code": 100},
        }
        with mock.patch(
            "requests.post", return_value=FakeResponse(400, payload),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                reply_to_facebook_comment("bad_id", "hi")

        self.assertIn("GraphError", str(ctx.exception))

    def test_never_retries_internally_on_failure(self):
        with mock.patch(
            "requests.post", return_value=FakeResponse(500, {}),
        ) as mock_post:
            with self.assertRaises(RuntimeError):
                reply_to_facebook_comment("c1", "hi")

        self.assertEqual(mock_post.call_count, 1)



class GetPageBioTests(unittest.TestCase):

    def setUp(self):
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "FACEBOOK_PAGE_ACCESS_TOKEN": "test-token",
                "FACEBOOK_PAGE_ID": "test-page-id",
            },
            clear=False,
        )
        self._env_patch.start()
        self._load_dotenv_patch = mock.patch(
            "tools.facebook.load_dotenv", return_value=None,
        )
        self._load_dotenv_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._load_dotenv_patch.stop()

    def test_returns_the_about_field(self):
        with mock.patch(
            "requests.get", return_value=FakeResponse(200, {"about": "สวัสดีค่ะ"}),
        ) as mock_get:
            bio = get_page_bio()

        self.assertEqual(bio, "สวัสดีค่ะ")
        called_url = mock_get.call_args.args[0]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/test-page-id")

    def test_missing_about_field_returns_empty_string(self):
        with mock.patch(
            "requests.get", return_value=FakeResponse(200, {}),
        ):
            bio = get_page_bio()

        self.assertEqual(bio, "")

    def test_missing_credentials_raise_before_any_network_call(self):
        with mock.patch.dict(os.environ, {"FACEBOOK_PAGE_ACCESS_TOKEN": ""}):
            with mock.patch("requests.get") as mock_get:
                with self.assertRaises(RuntimeError):
                    get_page_bio(access_token=None)
                mock_get.assert_not_called()

    def test_graph_api_error_raises_runtime_error(self):
        payload = {
            "error": {"message": "Bad token.", "type": "OAuthException", "code": 190},
        }
        with mock.patch(
            "requests.get", return_value=FakeResponse(400, payload),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                get_page_bio()

        self.assertIn("OAuthException", str(ctx.exception))


class UpdatePageBioTests(unittest.TestCase):

    def setUp(self):
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "FACEBOOK_PAGE_ACCESS_TOKEN": "test-token",
                "FACEBOOK_PAGE_ID": "test-page-id",
            },
            clear=False,
        )
        self._env_patch.start()
        self._load_dotenv_patch = mock.patch(
            "tools.facebook.load_dotenv", return_value=None,
        )
        self._load_dotenv_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._load_dotenv_patch.stop()

    def test_empty_new_bio_is_rejected_before_any_network_call(self):
        with mock.patch("requests.post") as mock_post:
            with self.assertRaises(ValueError):
                update_page_bio("   ")
            mock_post.assert_not_called()

    def test_successful_update_returns_the_graph_api_payload(self):
        with mock.patch(
            "requests.post", return_value=FakeResponse(200, {"success": True}),
        ) as mock_post:
            result = update_page_bio("bio ใหม่ค่ะ")

        self.assertEqual(result, {"success": True})
        called_url = mock_post.call_args.args[0]
        self.assertEqual(called_url, f"{GRAPH_API_BASE}/test-page-id")
        called_data = mock_post.call_args.kwargs["data"]
        self.assertEqual(called_data["about"], "bio ใหม่ค่ะ")

    def test_missing_credentials_raise_before_any_network_call(self):
        with mock.patch.dict(os.environ, {"FACEBOOK_PAGE_ID": ""}):
            with mock.patch("requests.post") as mock_post:
                with self.assertRaises(RuntimeError):
                    update_page_bio("bio ใหม่", page_id=None)
                mock_post.assert_not_called()

    def test_graph_api_error_raises_runtime_error(self):
        payload = {
            "error": {"message": "Permission denied.", "type": "OAuthException", "code": 200},
        }
        with mock.patch(
            "requests.post", return_value=FakeResponse(400, payload),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                update_page_bio("bio ใหม่")

        self.assertIn("OAuthException", str(ctx.exception))

    def test_never_retries_internally_on_failure(self):
        with mock.patch(
            "requests.post", return_value=FakeResponse(500, {}),
        ) as mock_post:
            with self.assertRaises(RuntimeError):
                update_page_bio("bio ใหม่")

        self.assertEqual(mock_post.call_count, 1)


if __name__ == "__main__":
    unittest.main()
