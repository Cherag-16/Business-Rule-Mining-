"""Integration tests for Phase 1 foundation endpoints and safe upload flows."""

from __future__ import annotations

import io
import zipfile


def test_health_endpoint_reports_db_and_clang(isolated_client) -> None:  # type: ignore[no-untyped-def]
    resp = isolated_client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["database_connected"] is True
    assert body["database_dialect"] == "sqlite"
    assert body["clang_available"] is True
    assert "clang" in body["clang_version"].lower()
    # Secrets must never leak
    assert "api_key" not in str(body).lower()


def test_upload_json_and_retrieve_source(isolated_client) -> None:  # type: ignore[no-untyped-def]
    cpp = (
        "bool approveLoan(int creditScore, double annualIncome) {\n"
        "    if (creditScore >= 700 && annualIncome > 50000) {\n"
        "        return true;\n"
        "    }\n"
        "    return false;\n"
        "}\n"
    )
    resp = isolated_client.post(
        "/api/source/upload",
        json={
            "project_name": "Loan Demo",
            "files": [{"relative_path": "loan.cpp", "content": cpp}],
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    project_id = data["project"]["id"]
    file_id = data["imported_files"][0]["id"]
    assert data["project"]["file_count"] == 1

    files_resp = isolated_client.get(f"/api/projects/{project_id}/files")
    assert files_resp.status_code == 200
    assert len(files_resp.json()) == 1

    src_resp = isolated_client.get(f"/api/source/{file_id}")
    assert src_resp.status_code == 200
    assert "approveLoan" in src_resp.json()["content"]


def test_upload_rejects_traversal_and_malicious_zip(isolated_client) -> None:  # type: ignore[no-untyped-def]
    bad_json = isolated_client.post(
        "/api/source/upload",
        json={
            "project_name": "Bad",
            "files": [{"relative_path": "../escape.cpp", "content": "int f(){return 0;}"}],
        },
    )
    assert bad_json.status_code == 400

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../bad.cpp", "int main() { return 0; }")
    bad_zip = isolated_client.post(
        "/api/source/upload-files",
        files={"files": ("bad.zip", buf.getvalue(), "application/zip")},
    )
    assert bad_zip.status_code == 400
