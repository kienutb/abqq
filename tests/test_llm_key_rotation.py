"""Comprehensive tests for multi-API-key rotation (GeminiKeyPool), encryption, secret masking, and Admin API."""

from concurrent.futures import ThreadPoolExecutor
import logging
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.crypto import (
    compute_key_fingerprint,
    decrypt_api_key,
    encrypt_api_key,
    mask_api_key_preview,
)
from app.core.llm_client import (
    embed_content_with_fallback,
    generate_content_with_fallback,
    get_key_pool,
    reset_key_pool,
    resolve_api_keys,
    run_with_key_pool,
)
from app.core.logging import SecretMaskingFilter
from app.models.api_key import GeminiApiKeyModel


@pytest.fixture(autouse=True)
def _clean_pool():
    reset_key_pool()
    yield
    reset_key_pool()


def test_crypto_encrypt_decrypt_fingerprint_and_preview():
    raw = "AIzaSyTestSecretKey1234567890ABCD"
    ct = encrypt_api_key(raw)
    assert raw not in ct
    assert decrypt_api_key(ct) == raw
    assert len(compute_key_fingerprint(raw)) == 64
    preview = mask_api_key_preview(raw)
    assert preview.startswith("AIza") and preview.endswith("ABCD")
    assert "SecretKey" not in preview


def test_resolve_api_keys_multi_sources_and_dedup(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "AIzaSyMultiKeyA1111111111111, AIzaSyMultiKeyB2222222222222")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyMultiKeyB2222222222222")
    monkeypatch.setenv("GEMINI_API_KEY_1", "AIzaSyMultiKeyC3333333333333")
    monkeypatch.setenv("GEMINI_API_KEY_2", "AIzaSyMultiKeyA1111111111111")

    keys = resolve_api_keys()
    assert keys == [
        "AIzaSyMultiKeyA1111111111111",
        "AIzaSyMultiKeyB2222222222222",
        "AIzaSyMultiKeyC3333333333333",
    ]


def test_round_robin_and_failover_rotation(monkeypatch):
    monkeypatch.setenv(
        "GEMINI_API_KEYS",
        "AIzaSyKeyOne111111111111111,AIzaSyKeyTwo222222222222222,AIzaSyKeyThr333333333333333",
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    used_keys = []

    def fake_get_client(api_key=None, timeout_ms=25000):
        def _gen(model, contents, config=None):
            used_keys.append((api_key, model))
            return SimpleNamespace(text="OK")

        return SimpleNamespace(models=SimpleNamespace(generate_content=_gen))

    monkeypatch.setattr("app.core.llm_client.get_gemini_client", fake_get_client)

    # 1. Round-robin phân bổ đều qua cả 3 key
    get_key_pool().configure(strategy="round_robin")
    for _ in range(3):
        resp, model = generate_content_with_fallback("question_generator", "hello")
        assert resp.text == "OK"
        assert model == "gemini-helium"
    assert [k for k, _ in used_keys] == [
        "AIzaSyKeyOne111111111111111",
        "AIzaSyKeyTwo222222222222222",
        "AIzaSyKeyThr333333333333333",
    ]

    # 2. Failover giữ nguyên key đầu khi khỏe
    used_keys.clear()
    get_key_pool().configure(strategy="failover")
    for _ in range(3):
        generate_content_with_fallback("question_generator", "hello")
    assert [k for k, _ in used_keys] == [
        "AIzaSyKeyOne111111111111111",
        "AIzaSyKeyOne111111111111111",
        "AIzaSyKeyOne111111111111111",
    ]


def test_429_and_403_rotate_key_before_downgrading_model(monkeypatch):
    monkeypatch.setenv(
        "GEMINI_API_KEYS",
        "AIzaSyRateLimited1111111111,AIzaSyInvalidKey22222222222,AIzaSyHealthyKey33333333333",
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    get_key_pool().configure(strategy="failover", cooldown_sec=60, max_cooldown_sec=300)

    calls = []

    def fake_get_client(api_key=None, timeout_ms=25000):
        def _gen(model, contents, config=None):
            calls.append((api_key, model))
            if api_key == "AIzaSyRateLimited1111111111":
                raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
            if api_key == "AIzaSyInvalidKey22222222222":
                raise RuntimeError("403 API_KEY_INVALID")
            return SimpleNamespace(text="SUCCESS_KEY3")

        return SimpleNamespace(models=SimpleNamespace(generate_content=_gen))

    monkeypatch.setattr("app.core.llm_client.get_gemini_client", fake_get_client)

    resp, used_model = generate_content_with_fallback("question_generator", "prompt")
    assert resp.text == "SUCCESS_KEY3"
    # Vẫn giữ nguyên model primary (gemini-helium) bằng cách xoay sang key #3 thay vì hạ cấp model!
    assert used_model == "gemini-helium"
    assert calls == [
        ("AIzaSyRateLimited1111111111", "gemini-helium"),
        ("AIzaSyInvalidKey22222222222", "gemini-helium"),
        ("AIzaSyHealthyKey33333333333", "gemini-helium"),
    ]

    pool = get_key_pool()
    h1 = pool.get_health_for_fingerprint(compute_key_fingerprint("AIzaSyRateLimited1111111111"))
    h2 = pool.get_health_for_fingerprint(compute_key_fingerprint("AIzaSyInvalidKey22222222222"))
    h3 = pool.get_health_for_fingerprint(compute_key_fingerprint("AIzaSyHealthyKey33333333333"))
    assert h1["runtime_status"] == "cooldown" and h1["total_429"] == 1
    assert h2["runtime_status"] == "invalid"
    assert h3["runtime_status"] == "healthy" and h3["total_success"] == 1

    # Lần gọi kế tiếp đi thẳng tới Key #3 (bỏ qua 2 key lỗi)
    calls.clear()
    generate_content_with_fallback("question_generator", "prompt2")
    assert calls == [("AIzaSyHealthyKey33333333333", "gemini-helium")]


def test_embed_and_file_api_key_pool_rotation_and_thread_safety(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "AIzaSyEmbKey111111111111111,AIzaSyEmbKey222222222222222")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    get_key_pool().configure(strategy="failover", cooldown_sec=60)

    def fake_get_client(api_key=None, timeout_ms=30000):
        def _embed(model, contents, config=None):
            if api_key == "AIzaSyEmbKey111111111111111":
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2])])

        return SimpleNamespace(models=SimpleNamespace(embed_content=_embed))

    monkeypatch.setattr("app.core.llm_client.get_gemini_client", fake_get_client)

    resp, model = embed_content_with_fallback(["hello"], ["gemini-embedding-2", "gemini-embedding-001"])
    assert model == "gemini-embedding-2"
    assert len(resp.embeddings) == 1

    # File API key affinity via run_with_key_pool
    get_key_pool().reset_cooldown(None)
    attempts = []

    def _file_op(cli, bound_key):
        attempts.append(bound_key)
        if bound_key == "AIzaSyEmbKey111111111111111":
            raise RuntimeError("429 quota exceeded during upload")
        return f"parsed_by_{bound_key[-4:]}"

    assert run_with_key_pool(_file_op, operation_name="test_file_api") == "parsed_by_2222"
    assert attempts == ["AIzaSyEmbKey111111111111111", "AIzaSyEmbKey222222222222222"]

    # Thread safety dưới tải song song
    get_key_pool().reset_cooldown(None)
    get_key_pool().configure(strategy="round_robin")

    def _worker(_i):
        return run_with_key_pool(lambda _cli, k: k, operation_name="concurrent")

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(_worker, range(12)))
    assert len(results) == 12
    assert set(results) == {"AIzaSyEmbKey111111111111111", "AIzaSyEmbKey222222222222222"}


def test_secret_masking_masks_all_keys_in_pool(monkeypatch):
    k1 = "AIzaSyPoolMaskTestOne111111111"
    k2 = "AIzaSyPoolMaskTestTwo222222222"
    monkeypatch.setenv("GEMINI_API_KEYS", f"{k1},{k2}")
    flt = SecretMaskingFilter()
    rec = logging.LogRecord("test", logging.ERROR, "t.py", 1, "Failed %s", (f"k1={k1} k2={k2}",), None)
    flt.filter(rec)
    assert k1 not in str(rec.args) and k2 not in str(rec.args)


def test_admin_llm_keys_rbac_crud_bulk_settings_and_test_endpoint(
    anon_client: TestClient,
    gv_client: TestClient,
    hd_client: TestClient,
    admin_client: TestClient,
    db_session: Session,
    monkeypatch,
):
    # 1. RBAC: anon -> 401, giang_vien & hoi_dong -> 403
    assert anon_client.get("/api/v1/admin/llm-keys").status_code == 401
    assert gv_client.get("/api/v1/admin/llm-keys").status_code == 403
    assert hd_client.get("/api/v1/admin/llm-keys").status_code == 403

    # 2. Admin thêm 1 key -> lưu mã hóa Fernet, không trả plaintext
    raw_k1 = "AIzaSyAdminManagedKeyOne123456"
    c1 = admin_client.post(
        "/api/v1/admin/llm-keys",
        json={"label": "Key Chính Khoa", "api_key": raw_k1, "priority": 10, "is_active": True, "notes": "Dự án 1"},
    )
    assert c1.status_code == 201, c1.text
    body1 = c1.json()
    assert raw_k1 not in c1.text
    assert body1["label"] == "Key Chính Khoa"
    assert body1["masked_preview"].startswith("AIza") and body1["masked_preview"].endswith("3456")

    # Kiểm tra trong DB thực sự là ciphertext (không lưu plaintext)
    db_row = db_session.query(GeminiApiKeyModel).filter_by(id=body1["id"]).first()
    assert db_row is not None and raw_k1 not in db_row.encrypted_key

    # Thêm trùng -> 409 API_KEY_CONFLICT
    dup = admin_client.post(
        "/api/v1/admin/llm-keys",
        json={"label": "Key Trùng", "api_key": raw_k1},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "API_KEY_CONFLICT"

    # 3. Nhập hàng loạt (gồm 1 trùng, 2 mới, 1 quá ngắn)
    bulk = admin_client.post(
        "/api/v1/admin/llm-keys/bulk",
        json={
            "raw_keys": f"Key Trùng: {raw_k1}\nKey Phụ A: AIzaSyAdminBulkKeyTwo987654\nAIzaSyAdminBulkKeyThr555555\nshort",
            "label_prefix": "Dự phòng",
            "starting_priority": 20,
        },
    )
    assert bulk.status_code == 201
    assert bulk.json()["added_count"] == 2
    assert bulk.json()["skipped_duplicate_count"] == 1
    assert bulk.json()["invalid_count"] == 1
    assert "AIzaSyAdminBulkKeyTwo987654" not in bulk.text

    # 4. Health endpoint phản ánh đủ 3 key đang hoạt động
    health = admin_client.get("/api/v1/health").json()
    assert health["components"]["gemini_api_configured"] is True
    assert health["components"]["gemini_keys_total"] == 3
    assert health["components"]["gemini_keys_healthy"] == 3

    # 5. Cập nhật chiến lược quay vòng & cooldown
    st = admin_client.put(
        "/api/v1/admin/llm-keys/settings",
        json={"strategy": "failover", "cooldown_sec": 45, "max_cooldown_sec": 300},
    )
    assert st.status_code == 200
    assert st.json()["strategy"] == "failover"
    assert st.json()["cooldown_sec"] == 45

    # 6. Test endpoint (mocked Gemini)
    monkeypatch.setattr(
        "app.services.llm_keys.service.generate_content_with_fallback",
        lambda **kw: (SimpleNamespace(text="OK"), "gemini-3.5-flash-lite"),
    )
    t_res = admin_client.post(f"/api/v1/admin/llm-keys/{body1['id']}/test")
    assert t_res.status_code == 200 and t_res.json()["ok"] is True

    # 7. Tắt key, reset cooldown, và xóa key
    upd = admin_client.put(f"/api/v1/admin/llm-keys/{body1['id']}", json={"is_active": False, "priority": 5})
    assert upd.status_code == 200 and upd.json()["is_active"] is False and upd.json()["runtime_status"] == "disabled"
    assert admin_client.post("/api/v1/admin/llm-keys/reset-all-cooldowns").status_code == 200
    assert admin_client.delete(f"/api/v1/admin/llm-keys/{body1['id']}").status_code == 200
    ov = admin_client.get("/api/v1/admin/llm-keys").json()
    assert ov["total_active_keys"] == 2
