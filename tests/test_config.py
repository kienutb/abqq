"""Unit tests for configuration loaders, settings, and logging security."""

import logging
from app.core.config import get_settings, get_app_config, load_yaml
from app.core.logging import SecretMaskingFilter


def test_load_yaml_files_exist():
    """Kiểm tra toàn bộ 4 file cấu hình YAML bắt buộc tồn tại và nạp được dữ liệu."""
    qd1059 = load_yaml("qd1059.yaml")
    assert "questions_per_credit" in qd1059
    assert qd1059["questions_per_credit"]["trac_nghiem"] == 50
    assert qd1059["questions_per_credit"]["tu_luan_de"] == 3

    bloom = load_yaml("bloom.yaml")
    assert "levels" in bloom
    assert len(bloom["levels"]) == 6
    # Kiểm tra đúng thứ tự 6 mức Bloom theo SPEC N2
    expected_order = ["nho", "hieu", "van_dung", "phan_tich", "danh_gia", "sang_tao"]
    actual_order = [item["id"] for item in bloom["levels"]]
    assert actual_order == expected_order

    # Kiểm tra tổng tỷ lệ phân bổ Bloom mặc định = 1.0 (100%)
    dist = bloom["default_distribution"]
    assert round(sum(dist.values()), 3) == 1.0

    models = load_yaml("models.yaml")
    assert "roles" in models
    assert "syllabus_parser" in models["roles"]
    assert "question_generator" in models["roles"]

    thresholds = load_yaml("critic_thresholds.yaml")
    assert thresholds["thresholds"]["duplicate_similarity_threshold"] == 0.85
    assert thresholds["thresholds"]["max_auto_repair_loops"] == 3


def test_settings_cors_and_defaults():
    """Kiểm tra nạp biến môi trường mặc định."""
    settings = get_settings()
    assert settings.APP_ENV in ["development", "staging", "production"]
    assert len(settings.cors_origin_list) > 0


def test_secret_masking_in_logs():
    """Kiểm tra SecretMaskingFilter che giấu API Key và Bearer token trong log (SPEC N8)."""
    filter_ = SecretMaskingFilter()
    
    # Test case 1: Google API key pattern
    record1 = logging.LogRecord(
        name="test", level=logging.INFO, pathname="", lineno=0,
        msg="Calling Gemini with key AIzaSyD1234567890abcdef123456789012345", args=(), exc_info=None
    )
    filter_.filter(record1)
    assert "AIzaSyD1234567890abcdef123456789012345" not in record1.msg
    assert "[MASKED_API_KEY]" in record1.msg

    # Test case 2: Bearer token
    record2 = logging.LogRecord(
        name="test", level=logging.INFO, pathname="", lineno=0,
        msg="Authorization: Bearer secret_token_1234567890_abcdefghij", args=(), exc_info=None
    )
    filter_.filter(record2)
    assert "secret_token_1234567890_abcdefghij" not in record2.msg
    assert "[MASKED_SECRET]" in record2.msg

