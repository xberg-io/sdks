"""Pro job details may omit fields the Enterprise models require and use formats Enterprise lacks."""

from __future__ import annotations

import copy
import importlib
import pickle
import pkgutil
from typing import Any

import pytest
import respx

from tests.conftest import make_extract_response, make_job_payload
from xberg_io_sdk import AsyncXbergClient, TierError, XbergClient
from xberg_io_sdk._generated_api import models as api_models
from xberg_io_sdk._generated_pro import models as pro_models
from xberg_io_sdk._generated_pro.models.geo_json_metadata import GeoJsonMetadata
from xberg_io_sdk.client import _PRO_FORMAT_METADATA

JOB_ID = "44444444-4444-4444-4444-444444444444"
GEOJSON = {
    "format_type": "geojson",
    "type": "FeatureCollection",
    "name_truncated": False,
    "feature_count": 1,
    "geometry_count": 1,
    "null_geometry_count": 0,
    "invalid_geometry_count": 0,
    "invalid_feature_count": 0,
    "geometry_types": {
        "Point": 0,
        "MultiPoint": 0,
        "LineString": 0,
        "MultiLineString": 0,
        "Polygon": 0,
        "MultiPolygon": 0,
        "GeometryCollection": 0,
        "Unknown": 0,
    },
    "property_count": 0,
    "property_keys": [],
    "property_keys_truncated": False,
    "position_count": 1,
    "malformed_position_array_count": 0,
    "empty_coordinate_array_count": 0,
    "discarded_categories": [],
}
ELEMENT = {"element_id": "e1", "element_type": "title", "text": "Hi", "metadata": {"page_number": 1}}


def document(**fields: Any) -> dict[str, Any]:
    return {"content": "hi", "mime_type": "text/plain", "metadata": {}, **fields}


def job(result: dict[str, Any]) -> dict[str, Any]:
    return {**make_job_payload(job_id=JOB_ID, status="completed"), "job_type": "extraction", "result": result}


def mock_job(base_url: str, result: dict[str, Any]) -> None:
    respx.get(f"{base_url}/v1/jobs/{JOB_ID}").respond(200, json=job(result))
    respx.post(f"{base_url}/v1/jobs/status").respond(200, json={"jobs": [{"id": JOB_ID, "status": "completed"}]})
    respx.post(f"{base_url}/v1/extract").respond(202, json=make_extract_response(job_ids=[JOB_ID]))


def check_plain(result: Any) -> None:
    assert result.content == "hi"
    assert result.tables == []


def check_element(result: Any) -> None:
    assert result.elements[0].metadata.page_number == 1
    assert result.elements[0].metadata.additional.to_dict() == {}


def check_geojson(result: Any) -> None:
    assert isinstance(result.metadata.format_, GeoJsonMetadata)
    assert result.to_dict()["metadata"]["format"]["feature_count"] == 1


def check_archive_child(result: Any) -> None:
    child = result.children[0].result
    check_plain(child)
    check_element(child)
    check_geojson(child)


CASES = [
    pytest.param(document(), check_plain, id="no-tables"),
    pytest.param(document(elements=[ELEMENT]), check_element, id="element-without-additional"),
    pytest.param(document(metadata={"format": GEOJSON}), check_geojson, id="pro-only-format"),
    pytest.param(
        document(
            children=[
                {
                    "path": "a.geojson",
                    "mime_type": "application/geo+json",
                    "result": document(elements=[ELEMENT], metadata={"format": GEOJSON}),
                }
            ]
        ),
        check_archive_child,
        id="archive-child",
    ),
]


@pytest.mark.parametrize(("result", "check"), CASES)
@respx.mock
def test_sync_job_reads_decode_pro_results(
    base_url: str, monkeypatch: pytest.MonkeyPatch, result: dict[str, Any], check: Any
) -> None:
    monkeypatch.setattr("xberg_io_sdk.client.time.sleep", lambda _: None)
    mock_job(base_url, result)
    with XbergClient(base_url=base_url, target="pro") as client:
        check(client.get_job(JOB_ID).result)
        check(client.wait_for_job(JOB_ID, timeout=1).result)
        check(client.wait_for_jobs([JOB_ID], timeout=1)[0].result)
        check(client.extract_and_wait(file=b"x", timeout=1).result)


@pytest.mark.parametrize(("result", "check"), CASES)
@respx.mock
async def test_async_job_reads_decode_pro_results(base_url: str, result: dict[str, Any], check: Any) -> None:
    mock_job(base_url, result)
    async with AsyncXbergClient(base_url=base_url, target="pro") as client:
        check((await client.get_job(JOB_ID)).result)
        check((await client.wait_for_job(JOB_ID, timeout=1)).result)
        check((await client.wait_for_jobs([JOB_ID], timeout=2))[0].result)
        check((await client.extract_and_wait(file=b"x", timeout=1)).result)


def format_types(models: Any) -> set[str]:
    """Collect every ``format_type`` value a generated model set declares."""
    values: set[str] = set()
    for module in pkgutil.iter_modules(models.__path__):
        if module.name.endswith("_metadata_format_type"):
            loaded = importlib.import_module(f"{models.__name__}.{module.name}")
            values |= getattr(loaded, f"{module.name.upper()}_VALUES")
    return values


def test_every_pro_only_format_has_a_model() -> None:
    enterprise, pro = format_types(api_models), format_types(pro_models)
    assert "pdf" in enterprise
    assert set(_PRO_FORMAT_METADATA) == pro - enterprise


@pytest.mark.parametrize("clone", [copy.copy, lambda error: pickle.loads(pickle.dumps(error))])
def test_tier_error_survives_copy_and_pickle(clone: Any) -> None:
    error = clone(TierError(method="login", required="pro", actual="enterprise"))
    assert (error.method, error.required, error.actual) == ("login", "pro", "enterprise")
    assert "login()" in str(error)
