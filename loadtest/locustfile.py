"""Load test for the operator read path: the ranked queue, a decision card, and the crew plan.

All simulated operators share one token, obtained once at the start, because sign-in is rate
limited on purpose and is not the path under test.
"""

import os
import random

import requests
from locust import HttpUser, between, events, task

DMAS = [
    "DMA-GUL-014", "DMA-DHN-003", "DMA-MDP-007", "DMA-UTT-011",
    "DMA-JTR-002", "DMA-BRD-005", "DMA-MOT-012", "DMA-MDP-019",
]  # fmt: skip
token = ""


@events.test_start.add_listener
def sign_in(environment, **_):
    global token
    reply = requests.post(
        f"{environment.host}/api/v1/auth/token",
        data={"username": "coordinator", "password": os.environ["COORDINATOR_PASSWORD"]},
        timeout=10,
    )
    reply.raise_for_status()
    token = reply.json()["access_token"]


class Operator(HttpUser):
    wait_time = between(0.2, 1.0)

    def on_start(self):
        self.client.headers["Authorization"] = f"Bearer {token}"

    @task(6)
    def queue(self):
        with self.client.get("/api/v1/priorities", catch_response=True) as reply:
            if reply.status_code != 200 or len(reply.json()["items"]) != 8:
                reply.failure(f"unexpected queue response ({reply.status_code})")

    @task(3)
    def card(self):
        dma_id = random.choice(DMAS)  # noqa: S311 (load shaping, not security)
        self.client.get(f"/api/v1/priorities/{dma_id}", name="/api/v1/priorities/[dma_id]")

    @task(1)
    def crew_plan(self):
        self.client.get("/api/v1/crews/plan")
