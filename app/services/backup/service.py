"""Course Bank Backup and Restore Service (Prompt 13, SPEC N23, AGENTS.md N4)."""

import hashlib
import json
from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.council import CouncilModel
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel, EditProposalModel
from app.models.question import CriticReportModel, QuestionModel

logger = get_logger(__name__)

BACKUP_SCHEMA_VERSION = "1.0.0"


def export_course_backup(course_id: int, db: Session) -> Dict[str, Any]:
    """Xuất toàn bộ dữ liệu ngân hàng và cấu hình của học phần thành gói backup JSON có mã băm SHA-256."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    # 1. Syllabus
    syllabus_data = None
    if course.syllabus:
        s = course.syllabus
        syllabus_data = {
            "clos": s.clos or [],
            "raw_text": s.raw_text,
            "is_confirmed": s.is_confirmed,
        }

    # 2. Exam Config
    config_data = None
    if course.exam_config:
        c = course.exam_config
        config_data = {
            "hinh_thuc": c.hinh_thuc,
            "thoi_gian_lam_bai_phut": c.thoi_gian_lam_bai_phut,
            "thang_diem": c.thang_diem,
            "trac_nghiem": c.trac_nghiem,
            "tu_luan": c.tu_luan,
            "van_dap": c.van_dap,
            "quy_mo_ngan_hang": c.quy_mo_ngan_hang,
            "tai_lieu_duoc_su_dung": c.tai_lieu_duoc_su_dung,
            "nguon": c.nguon,
            "ly_do_ngoai_le": c.ly_do_ngoai_le,
            "is_confirmed": c.is_confirmed,
        }

    # 3. Modules
    modules_data = [
        {
            "module_code": m.module_code,
            "ten": m.ten,
            "so_tiet": m.so_tiet,
            "clo_ids": m.clo_ids or [],
            "noi_dung": m.noi_dung,
            "ma_kien_thuc": m.ma_kien_thuc,
            "nguon_chuong": m.nguon_chuong or [],
        }
        for m in course.modules
    ]

    # 4. Matrices
    matrices_data = [
        {
            "matrix_type": mat.matrix_type,
            "tong_cau": mat.tong_cau,
            "ti_le_tong": mat.ti_le_tong,
            "rows": mat.rows or [],
            "tong_cot": mat.tong_cot or {},
            "status": mat.status,
        }
        for mat in course.matrices
    ]

    # 5. Council Info
    cn = db.query(CouncilModel).filter_by(course_id=course.id).first()
    council_data = None
    if cn:
        council_data = {
            "giang_vien_bien_soan": cn.giang_vien_bien_soan or [],
            "chu_tich": cn.chu_tich,
            "thu_ky": cn.thu_ky,
            "uy_vien_phan_bien": cn.uy_vien_phan_bien or [],
            "uy_vien": cn.uy_vien or [],
            "so_quyet_dinh": cn.so_quyet_dinh,
            "ngay_quyet_dinh": cn.ngay_quyet_dinh,
            "ngay_nghiem_thu": cn.ngay_nghiem_thu,
            "dia_diem": cn.dia_diem,
        }

    # 6. Questions & Critic Reports
    questions_data = []
    for q in course.questions:
        q_dict: Dict[str, Any] = {
            "ma": q.ma,
            "module_id": q.module_id,
            "clo_ids": q.clo_ids or [],
            "bloom": q.bloom,
            "loai": q.loai,
            "noi_dung": q.noi_dung,
            "phuong_an": q.phuong_an,
            "dap_an_dung": q.dap_an_dung,
            "co_dinh": q.co_dinh,
            "loai_cau": q.loai_cau,
            "giai_thich": q.giai_thich,
            "diem": q.diem,
            "huong_dan_cham": q.huong_dan_cham,
            "source_refs": q.source_refs or [],
            "status": q.status,
            "is_locked": q.is_locked,
        }
        if q.critic_report:
            cr = q.critic_report
            q_dict["critic_report"] = {
                "dap_an_hop_ly": cr.dap_an_hop_ly,
                "khong_trung": cr.khong_trung,
                "dung_bloom": cr.dung_bloom,
                "cau_truc": cr.cau_truc,
                "so_vong_sua": cr.so_vong_sua,
                "is_overall_pass": cr.is_overall_pass,
            }
        questions_data.append(q_dict)

    # 7. Edit Proposals
    proposals = db.query(EditProposalModel).filter_by(course_id=course_id).all()
    proposals_data = [
        {
            "id": p.id,
            "lenh_goc": p.lenh_goc,
            "pham_vi": p.pham_vi,
            "thao_tac": p.thao_tac or [],
            "diff": p.diff or {},
            "canh_bao": p.canh_bao or [],
            "critic": p.critic or {},
            "before_snapshot": p.before_snapshot or {},
            "trang_thai": p.trang_thai,
            "nguoi_dung": p.nguoi_dung,
        }
        for p in proposals
    ]

    # 8. Audit Logs
    audit_logs = db.query(AuditLogModel).filter_by(course_id=course_id).all()
    audit_data = [
        {
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "action": a.action,
            "before_state": a.before_state,
            "after_state": a.after_state,
            "user_id": a.user_id,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in audit_logs
    ]

    payload = {
        "schema_version": BACKUP_SCHEMA_VERSION,
        "exported_at": datetime.utcnow().isoformat(),
        "course": {
            "ma_hoc_phan": course.ma_hoc_phan,
            "ten_hoc_phan": course.ten_hoc_phan,
            "so_tin_chi": course.so_tin_chi,
            "doi_tuong": course.doi_tuong,
            "bank_version": getattr(course, "bank_version", 1),
        },
        "syllabus": syllabus_data,
        "exam_config": config_data,
        "modules": modules_data,
        "matrices": matrices_data,
        "council": council_data,
        "questions": questions_data,
        "proposals": proposals_data,
        "audit_logs": audit_data,
    }

    # Tính toán SHA-256 Checksum bảo đảm tính toàn vẹn
    dump_str = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    checksum = hashlib.sha256(dump_str.encode("utf-8")).hexdigest()
    payload["checksum_sha256"] = checksum

    logger.info("Đã xuất backup cho học phần %d (%s) với %d câu hỏi, SHA-256: %s", course_id, course.ma_hoc_phan, len(questions_data), checksum[:12])
    return payload


def restore_course_backup(
    backup_data: Dict[str, Any],
    db: Session,
    user_id: str = "admin",
) -> CourseModel:
    """
    Khôi phục hoặc tạo mới học phần từ gói dữ liệu backup.
    Bảo đảm tính toàn vẹn (Checksum check) và thực thi trong một transaction nguyên tử duy nhất.
    """
    # 1. Kiểm tra tính toàn vẹn dữ liệu
    recorded_checksum = backup_data.get("checksum_sha256")
    if not recorded_checksum:
        raise AQBBException(code="INVALID_BACKUP_PACKAGE", message="Gói backup thiếu mã checksum_sha256.")

    data_to_verify = dict(backup_data)
    data_to_verify.pop("checksum_sha256", None)
    computed_str = json.dumps(data_to_verify, sort_keys=True, ensure_ascii=False)
    computed_checksum = hashlib.sha256(computed_str.encode("utf-8")).hexdigest()

    if computed_checksum != recorded_checksum:
        raise AQBBException(
            code="CHECKSUM_MISMATCH",
            message="Tính toàn vẹn của tệp backup bị xâm phạm (Mã băm SHA-256 không khớp). Tệp có thể đã bị sửa đổi trái phép.",
        )

    course_info = backup_data.get("course", {})
    ma_hp = course_info.get("ma_hoc_phan")
    if not ma_hp:
        raise AQBBException(code="MISSING_COURSE_CODE", message="Dữ liệu backup thiếu mã học phần.")

    try:
        # 2. Tìm hoặc tạo mới Course
        course = db.query(CourseModel).filter_by(ma_hoc_phan=ma_hp).first()
        if not course:
            course = CourseModel(
                ma_hoc_phan=ma_hp,
                ten_hoc_phan=course_info.get("ten_hoc_phan", ""),
                so_tin_chi=course_info.get("so_tin_chi", 3),
                doi_tuong=course_info.get("doi_tuong", "Đại học chính quy"),
                bank_version=course_info.get("bank_version", 1),
            )
            db.add(course)
            db.flush()
        else:
            # Cập nhật thông tin cơ bản
            course.ten_hoc_phan = course_info.get("ten_hoc_phan", course.ten_hoc_phan)
            course.so_tin_chi = course_info.get("so_tin_chi", course.so_tin_chi)
            course.bank_version = course_info.get("bank_version", course.bank_version)

        # 3. Khôi phục Syllabus
        if backup_data.get("syllabus"):
            s_data = backup_data["syllabus"]
            if not course.syllabus:
                course.syllabus = SyllabusModel(course_id=course.id)
            course.syllabus.clos = s_data.get("clos", [])
            course.syllabus.raw_text = s_data.get("raw_text", "")
            course.syllabus.is_confirmed = s_data.get("is_confirmed", 0)

        # 4. Khôi phục Exam Config
        if backup_data.get("exam_config"):
            c_data = backup_data["exam_config"]
            if not course.exam_config:
                course.exam_config = ExamConfigModel(course_id=course.id)
            for k, v in c_data.items():
                if hasattr(course.exam_config, k):
                    setattr(course.exam_config, k, v)

        # 5. Khôi phục Modules
        if backup_data.get("modules"):
            # Xóa các module cũ
            db.query(ModuleModel).filter_by(course_id=course.id).delete()
            for m_dict in backup_data["modules"]:
                mod = ModuleModel(course_id=course.id, **m_dict)
                db.add(mod)

        # 6. Khôi phục Matrices
        if backup_data.get("matrices"):
            db.query(MatrixModel).filter_by(course_id=course.id).delete()
            for mat_dict in backup_data["matrices"]:
                mat = MatrixModel(course_id=course.id, **mat_dict)
                db.add(mat)

        # 7. Khôi phục Council
        if backup_data.get("council"):
            cn_data = backup_data["council"]
            cn_obj = db.query(CouncilModel).filter_by(course_id=course.id).first()
            if not cn_obj:
                cn_obj = CouncilModel(course_id=course.id)
                db.add(cn_obj)
            for k, v in cn_data.items():
                if hasattr(cn_obj, k):
                    setattr(cn_obj, k, v)

        # 8. Khôi phục Questions & Critic Reports
        if backup_data.get("questions"):
            db.query(QuestionModel).filter_by(course_id=course.id).delete()
            db.flush()
            for q_dict in backup_data["questions"]:
                cr_data = q_dict.pop("critic_report", None)
                q = QuestionModel(course_id=course.id, **q_dict)
                db.add(q)
                db.flush()
                if cr_data:
                    cr = CriticReportModel(question_id=q.id, **cr_data)
                    db.add(cr)

        # 9. Ghi Audit Log khôi phục
        audit = AuditLogModel(
            course_id=course.id,
            entity_type="backup_restore",
            entity_id=ma_hp,
            action="restore_course",
            before_state={"status": "before_restore"},
            after_state={"checksum": recorded_checksum, "questions_count": len(backup_data.get("questions", []))},
            user_id=user_id,
        )
        db.add(audit)
        db.commit()

        logger.info("Đã khôi phục thành công học phần %s (ID: %d) từ backup.", ma_hp, course.id)
        return course

    except Exception as e:
        db.rollback()
        logger.error("Lỗi trong quá trình khôi phục học phần %s: %s", ma_hp, str(e), exc_info=True)
        raise e

