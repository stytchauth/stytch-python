#!/usr/bin/env python3

from __future__ import annotations

import asyncio
import unittest
from unittest import mock

from stytch.consumer.api.users import Users
from stytch.core.api_base import ApiBase
from stytch.core.http.client import AsyncClient, SyncClient
from stytch.core.http.paths import validate_url

BASE = "https://test.stytch.com/v1/users/"

REJECTED = [
    "../x",
    "..",
    ".",
    "a/../b",
    "a/./b",
    "%2e%2e",
    "%2E%2E",
    "%2e",
    "%252e%252e",
    "%25%32%65%25%32%65",
    "a%2Fb",
    "a%252Fb",
    "a%5Cb",
    "a%3Fb",
    "a%23b",
    "a\\b",
    "a#b",
    "%25252525252e",
]

ALLOWED = [
    "user-test-123",
    "organization-test-07971b06-ac8b-4cdb-9c15-63b17e653931",
    "a.b",
    "..a",
    "a%20b",
    "a%2Bb",
    "a%40b.com",
]


class TestValidateUrl(unittest.TestCase):
    def test_rejects_malformed_paths(self) -> None:
        for value in REJECTED:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_url(BASE + value)

    def test_allows_normal_paths(self) -> None:
        for value in ALLOWED:
            with self.subTest(value=value):
                validate_url(BASE + value)

    def test_ignores_query_string(self) -> None:
        validate_url(BASE + "user-test-123?a=..&b=%2F")


class TestApiBase(unittest.TestCase):
    def test_url_for_rejects_dot_segments(self) -> None:
        api_base = ApiBase("https://test.stytch.com/")
        for value in ["..", ".", "../x", "%2e%2e"]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    api_base.url_for("/v1/users/{user_id}", {"user_id": value})

    def test_url_for_allows_normal_ids(self) -> None:
        api_base = ApiBase("https://test.stytch.com/")
        self.assertEqual(
            api_base.url_for("/v1/users/{user_id}", {"user_id": "a.b+c@d"}),
            "https://test.stytch.com/v1/users/a.b%2Bc%40d",
        )


class TestEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.sync_session = mock.MagicMock()
        self.async_session = mock.MagicMock()
        self.users = Users(
            ApiBase("https://test.stytch.com/"),
            SyncClient("project-test-123", "secret", session=self.sync_session),
            AsyncClient("project-test-123", "secret", session=self.async_session),
        )

    def test_sync_endpoints_send_nothing_for_malformed_ids(self) -> None:
        for value in ["..", ".", "../x", "%2e%2e"]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.users.get(user_id=value)
                with self.assertRaises(ValueError):
                    self.users.delete(user_id=value)
        self.sync_session.assert_not_called()
        self.assertEqual(self.sync_session.method_calls, [])

    def test_async_endpoints_send_nothing_for_malformed_ids(self) -> None:
        async def run() -> None:
            for value in ["..", ".", "../x", "%2e%2e"]:
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        await self.users.get_async(user_id=value)
                    with self.assertRaises(ValueError):
                        await self.users.delete_async(user_id=value)

        asyncio.run(run())
        self.assertEqual(self.async_session.method_calls, [])

    def test_sync_client_rejects_malformed_url(self) -> None:
        client = SyncClient("project-test-123", "secret", session=self.sync_session)
        url = "https://test.stytch.com/v1/users/.."
        with self.assertRaises(ValueError):
            client.get(url, None)
        with self.assertRaises(ValueError):
            client.post(url, {})
        with self.assertRaises(ValueError):
            client.post_form(url, {})
        with self.assertRaises(ValueError):
            client.put(url, {})
        with self.assertRaises(ValueError):
            client.delete(url)
        self.assertEqual(self.sync_session.method_calls, [])

    def test_async_client_rejects_malformed_url(self) -> None:
        client = AsyncClient("project-test-123", "secret", session=self.async_session)
        url = "https://test.stytch.com/v1/users/.."

        async def run() -> None:
            with self.assertRaises(ValueError):
                await client.get(url, None)
            with self.assertRaises(ValueError):
                await client.post(url, {})
            with self.assertRaises(ValueError):
                await client.post_form(url, {})
            with self.assertRaises(ValueError):
                await client.put(url, {})
            with self.assertRaises(ValueError):
                await client.delete(url)

        asyncio.run(run())
        self.assertEqual(self.async_session.method_calls, [])

    def test_sync_endpoint_sends_normal_id(self) -> None:
        self.sync_session.get.return_value.json.return_value = {}
        self.sync_session.get.return_value.status_code = 404
        try:
            self.users.get(user_id="user-test-123")
        except Exception:
            pass
        self.sync_session.get.assert_called_once()
        self.assertEqual(
            self.sync_session.get.call_args.args[0],
            "https://test.stytch.com/v1/users/user-test-123",
        )
