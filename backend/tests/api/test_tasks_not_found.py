"""An unknown task or job id is a 404, not a 500 (hygiene H29)."""

from unittest.mock import patch

import pytest
from fastapi import HTTPException
from quiv.exceptions import JobNotFoundError, TaskNotFoundError

from api.v1 import tasks as tasks_api


@pytest.mark.asyncio
async def test_an_unknown_task_id_is_a_404():
    with patch.object(tasks_api, "scheduler") as scheduler:
        scheduler.get_task.side_effect = TaskNotFoundError("nope")
        with pytest.raises(HTTPException) as caught:
            await tasks_api.get_task("nope")
    assert caught.value.status_code == 404


@pytest.mark.asyncio
async def test_an_unknown_job_id_is_a_404():
    with patch.object(tasks_api, "scheduler") as scheduler:
        scheduler.get_job.side_effect = JobNotFoundError("nope")
        with pytest.raises(HTTPException) as caught:
            await tasks_api.get_job("nope")
    assert caught.value.status_code == 404


@pytest.mark.asyncio
async def test_running_an_unknown_task_is_a_404():
    with patch.object(tasks_api.schedules, "run_task_now") as run_now:
        run_now.side_effect = TaskNotFoundError("nope")
        with pytest.raises(HTTPException) as caught:
            await tasks_api.run_task("nope")
    assert caught.value.status_code == 404
