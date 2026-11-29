from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy


@workflow.defn(name="mpa.task.v1")
class MpaTaskWorkflow:
    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            return await workflow.execute_activity(
                "execute_coding_task",
                payload,
                start_to_close_timeout=timedelta(hours=6),
                heartbeat_timeout=timedelta(minutes=5),
                retry_policy=RetryPolicy(
                    initial_interval=timedelta(seconds=5),
                    backoff_coefficient=2.0,
                    maximum_interval=timedelta(minutes=2),
                    maximum_attempts=2,
                ),
            )
        except workflow.CancelledError:
            raise
        except Exception:
            await workflow.execute_activity(
                "report_task_failed",
                {
                    "task_id": str(payload["task_id"]),
                    "message": "The coding task failed. Inspect its OpenHands conversation and Temporal history.",
                },
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(maximum_attempts=3),
            )
            raise
