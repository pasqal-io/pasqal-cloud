from typing import Any
from uuid import UUID

from pydantic import BaseModel

from pasqal_cloud.batch import Batch
from pasqal_cloud.job import Job


class PaginatedResponse(BaseModel):
    """
    Class representing a paginated response structure.

    Attributes:
        total: The total number of items matching the query.
        offset: The starting point for the current set of paginated results.
                It indicates the number of items skipped before the current set.
        results: A list of items that match the query and pagination parameters
                 provided.
    """

    total: int
    offset: int
    results: list[Any]


class JobCancellationResponse(BaseModel):
    """
    Class representing a bulk job cancellation response structure.

    Attributes:
        jobs: A list of jobs that were successfully cancelled.
        errors: A dict of jobs id with the errors explaining why they could
        not be cancelled.
    """

    jobs: list[Job]
    errors: dict[UUID, str]


class BatchCancellationResponse(BaseModel):
    """
    Class representing a bulk batch cancellation response structure.

    Attributes:
        batches: A list of batches that were successfully cancelled.
        errors: A dict of batches id with the errors explaining why they could
        not be cancelled.
    """

    batches: list[Batch]
    errors: dict[UUID, str]
