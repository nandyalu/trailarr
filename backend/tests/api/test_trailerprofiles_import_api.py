"""The import route takes any JSON and answers 400 for a bad export."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from api.v1.trailerprofiles import trailerprofiles_router

app = FastAPI()
app.include_router(trailerprofiles_router)
client = TestClient(app)


@pytest.mark.parametrize("body", [[], 5, "text", {"no": "profile"}])
def test_json_that_is_not_an_export_is_a_400_with_a_sentence(body):
    """#787 review: a list was a 422 with a list as its detail, and the
    page showed '[object Object]'."""
    response = client.post("/trailerprofiles/import", json=body)
    assert response.status_code == 400
    assert isinstance(response.json()["detail"], str)
