"""End-to-End integration test for real file upload and full course generation pipeline."""

import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_real_file_upload_and_pipeline():
    # 1. Health check
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"

    # 2. Upload file đề cương thật
    with open("samples/DE CUONG CHI TIET HOC PHAN - KTDT-DTS.docx", "rb") as f:
        upload_res = client.post(
            "/api/v1/syllabus/upload",
            files={"file": ("DE CUONG CHI TIET HOC PHAN - KTDT-DTS.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert upload_res.status_code == 201, upload_res.text
    data = upload_res.json()
    assert data["status"] == "success"
    cid = data["course_id"]
    syl = data["syllabus"]

    # Kiểm tra dữ liệu bóc tách từ file thật
    assert "Kỹ thuật điện tử" in syl["ten_hoc_phan"]
    assert syl["so_tin_chi"] == 3
    assert len(syl["clos"]) >= 4
    assert len(syl["modules"]) >= 5
    print(f"Bóc tách file thật thành công: Course ID {cid}, Tên: {syl['ten_hoc_phan']}, Số TC: {syl['so_tin_chi']}")

    # 3. Xác nhận đề cương
    conf_res = client.post(f"/api/v1/syllabus/{cid}/confirm")
    assert conf_res.status_code == 200

    # 4. Propose và Cập nhật Exam Policy
    prop_res = client.get(f"/api/v1/courses/{cid}/exam-policy/propose")
    assert prop_res.status_code == 200
    cfg = prop_res.json()["config"]
    assert cfg["hinh_thuc"] == "trac_nghiem"
    assert cfg["quy_mo_ngan_hang"]["trac_nghiem"] == 150  # 3 TC x 50 câu

    # Giảng viên sửa chính sách đề thi: 30 câu/đề, 150 câu ngân hàng
    cfg["trac_nghiem"]["so_cau_moi_de"] = 30
    put_policy_res = client.put(f"/api/v1/courses/{cid}/exam-policy", json=cfg)
    assert put_policy_res.status_code == 200

    conf_policy_res = client.post(f"/api/v1/courses/{cid}/exam-policy/confirm")
    assert conf_policy_res.status_code == 200

    # 5. Sinh 2 ma trận bằng thuật toán Largest Remainder
    gen_matrix_res = client.post(f"/api/v1/courses/{cid}/matrix/generate")
    assert gen_matrix_res.status_code == 201
    m_data = gen_matrix_res.json()
    assert m_data["exam_matrix"]["tong_cau"] == 30
    assert m_data["bank_matrix"]["tong_cau"] == 150
    assert len(m_data["exam_matrix"]["rows"]) == len(syl["modules"])

    # 6. Giảng viên chỉnh sửa 1 ô ma trận (hợp lệ: exam_matrix ô M1-nho <= bank_matrix M1-nho)
    first_mod_id = syl["modules"][0]["id"]
    cell_res = client.put(
        f"/api/v1/courses/{cid}/matrix/cell",
        json={
            "matrix_type": "exam_matrix",
            "module_id": first_mod_id,
            "bloom_level": "nho",
            "new_value": 2,
        },
    )
    assert cell_res.status_code == 200

    # 7. Phê duyệt ma trận
    appr_res = client.post(f"/api/v1/courses/{cid}/matrix/approve")
    assert appr_res.status_code == 200

    # 8. Cập nhật thông tin hội đồng nghiệm thu (Tab 5)
    council_payload = {
        "giang_vien_bien_soan": [{"ho_ten": "TS. Phan Trung Kiên", "don_vi": "Khoa CNTT", "hoc_ham_hoc_vi": "Tiến sĩ"}],
        "chu_tich": "PGS. TS. Trần Văn Minh",
        "thu_ky": "ThS. Hoàng Thị Mai",
        "uy_vien_phan_bien": ["TS. Nguyễn Văn Tuấn"],
        "uy_vien": ["ThS. Lê Văn Bình"],
        "so_quyet_dinh": "1059/QĐ-ĐHT",
        "ngay_quyet_dinh": "01/09/2026",
        "ngay_nghiem_thu": "15/10/2026",
        "dia_diem": "Phòng họp Hội đồng",
    }
    council_res = client.put(f"/api/v1/courses/{cid}/council", json=council_payload)
    assert council_res.status_code == 200

    # 9. Xuất file BM-01 (Tab 6)
    bm01_res = client.get(f"/api/v1/courses/{cid}/export/bm01")
    assert bm01_res.status_code == 200
    assert len(bm01_res.content) > 1000

    # 10. Xuất sao lưu JSON SHA-256 (Tab 6)
    backup_res = client.get(f"/api/v1/courses/{cid}/backup/export")
    assert backup_res.status_code == 200
    b_data = backup_res.json()
    assert "checksum_sha256" in b_data
    assert b_data["course"]["ma_hoc_phan"] in ["ICT0045", "HP001"]


def test_nlhdh_syllabus_parsing_has_exact_6_modules():
    """Kiểm tra chuyên sâu đề cương Nguyên lý hệ điều hành (NLHĐH) phải bóc tách đúng 6 chương."""
    client = TestClient(app)
    sample_file = Path("samples/ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx")
    assert sample_file.exists()

    with open(sample_file, "rb") as f:
        file_bytes = f.read()

    res = client.post(
        "/api/v1/syllabus/upload",
        files={"file": ("ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx", file_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
    )
    assert res.status_code == 201
    data = res.json()

    # Kiểm tra metadata học phần NLHDH
    syllabus = data["syllabus"]
    assert "Nguyên lý hệ điều hành" in syllabus["ten_hoc_phan"]
    assert syllabus["ma_hoc_phan"] == "ICT0093"
    assert syllabus["so_tin_chi"] == 3

    # Kiểm tra chính xác 6 chương
    modules = syllabus["modules"]
    assert len(modules) == 6, f"Mong muốn đúng 6 chương, thực tế trích xuất được {len(modules)} chương"

    module_titles = [m["ten"] for m in modules]
    assert any("Tổng quan" in t for t in module_titles)
    assert any("tiến trình" in t for t in module_titles)
    assert any("bộ nhớ" in t for t in module_titles)
    assert any("tập tin" in t for t in module_titles)
    assert any("xuất/nhập" in t for t in module_titles)
    assert any("hệ điều hành cụ thể" in t for t in module_titles)

