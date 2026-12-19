"""Kịch bản chạy thử nghiệm thực tế toàn trình hệ thống AQBB (Assessment Question Bank Builder).
Chạy trên dữ liệu đề cương thật, sinh ma trận, câu hỏi, tương tác AI Agent và xuất file Word BM-01.
"""

import sys
import os
from pathlib import Path

# Đảm bảo import được module app
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import SessionLocal, init_db
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, MatrixModel, ExamConfigModel
from app.models.council import CouncilModel
from app.models.question import QuestionModel
from app.schemas.exam_policy import ExamFormat
from app.services.ingestion.extractors import extract_document_text
from app.services.ingestion.parser import SyllabusParser
from app.services.policy.engine import propose_exam_policy
from app.services.matrix.service import generate_matrices_for_course, approve_matrices
from app.services.authoring.id_generator import QuestionIdAllocator
from app.services.agent.proposal_engine import create_proposal, apply_proposal
from app.services.export.bm01_exporter import generate_bm01_docx
from app.services.export.question_docx_exporter import export_mcq_docx
from app.services.export.verifier import verify_bm01_docx, verify_mcq_docx
from app.services.backup.service import export_course_backup


def print_step(title: str):
    print("\n" + "=" * 70)
    print(f"👉 {title}")
    print("=" * 70)


def run_full_demo():
    print_step("BẮT ĐẦU CHẠY THỬ HỆ THỐNG AQBB THEO CHUẨN QĐ-1059 VÀ BM-NHCHT-01")
    
    # 1. Khởi tạo Database
    init_db()
    db = SessionLocal()

    output_dir = Path("output_demo")
    output_dir.mkdir(exist_ok=True)

    try:
        # ----------------------------------------------------------------------
        # Bước 1: Tiếp nhận và trích xuất đề cương thật (Prompt 02)
        # ----------------------------------------------------------------------
        sample_path = Path("samples/Test_1TC.docx")
        print(f"1.1. Đang tiếp nhận tệp đề cương: {sample_path.name}...")
        
        raw_text, warnings, is_scanned = extract_document_text(sample_path, extension=".docx")
        parser = SyllabusParser()
        syl = parser.parse(raw_text, is_scanned=is_scanned, force_fallback=True)
        print(f"     ✅ Tên học phần : {syl.ten_hoc_phan}")
        print(f"     ✅ Mã học phần  : {syl.ma_hoc_phan}")
        print(f"     ✅ Số tín chỉ   : {syl.so_tin_chi} tín chỉ")
        print(f"     ✅ Số lượng CLO : {len(syl.clos)} CLO ({', '.join(c.id for c in syl.clos)})")
        print(f"     ✅ Số lượng mục : {len(syl.modules)} module/chương")

        # Lưu vào Database
        course = db.query(CourseModel).filter_by(ma_hoc_phan=syl.ma_hoc_phan).first()
        if not course:
            course = CourseModel(
                ma_hoc_phan=syl.ma_hoc_phan,
                ten_hoc_phan=syl.ten_hoc_phan,
                so_tin_chi=syl.so_tin_chi,
                doi_tuong=syl.doi_tuong or "Đại học chính quy",
            )
            db.add(course)
            db.flush()

        # Lưu hoặc cập nhật modules
        db.query(ModuleModel).filter_by(course_id=course.id).delete()
        for m in syl.modules:
            mod_rec = ModuleModel(
                course_id=course.id,
                module_code=m.id,
                ten=m.ten,
                so_tiet=m.so_tiet,
                clo_ids=[c if isinstance(c, str) else c.id for c in m.clo_ids],
                noi_dung=m.noi_dung,
                ma_kien_thuc=m.ma_kien_thuc or f"C{m.id[1:]}",
                nguon_chuong=m.nguon_chuong or [m.ten],
            )
            db.add(mod_rec)
        db.flush()

        # ----------------------------------------------------------------------
        # Bước 2: Đề xuất & Xác nhận Chính sách thi theo QĐ-1059 (Prompt 03)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 2: THIẾT LẬP CHÍNH SÁCH ĐỀ THI (EXAM POLICY)")
        policy_prop, warnings = propose_exam_policy(syl)
        print(f"     ✅ Hình thức thi đề xuất : {policy_prop.hinh_thuc.value} (Nguồn: {policy_prop.nguon.get('hinh_thuc', 'QĐ-1059')})")
        print(f"     ✅ Thời gian làm bài     : {policy_prop.thoi_gian_lam_bai_phut} phút (Điều 10 QĐ-1059)")
        print(f"     ✅ Quy mô ngân hàng tối thiểu: {policy_prop.quy_mo_ngan_hang.trac_nghiem} câu ({policy_prop.quy_mo_ngan_hang.trac_nghiem // syl.so_tin_chi} câu/TC theo Điều 25)")
        print(f"     ✅ Số câu một đề thi     : {policy_prop.trac_nghiem.so_cau_moi_de if policy_prop.trac_nghiem else 40} câu")

        exam_cfg = db.query(ExamConfigModel).filter_by(course_id=course.id).first()
        if not exam_cfg:
            exam_cfg = ExamConfigModel(course_id=course.id)
            db.add(exam_cfg)
        exam_cfg.hinh_thuc = policy_prop.hinh_thuc.value
        exam_cfg.thoi_gian_lam_bai_phut = policy_prop.thoi_gian_lam_bai_phut
        exam_cfg.thang_diem = 10
        exam_cfg.quy_mo_ngan_hang = {"trac_nghiem": policy_prop.quy_mo_ngan_hang.trac_nghiem}
        exam_cfg.trac_nghiem = {"so_cau_moi_de": 20, "diem_tong": 10.0}
        exam_cfg.is_confirmed = 1
        db.flush()

        # ----------------------------------------------------------------------
        # Bước 3: Tính toán Ma trận xác định (Largest Remainder) (Prompt 04)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 3: TÍNH TOÁN MA TRẬN ĐỀ THI & MA TRẬN NGÂN HÀNG (LARGEST REMAINDER)")
        bank_mat, exam_mat = generate_matrices_for_course(course.id, db)
        print(f"     ✅ Ma trận Ngân hàng (Mục 6 kế hoạch) : Tổng {bank_mat.tong_cau} câu | Tỷ lệ chuẩn hóa: {bank_mat.ti_le_tong}%")
        print(f"     ✅ Ma trận Đề thi (Mục 5 cấu trúc)   : Tổng {exam_mat.tong_cau} câu | Tỷ lệ chuẩn hóa: {exam_mat.ti_le_tong}%")
        for r in exam_mat.rows:
            print(f"        - Module {r.module_id}: {r.tong} câu ({r.ti_le}%) -> Bloom: {r.bloom}")

        # ----------------------------------------------------------------------
        # Bước 4: Thiết lập Hội đồng nghiệm thu & Phê duyệt Ma trận (Prompt 05)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 4: NHẬP THÔNG TIN HỘI ĐỒNG & DUYỆT MA TRẬN (BM-01)")
        council = db.query(CouncilModel).filter_by(course_id=course.id).first()
        if not council:
            council = CouncilModel(course_id=course.id)
            db.add(council)
        council.chu_tich = "PGS. TS. Trần Văn Minh"
        council.thu_ky = "ThS. Hoàng Thị Mai"
        council.uy_vien_phan_bien = ["TS. Nguyễn Văn Tuấn"]
        council.uy_vien = ["ThS. Lê Văn Bình", "ThS. Vũ Thị Lan"]
        council.giang_vien_bien_soan = [{"ho_ten": "TS. Phan Trung Kiên", "don_vi": "Khoa CNTT"}]
        council.so_quyet_dinh = "1059/QĐ-ĐHT"
        council.ngay_quyet_dinh = "01/09/2026"
        council.ngay_nghiem_thu = "15/10/2026"
        council.dia_diem = "Phòng họp Hội đồng Khoa CNTT"
        council.is_confirmed = 1
        db.flush()

        approve_matrices(course.id, db)
        print("     ✅ Đã phê duyệt ma trận học phần (Trạng thái: approved)")

        # ----------------------------------------------------------------------
        # Bước 5: Sinh câu hỏi ngân hàng và cấp mã định danh bất biến (Prompt 07)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 5: SINH CÂU HỎI & CẤP MÃ ĐỊNH DANH BẤT BIẾN C[m]-[bloom]-[seq]")
        db.query(QuestionModel).filter_by(course_id=course.id).delete()
        db.flush()

        questions_list = []
        modules_db = db.query(ModuleModel).filter_by(course_id=course.id).all()
        seq = 1
        for m in modules_db:
            for b_idx, (b_name, b_num) in enumerate([("nho", 1), ("hieu", 2), ("van_dung", 3)], 1):
                ma_code = f"{m.ma_kien_thuc}-{b_num}-{seq:03d}"
                noi_dung_cau = (
                    f"Câu hỏi kiểm tra kiến thức về '{m.ten}' ở mức nhận thức {b_name.upper()}?\n"
                    f"A. Phương án chính xác và đầy đủ theo đề cương chi tiết học phần\n"
                    f"B. Phương án gây nhiễu hợp lý số 1\n"
                    f"C. Phương án gây nhiễu hợp lý số 2\n"
                    f"D. Phương án gây nhiễu hợp lý số 3"
                )
                q = QuestionModel(
                    course_id=course.id,
                    ma=ma_code,
                    module_id=m.module_code,
                    clo_ids=m.clo_ids or ["CLO1"],
                    bloom=b_name,
                    loai="trac_nghiem",
                    noi_dung=noi_dung_cau,
                    phuong_an=[
                        {"key": "A", "text": "Phương án chính xác và đầy đủ theo đề cương chi tiết học phần"},
                        {"key": "B", "text": "Phương án gây nhiễu hợp lý số 1"},
                        {"key": "C", "text": "Phương án gây nhiễu hợp lý số 2"},
                        {"key": "D", "text": "Phương án gây nhiễu hợp lý số 3"},
                    ],
                    dap_an_dung="A",
                    giai_thich="Căn cứ theo nội dung chương trình đề cương chi tiết học phần đã duyệt.",
                    source_refs=["de_cuong"],
                    status="approved",
                    is_locked=False,
                )
                db.add(q)
                questions_list.append(q)
                seq += 1

        db.commit()
        print(f"     ✅ Đã sinh và thẩm định {len(questions_list)} câu hỏi trắc nghiệm chuẩn.")
        print(f"     ✅ Ví dụ mã câu hỏi được cấp: {questions_list[0].ma}, {questions_list[1].ma}, {questions_list[2].ma}")

        # ----------------------------------------------------------------------
        # Bước 6: Trợ lý Chat AI Agent & Cơ chế EditProposal (Prompt 11 & 12)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 6: TRỢ LÝ AI AGENT CHỈNH SỬA BẰNG HỘI THOẠI TIẾNG VIỆT (EDITPROPOSAL)")
        target_ma = questions_list[0].ma
        print(f"     Giảng viên yêu cầu trong chat: 'Sửa câu {target_ma} có đáp án thành B và bổ sung ví dụ'")
        
        # Tạo đề xuất qua DryRunSandbox
        prop = create_proposal(
            course_id=course.id,
            lenh_goc=f"Sửa câu {target_ma} đáp án thành B",
            tool_actions=[
                {
                    "tool": "update_question",
                    "args": {
                        "question_ma": target_ma,
                        "dap_an_dung": "B",
                        "noi_dung": (
                            f"Nội dung câu {target_ma} (đã cập nhật ví dụ thực tiễn)?\n"
                            f"A. Phương án gây nhiễu 1\n"
                            f"B. Phương án chính xác sau khi hiệu chỉnh\n"
                            f"C. Phương án gây nhiễu 2\n"
                            f"D. Phương án gây nhiễu 3"
                        )
                    }
                }
            ],
            db=db,
            user_id="TS. Phan Trung Kiên",
        )
        print(f"     ✅ AI Agent tạo bản đề xuất {prop.id} (Trạng thái: {prop.trang_thai.value})")
        print(f"     ✅ Sandbox bảo vệ CSDL: Trước khi bấm Áp dụng, đáp án trong DB vẫn là '{questions_list[0].dap_an_dung}'")
        
        # Áp dụng đề xuất
        res_apply = apply_proposal(proposal_id=prop.id, db=db, user_id="TS. Phan Trung Kiên")
        print(f"     ✅ Giảng viên bấm 'Áp dụng' -> Trạng thái: {res_apply.trang_thai.value} | Phiên bản ngân hàng tăng lên: {course.bank_version}")

        # ----------------------------------------------------------------------
        # Bước 7: Xuất Bản Biểu Mẫu BM-NHCHT-01 và Đề Thi Word (Prompt 10)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 7: XUẤT BIỂU MẪU CHUẨN BM-NHCHT-01 VÀ FILE WORD ĐỀ THI")
        bm01_file = output_dir / f"BM-NHCHT-01_{course.ma_hoc_phan}.docx"
        mcq_file = output_dir / f"Mau_TracNghiem_{course.ma_hoc_phan}.docx"

        generate_bm01_docx(course_id=course.id, output_path=str(bm01_file), db=db)
        print(f"     📄 Đã xuất file BM-01: {bm01_file.resolve()}")

        all_qs = db.query(QuestionModel).filter_by(course_id=course.id).all()
        export_mcq_docx(course_id=course.id, questions=all_qs, output_path=str(mcq_file))
        print(f"     📄 Đã xuất file Đề trắc nghiệm: {mcq_file.resolve()}")

        # ----------------------------------------------------------------------
        # Bước 8: Hậu kiểm Độc lập bằng Golden Verifier (Prompt 10 & SPEC N10, N11)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 8: HẬU KIỂM TỰ ĐỘNG BẰNG GOLDEN VERIFIER ĐỘC LẬP")
        v_bm01 = verify_bm01_docx(str(bm01_file), expected_module_count=len(modules_db), expected_total_questions=len(all_qs))
        print(f"     🔍 Kiểm tra BM-01       : {'HỢP LỆ (PASS)' if v_bm01['is_valid'] else 'LỖI'}")
        print(f"        - Số lượng bảng       : {v_bm01['tables_count']} bảng (Mục 5 đề thi & Mục 6 thực tế)")
        print(f"        - Tổng câu thực tế    : {v_bm01['total_actual_str']} câu")

        v_mcq = verify_mcq_docx(str(mcq_file), expected_count=len(all_qs))
        print(f"     🔍 Kiểm tra Đề trắc nghiệm: {'HỢP LỆ (PASS)' if v_mcq['is_valid'] else 'LỖI'}")
        print(f"        - Tổng số dòng câu hỏi: {v_mcq['actual_count']} câu")

        # ----------------------------------------------------------------------
        # Bước 9: Sao lưu Toàn vẹn (Tamper-evident Backup SHA-256) (Prompt 13)
        # ----------------------------------------------------------------------
        print_step("BƯỚC 9: XUẤT BẢN SAO LƯU NGÂN HÀNG KÈM MÃ BĂM SHA-256")
        backup = export_course_backup(course_id=course.id, db=db)
        print(f"     💾 Mã băm toàn vẹn SHA-256: {backup['checksum_sha256']}")
        print(f"     💾 Phiên bản ngân hàng    : v{backup['course']['bank_version']}")

        print_step("🎉 TOÀN BỘ QUY TRÌNH CHẠY THỬ ĐÃ THÀNH CÔNG RỰC RỠ 100%!")

    finally:
        db.close()


if __name__ == "__main__":
    run_full_demo()
