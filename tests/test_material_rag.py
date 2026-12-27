"""Unit and integration tests for optional Material Extractor and RAG (Prompt 06, SPEC N9, N19)."""

import io
import os
from pathlib import Path
import docx
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Inches
import pytest
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.material import MaterialModel, MaterialChunkModel
from app.models.matrix import ModuleModel
from app.services.material.extractor import (
    extract_pptx_chunks,
    extract_docx_chunks,
    extract_pdf_chunks,
    extract_material_chunks,
    RawChunk,
)
from app.services.material.matcher import match_chunk_to_module
from app.services.material.retriever import retrieve, BM25Ranker


@pytest.fixture
def sample_pptx_file(tmp_path: Path) -> str:
    """Tạo một file trình chiếu PPTX mẫu có 2 slide nội dung."""
    file_path = tmp_path / "bai_giang_mau.pptx"
    prs = Presentation()
    
    # Slide 1: Chương 1 - Giới hạn và Hàm số
    blank_layout = prs.slide_layouts[6]
    s1 = prs.slides.add_slide(blank_layout)
    txBox1 = s1.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(4))
    tf1 = txBox1.text_frame
    p1 = tf1.paragraphs[0]
    p1.text = "Chương 1: Giới hạn và sự liên tục của hàm số."
    p2 = tf1.add_paragraph()
    p2.text = "Định nghĩa giới hạn theo Cauchy và Heine. Các định lý cơ bản về giới hạn."

    # Slide 2: Chương 2 - Đạo hàm và Vi phân
    s2 = prs.slides.add_slide(blank_layout)
    txBox2 = s2.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(4))
    tf2 = txBox2.text_frame
    p3 = tf2.paragraphs[0]
    p3.text = "Chương 2: Đạo hàm và các ứng dụng trong tối ưu hóa."
    p4 = tf2.add_paragraph()
    p4.text = "Quy tắc tính đạo hàm hàm hợp, đạo hàm hàm ẩn và công thức Taylor."

    prs.save(str(file_path))
    return str(file_path)


@pytest.fixture
def sample_docx_file(tmp_path: Path) -> str:
    """Tạo một file giáo trình DOCX mẫu có Heading và Paragraphs."""
    file_path = tmp_path / "giao_trinh_mau.docx"
    doc = docx.Document()
    doc.add_heading("Chương 1: Khái niệm mở đầu về Giải tích", level=1)
    doc.add_paragraph("Tập hợp số thực và tính chất đầy đủ của trục số. Nguyên lý kẹp giới hạn.")
    
    doc.add_heading("Chương 2: Phép tính vi phân", level=1)
    doc.add_paragraph("Định nghĩa đạo hàm tại một điểm. Ý nghĩa hình học và vật lý của đạo hàm.")
    
    doc.save(str(file_path))
    return str(file_path)


def test_extract_pptx_chunks(sample_pptx_file: str):
    """Kiểm tra trích xuất nội dung từ bài giảng trình chiếu PPTX."""
    chunks = extract_pptx_chunks(sample_pptx_file, "bai_giang_mau.pptx")
    assert len(chunks) == 2
    assert chunks[0].page_or_slide == "Slide 1"
    assert "Giới hạn" in chunks[0].text
    assert chunks[0].chunk_hash is not None

    assert chunks[1].page_or_slide == "Slide 2"
    assert "Đạo hàm" in chunks[1].text


def test_extract_docx_chunks(sample_docx_file: str):
    """Kiểm tra trích xuất tài liệu giáo trình DOCX theo heading."""
    chunks = extract_docx_chunks(sample_docx_file, "giao_trinh_mau.docx")
    assert len(chunks) >= 2
    text_all = " ".join(c.text for c in chunks)
    assert "Chương 1" in text_all
    assert "Chương 2" in text_all


def test_extract_pdf_chunks_from_sample():
    """Kiểm tra trích xuất PDF từ file đề cương mẫu có sẵn."""
    sample_pdf = Path("samples/DeCuong_Mau_DauVao_PhanMem.pdf")
    if sample_pdf.exists():
        chunks = extract_pdf_chunks(str(sample_pdf), "sample.pdf")
        assert len(chunks) > 0
        assert chunks[0].page_or_slide.startswith("Trang")
        assert len(chunks[0].chunk_hash) == 64


def test_match_chunk_to_module():
    """Kiểm tra thuật toán so khớp chunk với module:
    - Khớp chính xác khi có từ khóa.
    - Đánh dấu needs_review khi không đủ căn cứ.
    """
    m1 = ModuleModel(module_code="M1", ten="Chương 1: Giới hạn", ma_kien_thuc="C1", clo_ids=["CLO1"], nguon_chuong=["Chương 1"])
    m2 = ModuleModel(module_code="M2", ten="Chương 2: Đạo hàm", ma_kien_thuc="C2", clo_ids=["CLO2"], nguon_chuong=["Chương 2"])
    modules = [m1, m2]

    # Chunk rõ ràng thuộc Chương 2
    c_clear = RawChunk("chk1", "slide.pptx", "Slide 5", "Nội dung chi tiết về Chương 2: Đạo hàm và công thức Taylor")
    mod_id, clos, needs_rev = match_chunk_to_module(c_clear, modules)
    assert mod_id == "M2"
    assert "CLO2" in clos
    assert needs_rev is False

    # Chunk chung chung, không có từ khóa nhận diện
    c_vague = RawChunk("chk2", "slide.pptx", "Slide 1", "Trường Đại học ABC - Danh mục tài liệu tham khảo và lời cảm ơn")
    vague_mod_id, vague_clos, vague_needs_rev = match_chunk_to_module(c_vague, modules)
    assert vague_mod_id is None
    assert vague_needs_rev is True


def test_retrieve_fallback_when_no_materials(db_session: Session):
    """Kiểm tra quy tắc SPEC N9:
    Nếu học phần KHÔNG CÓ tài liệu tham khảo nào được tải lên,
    hệ thống tự động fallback về Đề cương chi tiết, source_refs = ['de_cuong'].
    """
    course = CourseModel(ma_hoc_phan="NO_RAG_101", ten_hoc_phan="Học phần không có tài liệu", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()

    mod = ModuleModel(
        course_id=course.id,
        module_code="M1",
        ten="Chương 1: Tổng quan",
        so_tiet=10,
        clo_ids=["CLO1"],
        ma_kien_thuc="C1",
        noi_dung="Nội dung tổng quan từ đề cương",
    )
    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[{"id": "CLO1", "noi_dung": "Hiểu khái niệm căn bản"}],
        is_confirmed=1,
    )
    db_session.add_all([mod, syllabus])
    db_session.commit()

    # Thực hiện tra cứu
    res = retrieve(course_id=course.id, module_id="M1", query="khái niệm", db=db_session)
    assert res.has_material is False
    assert res.source_refs == ["de_cuong"]
    assert "Đề cương chi tiết học phần" in res.context
    assert "Tổng quan" in res.context


def test_retrieve_with_materials_and_bm25(db_session: Session):
    """Kiểm tra tra cứu ngữ liệu khi học phần CÓ tài liệu tham khảo:
    Kết quả trả về context từ các chunk và source_refs dạng '[file (vị trí)]'.
    """
    course = CourseModel(ma_hoc_phan="WITH_RAG_202", ten_hoc_phan="Học phần có bài giảng", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    mat = MaterialModel(
        course_id=course.id,
        file_name="slide_chuong1.pptx",
        file_path="/tmp/slide_chuong1.pptx",
        file_type="pptx",
        file_size_bytes=1024,
        file_hash="hash123",
        total_chunks=2,
    )
    db_session.add(mat)
    db_session.flush()

    c1 = MaterialChunkModel(
        course_id=course.id,
        material_id=mat.id,
        chunk_id="chk_01",
        file_name="slide_chuong1.pptx",
        page_or_slide="Slide 3",
        text="Thuật toán sắp xếp nhanh QuickSort có độ phức tạp trung bình là O(n log n).",
        module_id="M1",
        clo_ids=["CLO1"],
        chunk_hash="chkhash1",
    )
    c2 = MaterialChunkModel(
        course_id=course.id,
        material_id=mat.id,
        chunk_id="chk_02",
        file_name="slide_chuong1.pptx",
        page_or_slide="Slide 4",
        text="Cây nhị phân tìm kiếm BST và các thao tác chèn, xóa, duyệt cây.",
        module_id="M2",
        clo_ids=["CLO2"],
        chunk_hash="chkhash2",
    )
    db_session.add_all([c1, c2])
    db_session.commit()

    # Tra cứu với query về QuickSort
    res = retrieve(course_id=course.id, query="QuickSort độ phức tạp", db=db_session)
    assert res.has_material is True
    assert len(res.source_refs) >= 1
    assert any("Slide 3" in ref for ref in res.source_refs)
    assert "QuickSort" in res.context


def test_material_course_isolation_multi_tenancy(db_session: Session):
    """Kiểm tra tính độc lập dữ liệu giữa các học phần (Course Isolation):
    Học phần B không bao giờ nhìn thấy hoặc truy xuất được chunk tài liệu của học phần A.
    """
    cA = CourseModel(ma_hoc_phan="COURSE_A", ten_hoc_phan="Học phần A", so_tin_chi=3)
    cB = CourseModel(ma_hoc_phan="COURSE_B", ten_hoc_phan="Học phần B", so_tin_chi=3)
    db_session.add_all([cA, cB])
    db_session.flush()

    matA = MaterialModel(course_id=cA.id, file_name="secret_A.pdf", file_path="/tmp/a.pdf", file_type="pdf", file_hash="hA")
    db_session.add(matA)
    db_session.flush()

    chunkA = MaterialChunkModel(
        course_id=cA.id,
        material_id=matA.id,
        chunk_id="chk_A",
        file_name="secret_A.pdf",
        page_or_slide="Trang 1",
        text="Tài liệu mật dành riêng cho Học phần A.",
        chunk_hash="chkhashA",
    )
    db_session.add(chunkA)
    db_session.commit()

    # Tra cứu trên Course B -> phải trả về fallback đề cương của B, hoàn toàn không có tài liệu của A
    resB = retrieve(course_id=cB.id, query="Tài liệu mật", db=db_session)
    assert resB.has_material is False
    assert resB.source_refs == ["de_cuong"]
    assert "secret_A.pdf" not in resB.context


def test_material_api_full_flow(client: TestClient, db_session: Session, sample_docx_file: str):
    """Kiểm tra toàn bộ luồng API quản lý tài liệu: upload -> list -> retrieve -> delete."""
    course = CourseModel(ma_hoc_phan="API_RAG_303", ten_hoc_phan="Học phần Test API RAG", so_tin_chi=3)
    db_session.add(course)
    db_session.commit()
    db_session.refresh(course)

    # 1. Upload file DOCX
    with open(sample_docx_file, "rb") as f:
        upload_res = client.post(
            f"/api/v1/courses/{course.id}/materials/upload",
            files={"file": ("giao_trinh_mau.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert upload_res.status_code == 201
    mat_data = upload_res.json()
    assert mat_data["file_name"] == "giao_trinh_mau.docx"
    assert mat_data["total_chunks"] >= 2
    mat_id = mat_data["id"]

    # 2. Danh sách tài liệu GET
    list_res = client.get(f"/api/v1/courses/{course.id}/materials")
    assert list_res.status_code == 200
    materials = list_res.json()
    assert len(materials) == 1
    assert materials[0]["id"] == mat_id

    # 3. Xem danh sách chunks
    chunks_res = client.get(f"/api/v1/courses/{course.id}/materials/{mat_id}/chunks")
    assert chunks_res.status_code == 200
    chunks = chunks_res.json()
    assert len(chunks) == mat_data["total_chunks"]

    # 4. Tra cứu ngữ liệu qua POST /retrieve
    retrieve_res = client.post(
        f"/api/v1/courses/{course.id}/materials/retrieve",
        json={"query": "đạo hàm vi phân", "top_k": 2},
    )
    assert retrieve_res.status_code == 200
    ret_data = retrieve_res.json()
    assert ret_data["has_material"] is True
    assert len(ret_data["source_refs"]) >= 1

    # 5. Xóa tài liệu DELETE
    del_res = client.delete(f"/api/v1/courses/{course.id}/materials/{mat_id}")
    assert del_res.status_code == 200

    # 6. Xác nhận sau khi xóa -> danh sách rỗng, retrieve quay về fallback đề cương
    list_res2 = client.get(f"/api/v1/courses/{course.id}/materials")
    assert len(list_res2.json()) == 0

    ret_after = client.post(
        f"/api/v1/courses/{course.id}/materials/retrieve",
        json={"query": "bất kỳ"},
    ).json()
    assert ret_after["has_material"] is False
    assert ret_after["source_refs"] == ["de_cuong"]


def test_embed_texts_sync_wraps_batch_as_separate_contents(monkeypatch):
    """Đảm bảo batch embedding bọc từng văn bản thành types.Content riêng biệt (tránh gemini-embedding-2 gộp 1 vector)."""
    from types import SimpleNamespace
    from google.genai import types
    from app.services.material.embeddings import embed_texts_sync

    captured = {}

    def fake_embed(contents, models_chain, config, timeout_ms=30000):
        captured["contents"] = contents
        captured["models_chain"] = models_chain
        captured["task_type"] = getattr(config, "task_type", None)
        return (
            SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2]) for _ in contents]),
            "gemini-embedding-2",
        )

    monkeypatch.setattr("app.services.material.embeddings.resolve_api_key", lambda: "fake-key")
    monkeypatch.setattr("app.services.material.embeddings.embed_content_with_fallback", fake_embed)

    inputs = ["a", "b", "c"]
    vectors = embed_texts_sync(inputs, task_type="SEMANTIC_SIMILARITY")

    assert vectors == [[0.1, 0.2], [0.1, 0.2], [0.1, 0.2]]
    assert len(captured["contents"]) == 3
    for item, expected_text in zip(captured["contents"], inputs):
        assert isinstance(item, types.Content)
        assert len(item.parts) == 1
        assert item.parts[0].text == expected_text
    assert captured["task_type"] == "SEMANTIC_SIMILARITY"

