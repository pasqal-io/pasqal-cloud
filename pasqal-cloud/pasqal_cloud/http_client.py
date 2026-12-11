# Copyright 2020 Pasqal Cloud Services development team
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
from __future__ import annotations

import gzip
import json
import warnings
from getpass import getpass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union
from uuid import UUID

import requests
from requests.auth import AuthBase

from pasqal_cloud._version import __version__ as sdk_version
from pasqal_cloud.authentication import (
    CachedLoginTokenProvider,
    ClientCredentialsTokenProvider,
    HTTPBearerAuthenticator,
    login_command,
    LoginRequiredError,
    password_grant_config,
    PasswordGrantTokenProvider,
    TokenProvider,
)
from pasqal_cloud.config import PasqalCloudProfile, resolve_profile
from pasqal_cloud.endpoints import (
    Auth0Conf,
    Endpoints,
    Region,
    REGIONS,
    TokenProviderConf,
)
from pasqal_cloud.utils.constants import (
    HTTP_TIMEOUT,
    LONG_REQUEST_TIMEOUT,
    skip_gzip_request_body,
    skip_ssl_verify,
)
from pasqal_cloud.utils.filters import (
    BatchFilters,
    CancelJobFilters,
    JobFilters,
    PaginationParams,
    RebatchFilters,
)
from pasqal_cloud.utils.jsend import JobResult, JSendPayload
from pasqal_cloud.utils.retry import retry_http_error


class HTTPClient:
    authenticator: AuthBase | None

    def __init__(
        self,
        project_id: str | None = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        token_provider: Optional[TokenProvider] = None,
        endpoints: Optional[Endpoints] = None,
        auth0: Optional[Auth0Conf] = None,
        auth_config: Optional[TokenProviderConf] = None,
        region: Optional[Region] = None,
    ):
        self._warn_deprecated_args(
            endpoints=endpoints, auth0=auth0, auth_config=auth_config
        )

        self.profile = resolve_profile(self._region_profile(region))
        self.endpoints = self._make_endpoints(endpoints, self.profile)
        self._project_id = project_id
        self.user_agent = f"PasqalCloudSDK/{sdk_version}"

        if token_provider is not None:
            if username or password:
                warnings.warn(
                    "Passing both token_provider and username/password is deprecated"
                    " and will raise an error in the next major version:"
                    " username/password is used, pass only one of them.",
                    FutureWarning,
                    stacklevel=3,
                )
            self._check_token_provider(token_provider)

        if username:
            warnings.warn(
                "Authenticating with username/password is discouraged. Prefer"
                f" logging in once with: {login_command(self.profile)}, then create"
                " the client without credentials.",
                UserWarning,
                stacklevel=3,
            )

            if auth0 is not None and auth_config is not None:
                raise ValueError(
                    "The auth0 and auth_config parameters cannot be used "
                    "simultaneously."
                )
            if auth0 is not None:
                auth_config = TokenProviderConf._from_auth0_config(auth0)

            if auth_config is None:
                auth_config = password_grant_config(self.profile)

            token_provider = self._credential_login(username, password, auth_config)
        elif token_provider is None and endpoints is None:
            token_provider = CachedLoginTokenProvider(self.profile)

        if isinstance(token_provider, ClientCredentialsTokenProvider):
            # The user builds the provider before the connection resolves its
            # profile: share it so the token comes from the connection's region.
            token_provider.profile = self.profile

        self.authenticator: Optional[HTTPBearerAuthenticator] = None
        if token_provider:
            self.authenticator = HTTPBearerAuthenticator(token_provider)

        self.session = requests.Session()
        self.session.verify = not skip_ssl_verify()
        self.allow_gzip_request_body = not skip_gzip_request_body()

    def _get_api_urls(self) -> Dict[str, str]:
        """Return a dictionary mapping API endpoint names to their URLs."""
        return {
            # Batch endpoints
            "send_batch": f"{self.endpoints.core}/api/v1/batches",
            "get_batch": f"{self.endpoints.core}/api/v2/batches/{{batch_id}}",
            "get_batch_status": f"{self.endpoints.core}/api/v1/"
            f"batches/{{batch_id}}/status",
            "close_batch": f"{self.endpoints.core}/api/v2/"
            f"batches/{{batch_id}}/complete",
            "cancel_batch": f"{self.endpoints.core}/api/v2/batches/{{batch_id}}/cancel",
            "cancel_batches": f"{self.endpoints.core}/api/v1/batches/cancel",
            "rebatch": f"{self.endpoints.core}/api/v1/batches/{{batch_id}}/rebatch",
            "get_batches": f"{self.endpoints.core}/api/v1/batches",
            "add_jobs": f"{self.endpoints.core}/api/v2/batches/{{batch_id}}/jobs",
            "set_batch_tags": f"{self.endpoints.core}/api/v1/batches/{{batch_id}}/tags",
            "cancel_jobs": f"{self.endpoints.core}/api/v2/batches/"
            f"{{batch_id}}/cancel/jobs",
            # Job endpoints
            "get_jobs": f"{self.endpoints.core}/api/v2/jobs",
            "get_job": f"{self.endpoints.core}/api/v2/jobs/{{job_id}}",
            "get_job_status": f"{self.endpoints.core}/api/v1/jobs/{{job_id}}/status",
            "cancel_job": f"{self.endpoints.core}/api/v2/jobs/{{job_id}}/cancel",
            "get_job_results_link": f"{self.endpoints.core}/api/v1/"
            f"jobs/{{job_id}}/results_link",
            # Workload endpoints
            "send_workload": f"{self.endpoints.core}/api/v1/workloads",
            "get_workload": f"{self.endpoints.core}/api/v2/workloads/{{workload_id}}",
            "cancel_workload": f"{self.endpoints.core}/api/v1/"
            f"workloads/{{workload_id}}/cancel",
            # Device endpoints
            "get_devices_specs": f"{self.endpoints.core}/api/v1/devices/specs",
            "get_public_devices_specs": f"{self.endpoints.core}"
            f"/api/v1/devices/public-specs",
            # Project endpoints
            "get_all_active_projects": f"{self.endpoints.account}/api/v1/projects",
        }

    def _get_url(self, endpoint_name: str, **kwargs: Any) -> str:
        """Get the URL for a specific endpoint, with path parameters substituted.

        Args:
            endpoint_name: The name of the endpoint from _get_api_urls()
            **kwargs: Path parameters to substitute in the URL template
                      Possible parameters: batch_id, job_id, workload_id

        Returns:
            The formatted URL
        """
        urls = self._get_api_urls()
        if endpoint_name not in urls:
            raise ValueError(
                self.unknown_endpoint_message.format(endpoint=endpoint_name)
            )

        url_template = urls[endpoint_name]
        # Format the URL with any provided path parameters
        return url_template.format(**kwargs)

    @property
    def unknown_endpoint_message(self) -> str:
        return "Unknown endpoint: {endpoint}"

    def user_token(self) -> Union[str, None]:
        return (
            self.authenticator.token_provider.get_token()  # type: ignore[attr-defined]
            if self.authenticator
            else None
        )

    @property
    def project_id(self) -> str:
        if not self._project_id:
            raise ValueError("You need to set a project_id.")
        return self._project_id

    @project_id.setter
    def project_id(self, project_id: str) -> None:
        self._project_id = project_id

    @staticmethod
    def _warn_deprecated_args(**args: Any) -> None:
        for name, value in args.items():
            if value is not None:
                warnings.warn(
                    f"Argument `{name}` is deprecated and will be removed in the next"
                    " major version. Select the region with the `region` argument,"
                    " and other environments with a `pasqal-cloud profile`.",
                    FutureWarning,
                    # The caller of PasqalCloudClient, through HTTPClient.__init__.
                    stacklevel=4,
                )

    @staticmethod
    def _region_profile(region: Optional[Region]) -> Optional[str]:
        """The built-in `<region>` profile, which wins over the active
        one. Without a region, the active profile is used."""
        if region is None:
            return None
        if region not in REGIONS:
            raise ValueError(f"Unknown region {region!r}, expected one of: {REGIONS}")

        return region

    @staticmethod
    def _make_endpoints(
        endpoints: Optional[Endpoints], profile: PasqalCloudProfile
    ) -> Endpoints:
        if endpoints is None:
            profile_config = profile.config
            return Endpoints(
                core=profile_config.core_url, account=profile_config.account_url
            )
        if not isinstance(endpoints, Endpoints):
            raise TypeError(f"endpoints must be a {Endpoints.__name__} instance")

        return endpoints

    @staticmethod
    def _check_token_provider(token_provider: TokenProvider) -> None:
        if not isinstance(token_provider, TokenProvider):
            raise TypeError("token_provider must be an instance of TokenProvider.")

    def _credential_login(
        self, username: str, password: Optional[str], config: TokenProviderConf
    ) -> TokenProvider:
        if not password:
            password = getpass("Enter your password:")
            #   We want to allow an empty string at first, but then
            #   it results in an error
            if not password:
                raise ValueError("The prompted password should not be empty")

        token_provider: TokenProvider = PasswordGrantTokenProvider(
            username, password, config, verify=not skip_ssl_verify()
        )
        return token_provider

    def _request_with_status_check(self, *args: Any, **kwargs: Any):  # type: ignore
        resp = self.session.request(*args, **kwargs)
        resp.raise_for_status()
        return resp

    def _authenticated_request(
        self,
        method: str,
        url: str,
        payload: Optional[Union[Mapping, Sequence[Mapping], Sequence[str]]] = None,
        params: Optional[Mapping[str, Any]] = None,
        gziped: bool = False,
        timeout: Union[float, Tuple[float, Optional[float]]] = HTTP_TIMEOUT,
        idempotent: bool = True,
    ) -> JSendPayload:
        if self.authenticator is None:
            command = login_command(self.profile)
            raise ValueError(
                f"Authentication required. Please log in with: {command}"
                " (add --device if no browser is available) or provide your"
                " credentials when initializing the client."
            )

        headers = {
            "content-type": "application/json",
            "User-Agent": self.user_agent,
        }

        if not idempotent:
            # The server may have processed the request before any other error,
            # so only retry when it was not: rate limited, or no connection.
            request_with_retry = retry_http_error(
                max_retries=5,
                retry_status_code={429},
                retry_exceptions=(requests.ConnectTimeout,),
            )(self._request_with_status_check)
        elif method == "GET":
            request_with_retry = retry_http_error(
                max_retries=5,
                retry_status_code={408, 425, 429, 500, 502, 504},
                retry_exceptions=(requests.ConnectionError, requests.Timeout),  # type: ignore
            )(self._request_with_status_check)
        else:
            request_with_retry = retry_http_error(
                max_retries=5,
                retry_status_code={408, 425, 429, 500, 502, 504},
            )(self._request_with_status_check)

        payload_args: Dict[str, Any]
        if self.allow_gzip_request_body and gziped:
            headers.update({"Content-Encoding": "gzip"})
            payload_args = {
                "data": gzip.compress(json.dumps(payload).encode("utf-8")),
            }
        else:
            payload_args = {"json": payload}

        resp = request_with_retry(
            method,
            url,
            timeout=timeout,
            headers=headers,
            auth=self.authenticator,
            params=params,
            **payload_args,
        )
        data: JSendPayload = resp.json()
        return data

    def _request_all_pages(
        self,
        method: str,
        url: str,
        payload: Optional[Union[Mapping, Sequence[Mapping]]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Request all pages of a paginated endpoint and return a list of all items from
        the requested pages

        Args:
            method: HTTP method
            url: requested endpoint url
            payload: query payload
            params: query params

        Returns:
            A list of items from the requested pages.
        """

        if not params:
            params = {}
        first_page_response = self._authenticated_request(
            method=method, url=url, payload=payload, params=params
        )
        all_items: List[Dict] = first_page_response["data"]
        pagination_data = first_page_response.get("pagination")

        if not pagination_data:
            return all_items

        total_nb_items = pagination_data["total"]
        end = pagination_data["end"]
        while end < total_nb_items:
            params["offset"] = end
            response: JSendPayload = self._authenticated_request(
                method=method, url=url, payload=payload, params=params
            )

            all_items.extend(response["data"])
            pagination_data = response.get("pagination")

            # Added to make sure the type is correctly set for mypy
            # Should not happen
            if not pagination_data:
                break

            total_nb_items = pagination_data["total"]
            end = pagination_data["end"]
        return all_items

    def send_batch(self, batch_data: Dict[str, Any]) -> Dict[str, Any]:
        batch_data.update({"project_id": self.project_id})
        response: Dict[str, Any] = self._authenticated_request(
            "POST",
            self._get_url("send_batch"),
            batch_data,
            gziped=True,
            timeout=LONG_REQUEST_TIMEOUT,
            idempotent=False,
        )["data"]
        return response

    def get_batch(self, batch_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "GET", self._get_url("get_batch", batch_id=batch_id)
        )["data"]
        return response

    def get_batch_status(self, batch_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "GET", self._get_url("get_batch_status", batch_id=batch_id)
        )["data"]
        return response

    def get_batch_jobs(self, batch_id: str) -> list[Dict[str, Any]]:
        return self._request_all_pages(
            "GET",
            self._get_url("get_jobs"),
            params={
                "batch_id": batch_id,
                "order_by": "creation_order",
                "order_by_direction": "ASC",
            },
            # The order-by parameters are required to ensure that the jobs appear in
            # the same order as they do in the GET /batches/{id} response
        )

    @retry_http_error(max_retries=5, retry_exceptions=(requests.ConnectionError,))
    def _download_results(self, results_link: str) -> JobResult:
        response = self.session.request("GET", results_link)
        response.raise_for_status()
        data = response.json()
        return JobResult(
            raw=data.pop("raw", None),
            counter=data.pop("counter", None),
            serialised_results=data.pop("serialised_results", None),
            **data,
        )

    def get_job_results(self, job_id: str) -> Optional[JobResult]:
        """Download a job result using the link returned by the core API.

        This function requests a result link for a specific job ID from the core API,
        then downloads the result from that link.
        """
        results_link = self._authenticated_request(
            "GET", self._get_url("get_job_results_link", job_id=job_id)
        )["data"]["results_link"]
        if results_link:
            return self._download_results(results_link)
        return None

    def close_batch(self, batch_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "PATCH", self._get_url("close_batch", batch_id=batch_id)
        )["data"]
        return response

    def cancel_batch(self, batch_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "PATCH", self._get_url("cancel_batch", batch_id=batch_id)
        )["data"]
        return response

    def cancel_batches(self, batch_ids: List[str]) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "PATCH",
            self._get_url("cancel_batches"),
            payload={"batch_ids": batch_ids},
        )["data"]
        return response

    def rebatch(
        self, batch_id: Union[UUID, str], filters: RebatchFilters
    ) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "POST",
            self._get_url("rebatch", batch_id=batch_id),
            params=filters.model_dump(exclude_unset=True),
            timeout=LONG_REQUEST_TIMEOUT,
            idempotent=False,
        )["data"]
        return response

    def get_jobs(
        self, filters: JobFilters, pagination_params: PaginationParams
    ) -> JSendPayload:
        filters_params = filters.model_dump(exclude_unset=True)
        filters_params.update(pagination_params.model_dump())
        response: JSendPayload = self._authenticated_request(
            "GET",
            self._get_url("get_jobs"),
            params=filters_params,
        )
        return response

    def get_batches(
        self, filters: BatchFilters, pagination_params: PaginationParams
    ) -> JSendPayload:
        filters_params = filters.model_dump(exclude_unset=True)
        filters_params.update(pagination_params.model_dump())
        response: JSendPayload = self._authenticated_request(
            "GET",
            self._get_url("get_batches"),
            params=filters_params,
        )
        return response

    def add_jobs(
        self, batch_id: str, jobs_data: Sequence[Mapping[str, Any]]
    ) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "POST",
            self._get_url("add_jobs", batch_id=batch_id),
            jobs_data,
            gziped=True,
            timeout=LONG_REQUEST_TIMEOUT,
            idempotent=False,
        )["data"]
        return response

    def get_job(self, job_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "GET", self._get_url("get_job", job_id=job_id)
        )["data"]
        return response

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "GET", self._get_url("get_job_status", job_id=job_id)
        )["data"]
        return response

    def cancel_job(self, job_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "PATCH", self._get_url("cancel_job", job_id=job_id)
        )["data"]
        return response

    def cancel_jobs(
        self, batch_id: Union[UUID, str], filters: CancelJobFilters
    ) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "PATCH",
            self._get_url("cancel_jobs", batch_id=batch_id),
            params=filters.model_dump(exclude_unset=True),
        )["data"]
        return response

    def send_workload(self, workload_data: Dict[str, Any]) -> Dict[str, Any]:
        workload_data.update({"project_id": self.project_id})
        response: Dict[str, Any] = self._authenticated_request(
            "POST",
            self._get_url("send_workload"),
            workload_data,
        )["data"]
        return response

    def get_workload(self, workload_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "GET", self._get_url("get_workload", workload_id=workload_id)
        )["data"]
        return response

    def cancel_workload(self, workload_id: str) -> Dict[str, Any]:
        response: Dict[str, Any] = self._authenticated_request(
            "PUT", self._get_url("cancel_workload", workload_id=workload_id)
        )["data"]
        return response

    def get_device_specs_dict(self) -> Dict[str, str]:
        if self.authenticator is not None:
            # The specs are public: an expired CLI login must not block them.
            try:
                response: Dict[str, str] = self._authenticated_request(
                    "GET", self._get_url("get_devices_specs")
                )["data"]
                return response

            except LoginRequiredError as e:
                warnings.warn(f"{e}. Returning the public device specs.", stacklevel=2)

        return self.get_public_device_specs()

    def get_public_device_specs(self) -> Dict[str, str]:
        request_with_retry = retry_http_error(
            max_retries=5,
            retry_status_code={408, 425, 429, 500, 502, 504},
        )(self._request_with_status_check)

        response = request_with_retry(
            "GET",
            self._get_url("get_public_devices_specs"),
            headers={
                "content-type": "application/json",
                "User-Agent": self.user_agent,
            },
        )

        devices = response.json()["data"]
        return {device["device_type"]: device["specs"] for device in devices}

    def set_batch_tags(
        self,
        batch_id: str,
        tags: list[str],
    ) -> Dict[str, str]:
        response: Dict[str, Any] = self._authenticated_request(
            "PATCH",
            self._get_url("set_batch_tags", batch_id=batch_id),
            tags,
        )["data"]
        return response

    def get_all_active_projects(
        self,
    ) -> List[Dict[str, Any]]:
        response: List[Dict[str, Any]] = self._authenticated_request(
            "GET",
            self._get_url("get_all_active_projects"),
            params={"project_status": "ACTIVE"},
        )["data"]
        return response
