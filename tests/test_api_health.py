"""Integration tests for Health endpoints, correlation ID middleware, and error structures."""

from fastapi.testclient import TestClient


def test_basic_health(client: TestClient):
    """Kiểm tra endpoint /health phản hồi 200 OK."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["app"] == "AQBB"
    assert "X-Correlation-ID" in response.headers


def test_detailed_health(client: TestClient):
    """Kiểm tra endpoint /api/v1/health kiểm tra database."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["components"]["database"] == "healthy"
    assert "X-Correlation-ID" in response.headers
    assert "X-Process-Time-Ms" in response.headers


def test_custom_correlation_id_passthrough(client: TestClient):
    """Kiểm tra giữ nguyên X-Correlation-ID nếu client truyền lên."""
    custom_cid = "client-trace-12345"
    response = client.get("/health", headers={"X-Correlation-ID": custom_cid})
    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == custom_cid

