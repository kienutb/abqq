"""Course Bank Backup and Restore Service (Prompt 13, SPEC N23, AGENTS.md N4)."""

from datetime import datetime
import hashlib
import importlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import uuid
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.database import Base
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.council import CouncilModel
from app.models.course import CourseModel, SyllabusModel
from app.models.material import MaterialChunkModel, MaterialModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel, EditProposalModel
from app.models.question import CriticReportModel, QuestionModel
from app.services.material.retriever import invalidate_course_material_index

logger = get_logger(__name__)

BACKUP_SCHEMA_VERSION = "2.0.0"

_COURSE_FIELDS = {"ten_hoc_phan", "so_tin_chi", "doi_tuong", "bank_version", "version_label", "bloom_distribution"}
_SYLLABUS_FIELDS = {"clos", "raw_text", "is_confirmed", "hinh_thuc_thi", "thoi_gian_thi_phut", "warnings", "parser_version"}
_EXAM_CONFIG_FIELDS = {
    "hinh_thuc", "thoi_gian_lam_bai_phut", "thang_diem", "trac_nghiem",
    "tu_luan", "van_dap", "quy_mo_ngan_hang", "tai_lieu_duoc_su_dung",
    "nguon", "ly_do_ngoai_le", "is_confirmed",
}
_MODULE_FIELDS = {"module_code", "ten", "so_tiet", "clo_ids", "noi_dung", "ma_kien_thuc", "nguon_chuong"}
_MATRIX_FIELDS = {"matrix_type", "tong_cau", "ti_le_tong", "rows", "tong_cot", "status"}
_COUNCIL_FIELDS = {
    "giang_vien_bien_soan", "chu_tich", "thu_ky", "uy_vien_phan_bien",
    "uy_vien", "so_quyet_dinh", "ngay_quyet_dinh", "ngay_nghiem_thu", "dia_diem", "is_confirmed",
}
_QUESTION_FIELDS = {
    "ma", "module_id", "clo_ids", "bloom", "loai", "noi_dung",
    "phuong_an", "dap_an_dung", "co_dinh", "loai_cau", "giai_thich",
    "diem", "huong_dan_cham", "source_refs", "status", "is_locked", "needs_regen",
}
_CRITIC_FIELDS = {
    "dap_an_hop_ly", "khong_trung", "dung_bloom", "cau_truc", "so_vong_sua", "is_overall_pass",
}
_MATERIAL_FIELDS = {"file_name", "file_path", "file_type", "file_size_bytes", "file_hash", "total_chunks"}
_CHUNK_FIELDS = {"chunk_id", "file_name", "page_or_slide", "text", "module_id", "clo_ids", "needs_review", "chunk_hash", "embedding"}
_PROPOSAL_FIELDS = {
    "id", "lenh_goc", "pham_vi", "thao_tac", "diff", "canh_bao", "critic",
    "before_snapshot", "trang_thai", "nguoi_dung", "applied_at",
    "requires_large_batch_confirm", "affected_question_count",
}
_AUDIT_FIELDS = {"entity_type", "entity_id", "action", "before_state", "after_state", "user_id", "created_at"}
_BM02_FIELDS = {
    "reviewer_user_id", "reviewer_name", "reviewer_unit", "reviewer_role_label",
    "nhan_xet_2_1", "nhan_xet_2_2", "nhan_xet_2_3", "nhan_xet_2_4", "nhan_xet_2_5",
    "diem_tc1", "diem_tc2", "diem_tc3", "diem_tc4", "diem_tc5", "tong_diem",
    "noi_dung_chinh_sua", "danh_gia_chung", "ngay_ky", "trang_thai",
}
_BM03_FIELDS = {
    "thoi_gian_hop", "dia_diem", "nhan_xet_6_1", "nhan_xet_6_2", "nhan_xet_6_3",
    "nhan_xet_6_4", "nhan_xet_6_5", "diem_tb_tc1", "diem_tb_tc2", "diem_tb_tc3",
    "diem_tb_tc4", "diem_tb_tc5", "tong_diem_tb", "source_review_count",
    "is_manual_override", "override_reason", "noi_dung_chinh_sua", "ket_luan",
    "ngay_ky", "trang_thai",
}
_BM04_FIELDS = {"items", "trang_thai_duyet", "ngay_ky"}


def _get_model_by_tablename(tablename: str) -> Optional[Any]:
    """Tra cứu ORM model theo tên bảng (an toàn khi model v2 của AG-W1 chưa merge)."""
    try:
        importlib.import_module("app.models.acceptance")
    except ImportError:
        pass
    try:
        importlib.import_module("app.models.user")
    except ImportError:
        pass

    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if getattr(cls, "__tablename__", None) == tablename:
            return cls
    return None


def _table_exists_in_db(db: Session, tablename: str) -> bool:
    try:
        conn = db.connection()
        return inspect(conn).has_table(tablename)
    except Exception:
        return False


def _filter_whitelist(src: Dict[str, Any], allowed: Set[str], model_cls: Optional[Any] = None) -> Dict[str, Any]:
    """Chỉ giữ lại các trường nằm trong whitelist và tồn tại trên model (chống mass assignment)."""
    out: Dict[str, Any] = {}
    for k, v in src.items():
        if k not in allowed:
            continue
        if model_cls is not None and not hasattr(model_cls, k):
            continue
        out[k] = v
    return out


def _parse_iso_dt(val: Any) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, str) and val.strip():
        try:
            return datetime.fromisoformat(val.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _resolve_valid_user_id(db: Session, raw_user_id: Any, username_hint: Optional[str] = None) -> Optional[int]:
    """Kiểm tra và ánh xạ user_id FK hợp lệ trong bảng users (null nếu không tồn tại để tránh lỗi PRAGMA foreign_keys=ON)."""
    user_cls = _get_model_by_tablename("users")
    if user_cls is None or not _table_exists_in_db(db, "users"):
        return None
    if raw_user_id is not None:
        try:
            uid = int(raw_user_id)
            exists = db.query(user_cls).filter_by(id=uid).first()
            if exists is not None:
                return uid
        except (TypeError, ValueError):
            pass
    if username_hint:
        by_name = db.query(user_cls).filter_by(username=str(username_hint)).first()
        if by_name is not None:
            return int(by_name.id)
    return None


def export_course_backup(course_id: int, db: Session) -> Dict[str, Any]:
    """Xuất toàn bộ dữ liệu ngân hàng, tài liệu, đề xuất, nhật ký và nghiệm thu thành gói backup JSON có mã băm SHA-256."""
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
            "warnings": s.warnings or [],
            "parser_version": s.parser_version,
        }
        if hasattr(s, "hinh_thuc_thi"):
            syllabus_data["hinh_thuc_thi"] = getattr(s, "hinh_thuc_thi", None)
        if hasattr(s, "thoi_gian_thi_phut"):
            syllabus_data["thoi_gian_thi_phut"] = getattr(s, "thoi_gian_thi_phut", None)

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
            "is_confirmed": cn.is_confirmed,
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
            "needs_regen": bool(getattr(q, "needs_regen", False)),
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

    # 7. Materials & Chunks
    materials_records = db.query(MaterialModel).filter_by(course_id=course_id).order_by(MaterialModel.id.asc()).all()
    materials_data = []
    for mat in materials_records:
        chunks_recs = (
            db.query(MaterialChunkModel)
            .filter_by(course_id=course_id, material_id=mat.id)
            .order_by(MaterialChunkModel.id.asc())
            .all()
        )
        materials_data.append({
            "file_name": mat.file_name,
            "file_path": mat.file_path,
            "file_type": mat.file_type,
            "file_size_bytes": mat.file_size_bytes,
            "file_hash": mat.file_hash,
            "total_chunks": mat.total_chunks,
            "chunks": [
                {
                    "chunk_id": ch.chunk_id,
                    "file_name": ch.file_name,
                    "page_or_slide": ch.page_or_slide,
                    "text": ch.text,
                    "module_id": ch.module_id,
                    "clo_ids": ch.clo_ids or [],
                    "needs_review": bool(ch.needs_review),
                    "chunk_hash": ch.chunk_hash,
                    "embedding": ch.embedding,
                }
                for ch in chunks_recs
            ],
        })

    # 8. Edit Proposals
    proposals = db.query(EditProposalModel).filter_by(course_id=course_id).all()
    proposals_data = []
    for p in proposals:
        p_item: Dict[str, Any] = {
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
        if hasattr(p, "applied_at"):
            ap = getattr(p, "applied_at", None)
            p_item["applied_at"] = ap.isoformat() if ap else None
        if hasattr(p, "requires_large_batch_confirm"):
            p_item["requires_large_batch_confirm"] = bool(getattr(p, "requires_large_batch_confirm", False))
        if hasattr(p, "affected_question_count"):
            p_item["affected_question_count"] = int(getattr(p, "affected_question_count", 0) or 0)
        proposals_data.append(p_item)

    # 9. Audit Logs
    audit_logs = db.query(AuditLogModel).filter_by(course_id=course_id).order_by(AuditLogModel.id.asc()).all()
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

    # 10. Acceptance Records (BM-02, BM-03, BM-04) nếu bảng tồn tại
    acceptance_data: Dict[str, Any] = {"reviews": [], "minutes": None, "revision_report": None}
    bm02_cls = _get_model_by_tablename("council_reviews_bm02")
    if bm02_cls is not None and _table_exists_in_db(db, "council_reviews_bm02"):
        reviews = db.query(bm02_cls).filter_by(course_id=course_id).order_by(bm02_cls.id.asc()).all()
        acceptance_data["reviews"] = [
            {k: getattr(r, k) for k in _BM02_FIELDS if hasattr(r, k)}
            for r in reviews
        ]

    bm03_cls = _get_model_by_tablename("council_minutes_bm03")
    if bm03_cls is not None and _table_exists_in_db(db, "council_minutes_bm03"):
        minutes = db.query(bm03_cls).filter_by(course_id=course_id).first()
        if minutes:
            acceptance_data["minutes"] = {k: getattr(minutes, k) for k in _BM03_FIELDS if hasattr(minutes, k)}

    bm04_cls = _get_model_by_tablename("revision_reports_bm04")
    if bm04_cls is not None and _table_exists_in_db(db, "revision_reports_bm04"):
        rev_rep = db.query(bm04_cls).filter_by(course_id=course_id).first()
        if rev_rep:
            acceptance_data["revision_report"] = {k: getattr(rev_rep, k) for k in _BM04_FIELDS if hasattr(rev_rep, k)}

    course_payload: Dict[str, Any] = {
        "ma_hoc_phan": course.ma_hoc_phan,
        "ten_hoc_phan": course.ten_hoc_phan,
        "so_tin_chi": course.so_tin_chi,
        "doi_tuong": course.doi_tuong,
        "bank_version": getattr(course, "bank_version", 1),
    }
    if hasattr(course, "bloom_distribution"):
        course_payload["bloom_distribution"] = getattr(course, "bloom_distribution", None)

    payload: Dict[str, Any] = {
        "schema_version": BACKUP_SCHEMA_VERSION,
        "exported_at": datetime.utcnow().isoformat(),
        "course": course_payload,
        "syllabus": syllabus_data,
        "exam_config": config_data,
        "modules": modules_data,
        "matrices": matrices_data,
        "council": council_data,
        "questions": questions_data,
        "materials": materials_data,
        "proposals": proposals_data,
        "audit_logs": audit_data,
        "acceptance": acceptance_data,
    }

    dump_str = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    checksum = hashlib.sha256(dump_str.encode("utf-8")).hexdigest()
    payload["checksum_sha256"] = checksum

    logger.info(
        "Đã xuất backup cho học phần %d (%s) với %d câu hỏi, %d tài liệu, SHA-256: %s",
        course_id,
        course.ma_hoc_phan,
        len(questions_data),
        len(materials_data),
        checksum[:12],
    )
    return payload


def restore_course_backup(
    backup_data: Dict[str, Any],
    db: Session,
    user_id: str = "admin",
) -> CourseModel:
    """Khôi phục nguyên tử học phần từ gói backup (không mutate dict đầu vào, whitelist chặt, an toàn FK)."""
    if not isinstance(backup_data, dict):
        raise AQBBException(
            code="BACKUP_TAMPERED",
            message="Dữ liệu backup không đúng định dạng JSON object.",
            status_code=400,
        )

    recorded_checksum = backup_data.get("checksum_sha256")
    if not recorded_checksum:
        raise AQBBException(
            code="BACKUP_TAMPERED",
            message="Gói backup thiếu mã checksum_sha256.",
            status_code=400,
        )

    # Tạo bản sao nông ở mức khóa gốc để xác thực checksum mà tuyệt đối không làm biến đổi backup_data
    data_to_verify = {k: v for k, v in backup_data.items() if k != "checksum_sha256"}
    computed_str = json.dumps(data_to_verify, sort_keys=True, ensure_ascii=False)
    computed_checksum = hashlib.sha256(computed_str.encode("utf-8")).hexdigest()

    if computed_checksum != recorded_checksum:
        raise AQBBException(
            code="BACKUP_TAMPERED",
            message="Tính toàn vẹn của tệp backup bị xâm phạm (Mã băm SHA-256 không khớp). Tệp có thể đã bị sửa đổi trái phép.",
            status_code=400,
        )

    course_info = backup_data.get("course") or {}
    if not isinstance(course_info, dict):
        raise AQBBException(code="MISSING_COURSE_CODE", message="Dữ liệu backup thiếu thông tin học phần.", status_code=400)
    ma_hp = course_info.get("ma_hoc_phan")
    if not ma_hp:
        raise AQBBException(code="MISSING_COURSE_CODE", message="Dữ liệu backup thiếu mã học phần.", status_code=400)

    try:
        # 1. Tìm hoặc tạo mới CourseModel theo whitelist
        course_fields = _filter_whitelist(course_info, _COURSE_FIELDS, CourseModel)
        target_ver = int(course_fields.get("bank_version") or 1)
        course = db.query(CourseModel).filter_by(ma_hoc_phan=ma_hp, bank_version=target_ver).first()
        if not course:
            course = CourseModel(
                ma_hoc_phan=ma_hp,
                ten_hoc_phan=course_fields.get("ten_hoc_phan", ""),
                so_tin_chi=int(course_fields.get("so_tin_chi") or 3),
                doi_tuong=course_fields.get("doi_tuong"),
                bank_version=target_ver,
                version_label=course_fields.get("version_label"),
            )
            if hasattr(course, "bloom_distribution") and "bloom_distribution" in course_fields:
                setattr(course, "bloom_distribution", course_fields["bloom_distribution"])
            db.add(course)
            db.flush()
        else:
            for k, v in course_fields.items():
                setattr(course, k, v)

        # 2. Dọn sạch toàn bộ dữ liệu phụ thuộc cũ trước khi khôi phục (bảo toàn khóa ngoại SQLite)
        old_q_ids = [
            qid for (qid,) in db.query(QuestionModel.id).filter_by(course_id=course.id).all()
        ]
        if old_q_ids:
            db.query(CriticReportModel).filter(CriticReportModel.question_id.in_(old_q_ids)).delete(synchronize_session=False)
        db.query(QuestionModel).filter_by(course_id=course.id).delete(synchronize_session=False)
        db.query(MaterialChunkModel).filter_by(course_id=course.id).delete(synchronize_session=False)
        db.query(MaterialModel).filter_by(course_id=course.id).delete(synchronize_session=False)
        db.query(ModuleModel).filter_by(course_id=course.id).delete(synchronize_session=False)
        db.query(MatrixModel).filter_by(course_id=course.id).delete(synchronize_session=False)
        db.query(EditProposalModel).filter_by(course_id=course.id).delete(synchronize_session=False)
        db.query(AuditLogModel).filter_by(course_id=course.id).delete(synchronize_session=False)

        for tbl_name in ("council_reviews_bm02", "council_minutes_bm03", "revision_reports_bm04"):
            acc_cls = _get_model_by_tablename(tbl_name)
            if acc_cls is not None and _table_exists_in_db(db, tbl_name):
                db.query(acc_cls).filter_by(course_id=course.id).delete(synchronize_session=False)
        db.flush()
        course_id_val = course.id
        db.expire_all()
        course = db.query(CourseModel).filter_by(id=course_id_val).one()

        # 3. Khôi phục Syllabus
        if isinstance(backup_data.get("syllabus"), dict):
            s_clean = _filter_whitelist(backup_data["syllabus"], _SYLLABUS_FIELDS, SyllabusModel)
            if not course.syllabus:
                course.syllabus = SyllabusModel(course_id=course.id)
            for k, v in s_clean.items():
                setattr(course.syllabus, k, v)

        # 4. Khôi phục Exam Config
        if isinstance(backup_data.get("exam_config"), dict):
            c_clean = _filter_whitelist(backup_data["exam_config"], _EXAM_CONFIG_FIELDS, ExamConfigModel)
            if not course.exam_config:
                course.exam_config = ExamConfigModel(
                    course_id=course.id,
                    hinh_thuc=c_clean.get("hinh_thuc", "trac_nghiem"),
                    quy_mo_ngan_hang=c_clean.get("quy_mo_ngan_hang") or {},
                )
            for k, v in c_clean.items():
                setattr(course.exam_config, k, v)

        # 5. Khôi phục Modules
        for m_dict in (backup_data.get("modules") or []):
            if not isinstance(m_dict, dict):
                continue
            m_clean = _filter_whitelist(m_dict, _MODULE_FIELDS, ModuleModel)
            if "module_code" in m_clean and "ten" in m_clean:
                db.add(ModuleModel(course_id=course.id, **m_clean))

        # 6. Khôi phục Matrices
        for mat_dict in (backup_data.get("matrices") or []):
            if not isinstance(mat_dict, dict):
                continue
            mat_clean = _filter_whitelist(mat_dict, _MATRIX_FIELDS, MatrixModel)
            if "matrix_type" in mat_clean:
                db.add(MatrixModel(course_id=course.id, **mat_clean))

        # 7. Khôi phục Council
        if isinstance(backup_data.get("council"), dict):
            cn_clean = _filter_whitelist(backup_data["council"], _COUNCIL_FIELDS, CouncilModel)
            cn_obj = db.query(CouncilModel).filter_by(course_id=course.id).first()
            if not cn_obj:
                cn_obj = CouncilModel(course_id=course.id)
                db.add(cn_obj)
            for k, v in cn_clean.items():
                # Tương thích nếu cột DB là String(255) nhưng dữ liệu backup là dict CouncilPerson
                if k in {"chu_tich", "thu_ky"} and isinstance(v, dict):
                    col_prop = getattr(CouncilModel, k, None)
                    col_type_name = type(col_prop.property.columns[0].type).__name__ if col_prop is not None else "String"
                    if "JSON" not in col_type_name.upper():
                        v = json.dumps(v, ensure_ascii=False)
                setattr(cn_obj, k, v)

        # 8. Khôi phục Questions & Critic Reports (copy trước khi pop để không mutate input!)
        for q_dict in (backup_data.get("questions") or []):
            if not isinstance(q_dict, dict):
                continue
            cr_raw = q_dict.get("critic_report")
            q_clean = _filter_whitelist(q_dict, _QUESTION_FIELDS, QuestionModel)
            if "ma" not in q_clean or "noi_dung" not in q_clean:
                continue
            q = QuestionModel(course_id=course.id, **q_clean)
            db.add(q)
            db.flush()
            if isinstance(cr_raw, dict):
                cr_clean = _filter_whitelist(cr_raw, _CRITIC_FIELDS, CriticReportModel)
                if {"dap_an_hop_ly", "khong_trung", "dung_bloom", "cau_truc"}.issubset(cr_clean.keys()):
                    db.add(CriticReportModel(question_id=q.id, **cr_clean))

        # 9. Khôi phục Materials & Chunks (xử lý an toàn nếu file vật lý không tồn tại trên đĩa)
        for mat_dict in (backup_data.get("materials") or []):
            if not isinstance(mat_dict, dict):
                continue
            mat_clean = _filter_whitelist(mat_dict, _MATERIAL_FIELDS, MaterialModel)
            if "file_name" not in mat_clean:
                continue
            raw_path = str(mat_clean.get("file_path") or "")
            if raw_path and not Path(raw_path).exists():
                logger.info(
                    "Tệp tài liệu '%s' (%s) không có mặt trên đĩa khi khôi phục; giữ metadata và chunks DB.",
                    mat_clean["file_name"],
                    raw_path,
                )
            mat_obj = MaterialModel(
                course_id=course.id,
                file_name=mat_clean.get("file_name", "material"),
                file_path=raw_path,
                file_type=mat_clean.get("file_type", "pdf"),
                file_size_bytes=int(mat_clean.get("file_size_bytes") or 0),
                file_hash=mat_clean.get("file_hash", ""),
                total_chunks=int(mat_clean.get("total_chunks") or 0),
            )
            db.add(mat_obj)
            db.flush()

            chunks_list = mat_dict.get("chunks") or []
            for ch_dict in chunks_list:
                if not isinstance(ch_dict, dict):
                    continue
                ch_clean = _filter_whitelist(ch_dict, _CHUNK_FIELDS, MaterialChunkModel)
                if "chunk_id" not in ch_clean or "text" not in ch_clean:
                    continue
                db.add(MaterialChunkModel(
                    course_id=course.id,
                    material_id=mat_obj.id,
                    chunk_id=ch_clean["chunk_id"],
                    file_name=ch_clean.get("file_name", mat_obj.file_name),
                    page_or_slide=str(ch_clean.get("page_or_slide", "")),
                    text=ch_clean["text"],
                    module_id=ch_clean.get("module_id"),
                    clo_ids=ch_clean.get("clo_ids") or [],
                    needs_review=bool(ch_clean.get("needs_review", False)),
                    chunk_hash=ch_clean.get("chunk_hash", ""),
                    embedding=ch_clean.get("embedding"),
                ))

        # 10. Khôi phục EditProposals
        for p_dict in (backup_data.get("proposals") or []):
            if not isinstance(p_dict, dict):
                continue
            p_clean = _filter_whitelist(p_dict, _PROPOSAL_FIELDS, EditProposalModel)
            if "applied_at" in p_clean:
                p_clean["applied_at"] = _parse_iso_dt(p_clean["applied_at"])
            prop_id = str(p_clean.get("id") or uuid.uuid4())
            # Tránh đụng PK nếu proposal id đang thuộc học phần khác
            if db.query(EditProposalModel).filter_by(id=prop_id).first() is not None:
                prop_id = f"{prop_id}_r{course.id}_{uuid.uuid4().hex[:6]}"
            p_clean["id"] = prop_id
            db.add(EditProposalModel(course_id=course.id, **p_clean))

        # 11. Khôi phục AuditLogs
        for a_dict in (backup_data.get("audit_logs") or []):
            if not isinstance(a_dict, dict):
                continue
            a_clean = _filter_whitelist(a_dict, _AUDIT_FIELDS, AuditLogModel)
            if "created_at" in a_clean:
                dt_val = _parse_iso_dt(a_clean["created_at"])
                if dt_val is not None:
                    a_clean["created_at"] = dt_val
                else:
                    a_clean.pop("created_at", None)
            if "entity_type" in a_clean and "entity_id" in a_clean and "action" in a_clean:
                db.add(AuditLogModel(course_id=course.id, **a_clean))

        # 12. Khôi phục Acceptance (BM-02, BM-03, BM-04) an toàn FK
        acc_data = backup_data.get("acceptance")
        if isinstance(acc_data, dict):
            bm02_cls = _get_model_by_tablename("council_reviews_bm02")
            if bm02_cls is not None and _table_exists_in_db(db, "council_reviews_bm02"):
                for rev_dict in (acc_data.get("reviews") or []):
                    if not isinstance(rev_dict, dict):
                        continue
                    r_clean = _filter_whitelist(rev_dict, _BM02_FIELDS, bm02_cls)
                    if "reviewer_user_id" in r_clean:
                        r_clean["reviewer_user_id"] = _resolve_valid_user_id(
                            db,
                            r_clean["reviewer_user_id"],
                            username_hint=rev_dict.get("reviewer_username"),
                        )
                    db.add(bm02_cls(course_id=course.id, **r_clean))

            bm03_cls = _get_model_by_tablename("council_minutes_bm03")
            if bm03_cls is not None and _table_exists_in_db(db, "council_minutes_bm03") and isinstance(acc_data.get("minutes"), dict):
                m_clean = _filter_whitelist(acc_data["minutes"], _BM03_FIELDS, bm03_cls)
                db.add(bm03_cls(course_id=course.id, **m_clean))

            bm04_cls = _get_model_by_tablename("revision_reports_bm04")
            if bm04_cls is not None and _table_exists_in_db(db, "revision_reports_bm04") and isinstance(acc_data.get("revision_report"), dict):
                r4_clean = _filter_whitelist(acc_data["revision_report"], _BM04_FIELDS, bm04_cls)
                db.add(bm04_cls(course_id=course.id, **r4_clean))

        # 13. Ghi Audit Log khôi phục
        audit = AuditLogModel(
            course_id=course.id,
            entity_type="backup_restore",
            entity_id=ma_hp,
            action="restore_course",
            before_state={"status": "before_restore"},
            after_state={
                "checksum": recorded_checksum,
                "questions_count": len(backup_data.get("questions") or []),
                "materials_count": len(backup_data.get("materials") or []),
            },
            user_id=user_id,
        )
        db.add(audit)
        db.commit()
        db.refresh(course)

        invalidate_course_material_index(course.id)
        logger.info("Đã khôi phục thành công học phần %s (ID: %d) từ backup.", ma_hp, course.id)
        return course

    except Exception as e:
        db.rollback()
        logger.error("Lỗi trong quá trình khôi phục học phần %s: %s", ma_hp, str(e), exc_info=True)
        raise e
