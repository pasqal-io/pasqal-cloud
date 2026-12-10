import contextlib
import gzip
import json
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

import pytest
import requests
import requests_mock
from pasqal_cloud import (
    Auth0Conf,
    config,
    Endpoints,
    RebatchFilters,
)
from pasqal_cloud._version import __version__ as sdk_version
from pasqal_cloud.authentication import (
    LoginRequiredError,
    PasswordGrantTokenProvider,
    TokenProvider,
    TokenProviderError,
)
from pasqal_cloud.endpoints import (
    _AUTH0_CONFIG,
    _PASQAL_ENDPOINTS,
    KSA_CORE_API_URL,
    TokenProviderConf,
)
from pasqal_cloud.http_client import HTTPClient
from pasqal_cloud.ovh import OvhClient
from pasqal_cloud.pasqal_cloud_client import PasqalCloudClient

from tests.test_doubles.authentication import (
    FakeAuth0AuthenticationFailure,
    FakeAuth0AuthenticationSuccess,
)


class TestSDKCommonAttributes:
    project_id = "random_project_id"
    username = "random_username"
    password = "random_password"
    new_core_endpoint = "random_endpoint"
    no_username = ""
    no_password = ""


@patch(
    "pasqal_cloud.http_client.PasswordGrantTokenProvider",
    FakeAuth0AuthenticationSuccess,
)
class TestAuthSuccess(TestSDKCommonAttributes):
    @patch("pasqal_cloud.http_client.getpass")
    def test_module_getpass_success(self, getpass):
        getpass.return_value = self.password
        PasqalCloudClient(project_id=self.project_id, username=self.username)
        getpass.assert_called_once()

    def test_authentication_success(self):
        PasqalCloudClient(
            project_id=self.project_id, username=self.username, password=self.password
        )

    def test_good_token_provider(self):
        PasqalCloudClient(
            project_id=self.project_id,
            token_provider=FakeAuth0AuthenticationSuccess("username", "password", None),
        )

    def test_get_token_good_token_provider(self):
        sdk = PasqalCloudClient(
            project_id=self.project_id,
            token_provider=FakeAuth0AuthenticationSuccess("username", "password", None),
        )
        assert sdk.user_token() == "some_token"

    def test_custom_token_provider(self):
        """Test that the custom provider suggested in the readme is working"""

        class CustomTokenProvider(TokenProvider):
            def get_token(self):
                return "your-token"  # Replace this value with your token

        PasqalCloudClient(token_provider=CustomTokenProvider(), project_id="project_id")

    def test_get_token_custom_token_provider(self):
        """Test that the custom provider suggested in the readme is working"""

        CUSTOM_TOKEN = "your-custom-token"

        class CustomTokenProvider(TokenProvider):
            def get_token(self):
                return CUSTOM_TOKEN

        sdk = PasqalCloudClient(
            token_provider=CustomTokenProvider(), project_id="project_id"
        )
        assert sdk.user_token() == CUSTOM_TOKEN

    @pytest.mark.filterwarnings("ignore:Argument .* is deprecated:FutureWarning")
    def test_correct_endpoints(self):
        sdk = PasqalCloudClient(
            project_id=self.project_id,
            username=self.username,
            password=self.password,
            endpoints=Endpoints(core=self.new_core_endpoint),
        )
        assert sdk._client.endpoints.core == self.new_core_endpoint

    @pytest.mark.filterwarnings("ignore:Argument .* is deprecated:FutureWarning")
    def test_correct_new_auth0(self):
        new_auth0 = Auth0Conf(domain="new_domain")
        PasqalCloudClient(
            project_id=self.project_id,
            username=self.username,
            password=self.password,
            auth0=new_auth0,
        )

    def test_module_no_project_id(self):
        sdk = PasqalCloudClient(username=self.username, password=self.password)
        with pytest.raises(
            ValueError,
            match="You need to set a project_id",
        ):
            sdk.create_batch("", [])


@patch(
    "pasqal_cloud.http_client.PasswordGrantTokenProvider",
    FakeAuth0AuthenticationFailure,
)
class TestAuthFailure(TestSDKCommonAttributes):
    @patch("pasqal_cloud.http_client.getpass")
    def test_module_getpass_bad_password(self, getpass):
        getpass.return_value = self.password

        with pytest.raises(TokenProviderError):
            PasqalCloudClient(project_id=self.project_id, username=self.username)

        getpass.assert_called_once()

    def test_module_bad_password(self):
        with pytest.raises(TokenProviderError):
            PasqalCloudClient(
                project_id=self.project_id,
                username=self.username,
                password=self.password,
            )


class TestInvalidAuthConfig(TestSDKCommonAttributes):
    @pytest.mark.filterwarnings("ignore:Argument .* is deprecated:FutureWarning")
    def test_cannot_init_sdk_with_auth0_and_auth_config(self):
        """
        verify that sdk initialization raises a ValueError when auth0 and auth_config
        are passed at the same time.
        """
        auth0_config = Auth0Conf(domain="auth0-endpoint")
        auth_config = TokenProviderConf(
            token_endpoint="keycloak-endpoint",
            public_client_id="client-id",
            audience="audience",
            realm="pasqal-cloud",
            grant_type="password",
        )
        with pytest.raises(
            ValueError,
            match="The auth0 and auth_config parameters cannot be used simultaneously.",
        ):
            _ = PasqalCloudClient(
                project_id=self.project_id,
                username=self.username,
                password=self.password,
                auth0=auth0_config,
                auth_config=auth_config,
            )


def test_password_grant_sends_realm_only_when_set(requests_mock):
    requests_mock.post("https://auth/token", json={"access_token": "token"})
    config = TokenProviderConf("https://auth/token", "client", "aud", None, "password")

    PasswordGrantTokenProvider("u", "p", config)
    assert "realm" not in requests_mock.last_request.text

    PasswordGrantTokenProvider("u", "p", replace(config, realm="pcs-users"))
    assert "realm=pcs-users" in requests_mock.last_request.text


@patch(
    "pasqal_cloud.http_client.PasswordGrantTokenProvider",
    FakeAuth0AuthenticationFailure,
)
class TestAuthInvalidClient(TestSDKCommonAttributes):
    def test_module_no_user_with_password(self):
        sdk = PasqalCloudClient(
            project_id=self.project_id,
            username=self.no_username,
            password=self.password,
        )
        with pytest.raises(
            LoginRequiredError,
            match="Not logged in to fr, run:",
        ):
            sdk.get_batch("fake-id")

    @patch("pasqal_cloud.http_client.getpass")
    def test_module_no_password(self, getpass):
        getpass.return_value = ""
        with pytest.raises(
            ValueError, match="The prompted password should not be empty"
        ):
            PasqalCloudClient(
                project_id=self.project_id,
                username=self.username,
                password=self.no_password,
            )

    @patch("pasqal_cloud.http_client.getpass")
    def test_module_getpass_no_password(self, getpass):
        getpass.return_value = self.no_password

        with pytest.raises(
            ValueError, match="The prompted password should not be empty"
        ):
            PasqalCloudClient(project_id=self.project_id, username=self.username)

        getpass.assert_called_once()

    def test_bad_token_provider(self):
        with pytest.raises(TypeError):
            PasqalCloudClient(project_id=self.project_id, token_provider="token")

    @pytest.mark.filterwarnings("ignore:Argument .* is deprecated:FutureWarning")
    def test_bad_auth0(self):
        with pytest.raises(TypeError):
            PasqalCloudClient(
                project_id=self.project_id,
                username=self.username,
                password=self.password,
                auth0="",
            )

    def test_authentication_no_credentials_provided(self):
        sdk = PasqalCloudClient(project_id=self.project_id)
        with pytest.raises(
            LoginRequiredError,
            match="Not logged in to fr, run:",
        ):
            sdk.get_batch("fake-id")

    @pytest.mark.filterwarnings("ignore:Argument .* is deprecated:FutureWarning")
    def test_bad_endpoints(self):
        with pytest.raises(TypeError):
            PasqalCloudClient(
                project_id=self.project_id,
                username=self.username,
                password=self.password,
                endpoints={
                    "core": "",
                    "account": "",
                },
            )


@patch(
    "pasqal_cloud.http_client.PasswordGrantTokenProvider",
    FakeAuth0AuthenticationSuccess,
)
class TestEnvSDK(TestSDKCommonAttributes):
    @pytest.mark.parametrize(
        ("env", "core_endpoint_expected"),
        [
            ("prod", "https://apis.pasqal.cloud/core-fast"),
            ("preprod", "https://apis.preprod.pasqal.cloud/core-fast"),
            ("dev", "https://apis.dev.pasqal.cloud/core-fast"),
        ],
    )
    @pytest.mark.filterwarnings("ignore:Argument .* is deprecated:FutureWarning")
    def test_select_env(self, env: str, core_endpoint_expected: str):
        sdk = PasqalCloudClient(
            project_id=self.project_id,
            username=self.username,
            password=self.password,
            auth0=_AUTH0_CONFIG[env],
            endpoints=_PASQAL_ENDPOINTS[env],
        )
        assert sdk._client.endpoints.core == core_endpoint_expected


class TestSDKRetry:
    """
    When we make HTTP calls, certain status codes will either force
    the SDK to retry a HTTP call, return a payload or raise an immediate
    exception.
    """

    @pytest.fixture(autouse=True)
    @patch(
        "pasqal_cloud.http_client.PasswordGrantTokenProvider",
        FakeAuth0AuthenticationSuccess,
    )
    def _init_sdk(self):
        self.sdk = PasqalCloudClient(
            username="me@test.com",
            password="password",
            project_id=str(uuid4()),
        )

    @pytest.fixture(autouse=True)
    def _mock_sleep(self):
        """
        This fixture overrides sleeps, so tests don't need to wait for
        the entire duration of a sleep command.
        """
        with patch("time.sleep"):
            yield

    def test_download_results_retry_on_exception(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        Test the retry logic for HTTP calls when an error status code is encountered.

        This test verifies that when an HTTP request fails with an error status code,
        the system retries the HTTP call 2 additional times, resulting in a total of
        3 HTTP calls.
        """

        mock_request.reset_mock()
        mock_request.register_uri(
            "GET", "http://result-link", status_code=500, text="fake-results"
        )
        with contextlib.suppress(Exception):
            self.sdk._client._download_results("http://result-link")
        assert len(mock_request.request_history) == 6

    def test_download_results_retry_on_connection_error(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        Test the retry logic for HTTP calls when a network error is encountered.

        This test verifies that when an HTTP request fails with
        requests.connectionError, the system retries the HTTP call 2 additional times,
        resulting in a total of 3 HTTP calls.
        """

        def raise_connection_error(*_):
            raise requests.ConnectionError

        mock_request.reset_mock()
        mock_request.register_uri(
            "GET", "http://result-link", body=raise_connection_error
        )

        with contextlib.suppress(requests.ConnectionError):
            self.sdk._client._download_results("http://result-link")
        assert len(mock_request.request_history) == 6

    @pytest.mark.parametrize("status_code", [408, 425, 429, 500, 502, 504])
    def test_sdk_retry_on_exception(
        self, mock_request: requests_mock.mocker.Mocker, status_code: int
    ):
        """
        If a HTTP status code matches any of the codes passed as parameters,
        we should retry a HTTP call 5 more times.

        This test should confirm that 6 HTTP calls take place per "valid retry" status
        code.
        """
        mock_request.reset_mock()
        mock_request.register_uri("GET", "http://test-domain", status_code=status_code)
        with contextlib.suppress(requests.HTTPError):
            self.sdk._client._authenticated_request("GET", "http://test-domain")
        assert len(mock_request.request_history) == 6

    @pytest.mark.parametrize(
        ("response", "expected_calls"),
        [
            ({"status_code": 408}, 1),
            ({"status_code": 500}, 1),
            ({"status_code": 502}, 1),
            ({"status_code": 504}, 1),
            ({"exc": requests.ReadTimeout}, 1),
            ({"exc": requests.ConnectionError}, 1),
            ({"status_code": 429}, 6),
            ({"exc": requests.ConnectTimeout}, 6),
        ],
        ids=[
            "408",
            "500",
            "502",
            "504",
            "read_timeout",
            "connection_error",
            "429",
            "connect_timeout",
        ],
    )
    def test_non_idempotent_request_only_retries_when_not_processed(
        self,
        mock_request: requests_mock.mocker.Mocker,
        response: dict,
        expected_calls: int,
    ):
        """
        A non-idempotent request may already have been processed by the server
        when it fails, so it is only retried when the server surely did not
        process it: rate limited, or the connection was never established.
        """
        mock_request.reset_mock()
        mock_request.register_uri("POST", "http://test-domain", **response)

        with contextlib.suppress(requests.RequestException):
            self.sdk._client._authenticated_request(
                "POST", "http://test-domain", payload={}, idempotent=False
            )

        assert len(mock_request.request_history) == expected_calls

    @pytest.mark.parametrize(
        "submit",
        [
            lambda client: client.send_batch({}),
            lambda client: client.add_jobs("batch-id", []),
            lambda client: client.rebatch("batch-id", RebatchFilters()),
        ],
        ids=["send_batch", "add_jobs", "rebatch"],
    )
    def test_submissions_are_sent_once_on_server_error(self, submit):
        """
        A submission failing with a server error may still have created
        the batch or jobs, so it is sent once to avoid duplicates.
        """
        # Use a local mocker: the shared mock_request fixture is session-scoped,
        # so a URI registered on it would still answer requests in later tests.
        with requests_mock.Mocker() as mock:
            mock.register_uri("POST", requests_mock.ANY, status_code=502)

            with pytest.raises(requests.HTTPError):
                submit(self.sdk._client)

        assert mock.call_count == 1

    # re-enable gzip compression
    @patch(
        "pasqal_cloud.http_client.PasswordGrantTokenProvider",
        FakeAuth0AuthenticationSuccess,
    )
    def test_sdk_gzip_requests(
        self, mock_request: requests_mock.mocker.Mocker, monkeypatch: pytest.MonkeyPatch
    ):
        """
        When gziped parameter is passed to _authenticated_request, the outgoing
        request's payload is gziped.
        """
        monkeypatch.setenv("PASQAL_CLOUD_SKIP_GZIP_REQUEST_BODY", "")
        # Reinitialize SDK with the env var set
        sdk = PasqalCloudClient(
            username="me@test.com",
            password="password",
            project_id=str(uuid4()),
        )
        mock_request.reset_mock()
        mock_request.register_uri(
            "POST", "http://test-domain", json={}, status_code=200
        )
        sdk._client._authenticated_request(
            "POST", "http://test-domain", payload={}, gziped=True
        )
        assert len(mock_request.request_history) == 1
        assert mock_request.last_request.headers["Content-Encoding"] == "gzip"
        assert mock_request.last_request.body

        # Verify the body was gzipped and decompress it
        decompressed_body = gzip.decompress(mock_request.last_request.body)
        payload_from_request = json.loads(decompressed_body)

        # Check that the decompressed content equals the sent payload
        assert payload_from_request == {}

    def test_sdk_skip_gzip_requests(self, mock_request: requests_mock.mocker.Mocker):
        """
        We can override the gziped param of _authenticated_request with an env var:
        PASQAL_CLOUD_SKIP_GZIP_REQUEST_BODY
        """
        mock_request.reset_mock()
        mock_request.register_uri(
            "POST", "http://test-domain", json={}, status_code=200
        )
        self.sdk._client._authenticated_request(
            "POST", "http://test-domain", payload={}, gziped=True
        )
        assert len(mock_request.request_history) == 1

        # Verify that Content-Encoding header is NOT set to gzip
        assert mock_request.last_request.headers.get("Content-Encoding") != "gzip"
        assert mock_request.last_request.body

        # Verify the body was NOT gzipped - it should be plain JSON
        payload_from_request = json.loads(mock_request.last_request.body)

        # Check that the content equals the sent payload
        assert payload_from_request == {}

    def test_sdk_doesnt_retry_on_exceptions(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        If the HTTP status code is not one we consider valid for retires, we should not
        retry any HTTP calls again, since we most likely won't succeeed.

        This test should confirm that if we get a status code we don't want to try
        then our request total should be 1.
        """
        mock_request.reset_mock()
        mock_request.register_uri("GET", "http://test-domain", status_code=400)
        with contextlib.suppress(Exception):
            self.sdk._client._authenticated_request("GET", "http://test-domain")
        assert len(mock_request.request_history) == 1

    def test_sdk_200_avoids_all_exception_handling(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        We have no need to retry requests on a successful HTTP request, so
        this test confirms that if we receive a 200 success, then we don't try
        more than 1 request.
        """
        mock_request.reset_mock()
        mock_request.register_uri("GET", "http://test-domain", json={}, status_code=200)
        self.sdk._client._authenticated_request("GET", "http://test-domain")
        assert len(mock_request.request_history) == 1


class TestRequestAllPages:
    @pytest.fixture(autouse=True)
    @patch(
        "pasqal_cloud.http_client.PasswordGrantTokenProvider",
        FakeAuth0AuthenticationSuccess,
    )
    def _init_sdk(self):
        self.sdk = PasqalCloudClient(
            username="me@test.com",
            password="password",
            project_id=str(uuid4()),
        )

    def test_pagination_request_success(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        Test requests with pagination with multiple pages.
        This test verifies that the pagination works correctly by simulating
        multiple pages of data.
        It checks that the correct number of requests is made and the
        combined response contains all the expected items.
        """

        mock_request.reset_mock()
        mock_request.register_uri(
            "GET",
            "http://core-test.com/jobs",
            json={
                "data": [{"id": 1}, {"id": 2}],
                "pagination": {"total": 6, "start": 0, "end": 2},
            },
            status_code=200,
        )
        mock_request.register_uri(
            "GET",
            "http://core-test.com/jobs?offset=2",
            json={
                "data": [{"id": 3}, {"id": 4}],
                "pagination": {"total": 6, "start": 2, "end": 4},
            },
            status_code=200,
        )
        mock_request.register_uri(
            "GET",
            "http://core-test.com/jobs?offset=4",
            json={
                "data": [{"id": 5}, {"id": 6}],
                "pagination": {"total": 6, "start": 4, "end": 6},
            },
            status_code=200,
        )

        response = self.sdk._client._request_all_pages(
            "GET", "http://core-test.com/jobs"
        )
        assert len(response) == 6
        assert response == [{"id": number} for number in range(1, 7)]
        assert len(mock_request.request_history) == 3

    def test_pagination_request_changed_total_items_during_query_success(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        Test request with pagination where the total number of items
        changes during the query.
        This test verifies that the pagination can handle situations where
        the total number of items changes between requests.
        It ensures that the system gracefully handles such changes
        without errors.
        """
        mock_request.reset_mock()
        mock_request.register_uri(
            "GET",
            "http://core-test.com/jobs",
            json={
                "data": [{"id": 1}, {"id": 2}],
                "pagination": {"total": 8, "start": 0, "end": 2},
            },
            status_code=200,
        )
        mock_request.register_uri(
            "GET",
            "http://core-test.com/jobs?offset=2",
            json={
                "data": [{"id": 3}, {"id": 4}],
                "pagination": {"total": 6, "start": 2, "end": 4},
            },
            status_code=200,
        )
        mock_request.register_uri(
            "GET",
            "http://core-test.com/jobs?offset=4",
            json={
                "data": [{"id": 5}],
                "pagination": {"total": 5, "start": 4, "end": 6},
            },
            status_code=200,
        )

        response = self.sdk._client._request_all_pages(
            "GET", "http://core-test.com/jobs"
        )
        assert len(response) == 5
        assert response == [{"id": number} for number in range(1, 6)]
        assert len(mock_request.request_history) == 3

    def test_request_pagination_without_pagination_success(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        Test request with pagination when there is only a single page of data.
        This test verifies that the pagination request function can handle responses
        without pagination metadata correctly, by returning the data without
        making additional requests.
        """
        mock_request.reset_mock()
        mock_request.register_uri(
            "GET",
            "http://core-test.com/jobs",
            json={
                "data": [{"id": 1}],
            },
            status_code=200,
        )

        response = self.sdk._client._request_all_pages(
            "GET", "http://core-test.com/jobs"
        )
        assert len(response) == 1
        assert response == [{"id": 1}]


class TestHeaders:
    @pytest.fixture(autouse=True)
    @patch(
        "pasqal_cloud.http_client.PasswordGrantTokenProvider",
        FakeAuth0AuthenticationSuccess,
    )
    def _init_sdk(self):
        self.sdk = PasqalCloudClient(
            username="me@test.com",
            password="password",
            project_id=str(uuid4()),
        )

    def test_user_agent_in_request_headers(
        self, mock_request: requests_mock.mocker.Mocker
    ):
        """
        Test that the `_authenticated_request` method of
        the client injects the user-agent header properly
        in the headers.
        """
        mock_request.reset_mock()
        mock_request.register_uri(
            "GET", "http://core-test.com", status_code=200, json={"ok": True}
        )

        _ = self.sdk._client._authenticated_request("GET", "http://core-test.com")
        assert mock_request.last_request.headers["User-Agent"] == (
            f"PasqalCloudSDK/{sdk_version}"
        )

    def test_client_endpoint_does_not_exist(self):
        client = HTTPClient()
        # 'add_job' does not exist in Client urls
        with pytest.raises(
            ValueError,
            match="Unknown endpoint: add_job",
        ):
            client._get_url("add_job")

    def test_ovh_client_endpoint_does_not_exist_or_not_supported(self):
        client = OvhClient()
        # 'add_jobs' exists in Client urls, but is not supported by the OVH client
        with pytest.raises(
            ValueError,
            match="Endpoint 'add_jobs' does not exist or is "
            "not supported by the OVH client",
        ):
            client._get_url("add_jobs")


def save_dev_profile(region):
    """Save a `dev` profile for `region` and make it the one in use."""
    profile_config = config.ProfileConfig(
        issuer=f"https://auth.{region}.dev/",
        client_id=f"{region}-dev-client",
        audience=f"{region}-dev-audience",
        core_url=f"https://apis.{region}.dev/core-fast",
        account_url=f"https://apis.{region}.dev/account",
    )
    config.save_config(
        config.Config(active_profile="dev", profiles={"dev": profile_config})
    )
    return profile_config


def test_endpoints_follow_region_and_profile():
    assert HTTPClient(region="sa").endpoints.core == KSA_CORE_API_URL

    save_dev_profile("sa")
    dev = Endpoints(
        core="https://apis.sa.dev/core-fast", account="https://apis.sa.dev/account"
    )
    assert HTTPClient().endpoints == dev
    assert HTTPClient(region="fr").endpoints == _PASQAL_ENDPOINTS["prod"]

    config.save_config(config.Config(active_profile="fr"))
    assert HTTPClient().endpoints == _PASQAL_ENDPOINTS["prod"]


def test_unknown_region_raises():
    with pytest.raises(ValueError, match="Unknown region 'us'"):
        HTTPClient(region="us")  # type: ignore[arg-type]


def test_password_grant_html_error_reports_http_status(requests_mock):
    # Keycloak's Deny Access answers the direct grant with an HTML error page.
    requests_mock.post(
        "https://auth/token",
        status_code=401,
        text="<!DOCTYPE html><html>Access denied</html>",
        reason="Unauthorized",
    )
    config = TokenProviderConf("https://auth/token", "client", "aud", None, "password")

    with pytest.raises(TokenProviderError, match="^401: Unauthorized$"):
        PasswordGrantTokenProvider("u", "p", config)
