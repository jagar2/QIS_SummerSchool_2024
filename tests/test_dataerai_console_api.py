from __future__ import annotations

import base64
import json
from unittest.mock import patch

import dataerai_console_api


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def _credentials():
    return {
        "server_url": "https://beta.dataerai.test",
        "access_token": "not-printed",
    }


def test_decodes_go_keyring_credentials():
    encoded = base64.b64encode(json.dumps(_credentials()).encode()).decode()

    decoded = dataerai_console_api._decode_credentials(
        f"go-keyring-base64:{encoded}"
    )

    assert decoded == _credentials()


def test_collection_and_record_type_use_real_console_fields():
    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        if request.full_url.endswith("/api/collections/"):
            return _Response({"id": "collection-id"})
        return _Response({"id": "asset-id", "record_type": "figure"})

    with (
        patch.object(
            dataerai_console_api,
            "load_cli_credentials",
            return_value=_credentials(),
        ),
        patch.object(dataerai_console_api, "urlopen", side_effect=fake_urlopen),
    ):
        api = dataerai_console_api.DataeraiConsoleAPI()
        collection = api.create_collection(
            project_id="project-id",
            parent_id="root-id",
            title="2026-07-15 — notebook",
            description="run",
            tags=["jupyter"],
        )
        api.set_record_type("asset-id", "figure")

    assert collection["id"] == "collection-id"
    collection_payload = json.loads(requests[0][0].data)
    assert collection_payload["owner_type"] == "project"
    assert collection_payload["parent_id"] == "root-id"
    record_payload = json.loads(requests[1][0].data)
    assert record_payload == {"record_type": "figure"}
