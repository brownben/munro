import functools
from collections.abc import Callable
from typing import Any
from unittest.mock import ANY, MagicMock, patch

import httpx2

from ...database import Competitors, Events, Results
from .helpers import TestCaseWithDatabase
from .sample_data import sample_csv_file


class TestUploadFile(TestCaseWithDatabase):
    def test_invalid_request(self) -> None:
        response = self.client.post("/upload/file", json={"upload_key": "12345"})

        self.assertEqual(response.status_code, 422)

    def test_missing_event(self) -> None:
        response = self.client.post(
            "/upload/file",
            json={
                "event_id": "TestMissing",
                "upload_key": "12345",
                "file": "",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Problem uploading results - Event doesn't exist"},
        )

    def test_incorrect_upload_key(self) -> None:
        response = self.client.post(
            "/upload/file",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "12345",
                "file": "",
            },
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json(),
            {"detail": "Permission Denied - Upload key incorrect"},
        )

    def test_existing_no_override(self) -> None:
        response = self.client.post(
            "/upload/file",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "file": sample_csv_file,
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json(),
            {
                "detail": "Results already exist for this event and overwrite was not enabled"
            },
        )

    def test_raises_import_exceptions(self) -> None:
        response = self.client.post(
            "/upload/file",
            json={
                "event_id": "TestEvent-2022-02-03",
                "upload_key": "UploadKeyKeepSecret",
                "file": " ",
            },
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json(), {"detail": "Expected file to have at least 1 row"}
        )

    async def test_override_deletes_existing_results(self) -> None:
        self.maxDiff = None

        results_for_event = list(await Results.get_by_event("TestEvent-2021-12-12"))
        self.assertNotEqual(len(results_for_event), 0)

        self.client.post(
            "/upload/file",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "file": sample_csv_file,
                "overwrite": True,
                "results_links": {"Winsplits": "https://example.com/"},
            },
        )

        results_for_event = list(await Results.get_by_event("TestEvent-2021-12-12"))
        self.assertEqual(
            [result.model_dump() for result in results_for_event],
            [
                {
                    "time": 894,
                    "course": "Long",
                    "incomplete": False,
                    "file_points": 0,
                    "event": "TestEvent-2021-12-12",
                    "type": "",
                    "visible": True,
                    "competitor": ANY,
                    "id": ANY,
                    "position": 0,
                    "points": 0,
                },
                {
                    "time": 906,
                    "course": "Long",
                    "incomplete": False,
                    "file_points": 0,
                    "event": "TestEvent-2021-12-12",
                    "type": "",
                    "visible": True,
                    "competitor": ANY,
                    "id": ANY,
                    "position": 0,
                    "points": 0,
                },
                {
                    "time": 1081,
                    "course": "Long",
                    "incomplete": False,
                    "file_points": 0,
                    "event": "TestEvent-2021-12-12",
                    "type": "",
                    "visible": True,
                    "competitor": ANY,
                    "id": ANY,
                    "position": 0,
                    "points": 0,
                },
            ],
        )


class TestUploadResult(TestCaseWithDatabase):
    def test_event_missing(self) -> None:
        response = self.client.post(
            "/upload/result",
            json={
                "event": "unknown",
                "name": "Bon Jovie",
                "age_class": "M55",
                "time": "53:21",
                "course": "Long",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Problem uploading result - Event doesn't exist"},
        )

    def test_event_disallows_self_upload(self) -> None:
        response = self.client.post(
            "/upload/result",
            json={
                "event": "TestEvent-2021-12-12",
                "name": "Bon Jovie",
                "age_class": "M55",
                "time": "53:21",
                "course": "Long",
            },
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json(), {"detail": "Event doesn't accept user submitted results"}
        )

    async def test_result_created_competitor_exists(self) -> None:
        expected_competitor = await Competitors.get_by_name_and_pool(
            "Sophie Glider", "Edinburgh Summer 2021"
        )
        assert expected_competitor is not None

        results = list(await Results.get_by_event("TestEvent-2022-02-03"))
        self.assertEqual(len(results), 0)

        response = self.client.post(
            "/upload/result",
            json={
                "event": "TestEvent-2022-02-03",
                "name": "Sophie Glider",
                "age_class": "W21",
                "time": "11:52",
                "course": "Long",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"detail": "Result created for `Sophie Glider`"}
        )

        result = next(await Results.get_by_event("TestEvent-2022-02-03"))
        self.assertEqual(result.time, 712)
        self.assertEqual(result.incomplete, False)
        self.assertEqual(result.course, "Long")
        self.assertEqual(result.type, "user-upload")

    async def test_result_created_new_competitor(self) -> None:
        new_competitor = await Competitors.get_by_name_and_pool(
            "Tom Bond", "Edinburgh Summer 2021"
        )
        self.assertEqual(new_competitor, None)

        response = self.client.post(
            "/upload/result",
            json={
                "event": "TestEvent-2022-02-03",
                "name": "Tom Bond",
                "age_class": "M21",
                "time": "13:52",
                "course": "Long",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"detail": "Result created for `Tom Bond`"})

        new_competitor = await Competitors.get_by_name_and_pool(
            "Tom Bond", "Edinburgh Summer 2021"
        )
        assert new_competitor is not None
        self.assertEqual(new_competitor.name, "Tom Bond")
        self.assertEqual(new_competitor.competitor_pool, "Edinburgh Summer 2021")
        self.assertEqual(new_competitor.age_class, "M21")

        new_result = next(await Results.get_by_event("TestEvent-2022-02-03"))
        self.assertEqual(new_result.time, 832)
        self.assertEqual(new_result.incomplete, False)
        self.assertEqual(new_result.course, "Long")
        self.assertEqual(new_result.type, "user-upload")


def mock_http_get(
    url: str,
    response: httpx2.Response | None = None,
    side_effect: Exception | None = None,
) -> Callable[[Callable[[Any, MagicMock], None]], Callable[[Any], None]]:
    """
    Route requests made by httpx2.AsyncClient to a mock handler, which is
    passed to the decorated test
    """

    def _handler(request: httpx2.Request) -> httpx2.Response:
        assert request.method == "GET"
        assert str(request.url) == url
        if side_effect is not None:
            raise side_effect
        assert response is not None
        return response

    def decorator(
        test: Callable[[Any, MagicMock], None],
    ) -> Callable[[Any], None]:
        @functools.wraps(test)
        def wrapper(self: Any) -> None:
            handler = MagicMock(side_effect=_handler)
            real_client = httpx2.AsyncClient
            with patch(
                "httpx2.AsyncClient",
                side_effect=lambda **kwargs: real_client(
                    transport=httpx2.MockTransport(handler), **kwargs
                ),
            ):
                test(self, handler)

        return wrapper

    return decorator


class TestUploadURL(TestCaseWithDatabase):
    @mock_http_get("https://example.com/results", response=httpx2.Response(500))
    def test_problem_fetching_result(self, mock_requests_get: MagicMock) -> None:
        response = self.client.post(
            "/upload/url",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "url": "https://example.com/results",
                "overwrite": True,
                "results_links": {"Winsplits": "https://example.com/"},
            },
        )

        self.assertTrue(mock_requests_get.called)
        self.assertEqual(
            response.json(), {"detail": "Problem fetching results from URL"}
        )
        self.assertEqual(response.status_code, 500)

    @mock_http_get("https://example.com/results", side_effect=httpx2.InvalidURL(""))
    def test_problem_invalid_url(self, mock_requests_get: MagicMock) -> None:
        response = self.client.post(
            "/upload/url",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "url": "https://example.com/results",
                "overwrite": True,
                "results_links": {"Winsplits": "https://example.com/"},
            },
        )

        self.assertTrue(mock_requests_get.called)
        self.assertEqual(response.json(), {"detail": "Invalid URL"})
        self.assertEqual(response.status_code, 400)

    @mock_http_get("https://example.com/results", side_effect=httpx2.HTTPError(""))
    def test_request_problem(self, mock_requests_get: MagicMock) -> None:
        response = self.client.post(
            "/upload/url",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "url": "https://example.com/results",
                "overwrite": True,
                "results_links": {"Winsplits": "https://example.com/"},
            },
        )

        self.assertTrue(mock_requests_get.called)
        self.assertEqual(
            response.json(), {"detail": "Problem fetching results from URL"}
        )
        self.assertEqual(response.status_code, 500)

    @mock_http_get(
        "https://example.com/results",
        response=httpx2.Response(200, text="<h2>Heading</h2>"),
    )
    def test_problem_processing_file(self, mock_requests_get: MagicMock) -> None:
        response = self.client.post(
            "/upload/url",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "url": "https://example.com/results",
                "overwrite": True,
                "results_links": {"Winsplits": "https://example.com/"},
            },
        )

        self.assertTrue(mock_requests_get.called)
        self.assertEqual(response.status_code, 500)


class TestUploadLinks(TestCaseWithDatabase):
    def test_no_results_uploaded_with_file_still_blocked(self) -> None:
        response = self.client.post(
            "/upload/file",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "file": "some content",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json(),
            {
                "detail": "Results already exist for this event and overwrite was not enabled"
            },
        )

    def test_updates_links_when_no_file_provided(self) -> None:
        response = self.client.post(
            "/upload/file",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "file": "",
                "results_links": {
                    "Routegadget": "https://example.com/rg",
                    "Winsplits": "https://example.com/ws",
                },
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"detail": "Results links updated"})

    async def test_updates_results_links_without_changing_results(self) -> None:
        results_before = list(await Results.get_by_event("TestEvent-2021-12-12"))
        self.assertNotEqual(len(results_before), 0)

        self.client.post(
            "/upload/file",
            json={
                "event_id": "TestEvent-2021-12-12",
                "upload_key": "UploadKeyKeepSecret",
                "file": "",
                "results_links": {
                    "Routegadget": "https://example.com/rg",
                    "Winsplits": "https://example.com/ws",
                },
            },
        )

        event = await Events.get_by_id("TestEvent-2021-12-12")
        assert event is not None
        self.assertEqual(
            {k: str(v) for k, v in event.results_links.items()},
            {
                "Routegadget": "https://example.com/rg",
                "Winsplits": "https://example.com/ws",
            },
        )

        results_after = list(await Results.get_by_event("TestEvent-2021-12-12"))
        self.assertEqual(len(results_before), len(results_after))
