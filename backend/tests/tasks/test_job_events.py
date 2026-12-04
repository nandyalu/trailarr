"""PR #779 review: a stopped job must tell the UI to reload the downloads.

A stopped download leaves the queued and downloading lists. quiv sends
JOB_CANCELLED for it, not JOB_COMPLETED or JOB_FAILED.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from quiv import Event


@pytest.mark.asyncio
async def test_a_stopped_job_reloads_the_downloading_overlay():
    import tasks

    task = MagicMock(task_name="Download Trailer for Highway")
    with patch.object(
        tasks.ws_manager, "broadcast", new_callable=AsyncMock
    ) as broadcast:
        await tasks.on_job_cancelled_event(
            Event.JOB_CANCELLED, task, MagicMock()
        )
    assert "downloading" in broadcast.call_args.kwargs["reload"]
