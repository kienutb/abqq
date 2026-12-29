"""Dashboard routes for system-wide statistics, course bank overview, and course state."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.security import get_current_user, require_course_role, require_roles
from app.models.acceptance import (
    AgentChatMessageModel,
    CouncilMinutesBM03Model,
    CouncilReviewBM02Model,
    RevisionReportBM04Model,
)
from app.models.council import CouncilModel
from app.models.course import CourseModel, SyllabusModel
from app.models.material import MaterialChunkModel, MaterialModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel, EditProposalModel
from app.models.question import QuestionModel
from app.models.user import CourseMemberModel, UserModel
from app.services.ingestion.service import get_syllabus_by_course_id
from app.services.matrix.service import get_matrices_for_course

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])


def _format_exam_format_vn(hinh_thuc: Optional[str]) -> str:
    """Chuyển đổi mã hình thức thi sang tiếng Việt chuẩn."""
    if not hinh_thuc:
        return "Chưa thiết lập"
    mapping = {
        "trac_nghiem": "Trắc nghiệm",
        "tu_luan": "Tự luận",
        "tn_ket_hop_tl": "TN kết hợp TL",
        "van_dap": "Vấn đáp",
    }
    return mapping.get(hinh_thuc, hinh_thuc)


@router.get("/stats", status_code=status.HTTP_200_OK)
def get_dashboard_stats(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Cung cấp số liệu thống kê tổng hợp và danh sách học phần theo phân quyền truy cập."""
    if current_user.role == "admin":
        courses = db.query(CourseModel).order_by(CourseModel.updated_at.desc(), CourseModel.id.desc()).all()
    else:
        member_course_ids = [
            row[0]
            for row in db.query(CourseMemberModel.course_id)
            .filter(CourseMemberModel.user_id == current_user.id)
            .distinct()
            .all()
        ]
        if member_course_ids:
            courses = (
                db.query(CourseModel)
                .filter(CourseModel.id.in_(member_course_ids))
                .order_by(CourseModel.updated_at.desc(), CourseModel.id.desc())
                .all()
            )
        else:
            courses = []

    courses_data: List[Dict[str, Any]] = []
    total_questions = 0
    total_approved = 0
    accessible_ids = [c.id for c in courses]
    version_counts: Dict[str, int] = {}
    for c in courses:
        version_counts[c.ma_hoc_phan] = version_counts.get(c.ma_hoc_phan, 0) + 1

    for c in courses:
        q_count = db.query(QuestionModel).filter_by(course_id=c.id).count()
        app_count = db.query(QuestionModel).filter_by(course_id=c.id, status="approved").count()
        total_questions += q_count
        total_approved += app_count

        exam_cfg = c.exam_config
        hinh_thuc_raw = exam_cfg.hinh_thuc if exam_cfg else None
        hinh_thuc_label = _format_exam_format_vn(hinh_thuc_raw)
        thoi_gian = exam_cfg.thoi_gian_lam_bai_phut if exam_cfg else 60

        so_cau_moi_de = 0
        quy_mo_ngan_hang = 0
        if exam_cfg:
            tn_cfg = exam_cfg.trac_nghiem if isinstance(exam_cfg.trac_nghiem, dict) else {}
            tl_cfg = exam_cfg.tu_luan if isinstance(exam_cfg.tu_luan, dict) else {}
            vd_cfg = exam_cfg.van_dap if isinstance(exam_cfg.van_dap, dict) else {}
            qm_cfg = exam_cfg.quy_mo_ngan_hang if isinstance(exam_cfg.quy_mo_ngan_hang, dict) else {}

            tn_count = int(tn_cfg.get("so_cau_moi_de") or 0)
            tl_count = int(tl_cfg.get("so_cau_moi_de") or tl_cfg.get("so_cau") or 0)
            vd_count = int(vd_cfg.get("so_cau_moi_phieu") or vd_cfg.get("so_cau_hoi") or 0)

            if hinh_thuc_raw == "trac_nghiem":
                so_cau_moi_de = tn_count
                quy_mo_ngan_hang = int(qm_cfg.get("trac_nghiem") or 0)
            elif hinh_thuc_raw == "tu_luan":
                so_cau_moi_de = tl_count
                quy_mo_ngan_hang = int(qm_cfg.get("tu_luan") or 0)
            elif hinh_thuc_raw == "tn_ket_hop_tl":
                so_cau_moi_de = tn_count + tl_count
                quy_mo_ngan_hang = int(qm_cfg.get("trac_nghiem") or 0) + int(qm_cfg.get("tu_luan") or 0)
            elif hinh_thuc_raw == "van_dap":
                so_cau_moi_de = vd_count
                quy_mo_ngan_hang = int(qm_cfg.get("van_dap") or 0)
                if vd_cfg and (not thoi_gian) and ("chuan_bi_phut" in vd_cfg or "tra_loi_phut" in vd_cfg):
                    thoi_gian = int(vd_cfg.get("chuan_bi_phut", 15)) + int(vd_cfg.get("tra_loi_phut", 10))
            else:
                so_cau_moi_de = tn_count or tl_count or vd_count
                quy_mo_ngan_hang = (
                    int(qm_cfg.get(hinh_thuc_raw or "", 0) or 0)
                    or int(qm_cfg.get("trac_nghiem", 0) or 0)
                    or int(qm_cfg.get("tu_luan", 0) or 0)
                    or int(qm_cfg.get("van_dap", 0) or 0)
                )

        bank_m_rec = db.query(MatrixModel).filter_by(course_id=c.id, matrix_type="bank_matrix").first()
        matrix_status = bank_m_rec.status if bank_m_rec else "chua_tao"
        has_matrices = bank_m_rec is not None

        if app_count > 0 and quy_mo_ngan_hang > 0 and app_count >= quy_mo_ngan_hang:
            tien_do_label = "Đã hoàn thành ngân hàng & BM-01"
            tien_do_color = "emerald"
            tien_do_pct = 100.0
        elif q_count > 0:
            target_str = str(quy_mo_ngan_hang) if quy_mo_ngan_hang > 0 else "?"
            tien_do_label = f"Đang biên tập câu hỏi ({app_count}/{target_str})"
            tien_do_color = "blue"
            tien_do_pct = min(round((app_count / (quy_mo_ngan_hang or 1)) * 100, 1), 95.0) if quy_mo_ngan_hang else 50.0
        elif has_matrices:
            if matrix_status == "approved":
                tien_do_label = "Ma trận đã được thẩm định duyệt"
                tien_do_color = "emerald"
            else:
                tien_do_label = "Đã lập ma trận đề thi & ngân hàng"
                tien_do_color = "indigo"
            tien_do_pct = 60.0
        elif exam_cfg and exam_cfg.is_confirmed:
            tien_do_label = "Đã xác nhận chính sách thi"
            tien_do_color = "amber"
            tien_do_pct = 40.0
        elif c.syllabus and c.syllabus.is_confirmed:
            tien_do_label = "Đã xác nhận đề cương chi tiết"
            tien_do_color = "sky"
            tien_do_pct = 25.0
        elif c.syllabus:
            tien_do_label = "Đã phân tích đề cương (bản nháp)"
            tien_do_color = "slate"
            tien_do_pct = 15.0
        else:
            tien_do_label = "Chưa tiếp nhận đề cương"
            tien_do_color = "rose"
            tien_do_pct = 0.0

        modules_count = db.query(ModuleModel).filter_by(course_id=c.id).count()

        courses_data.append(
            {
                "id": c.id,
                "ma_hoc_phan": c.ma_hoc_phan,
                "ten_hoc_phan": c.ten_hoc_phan,
                "so_tin_chi": c.so_tin_chi,
                "bank_version": c.bank_version,
                "version_label": c.version_label,
                "version_count": version_counts.get(c.ma_hoc_phan, 1),
                "hinh_thuc_thi": hinh_thuc_label,
                "thoi_gian_phut": thoi_gian,
                "so_cau_moi_de": so_cau_moi_de,
                "quy_mo_ngan_hang": quy_mo_ngan_hang,
                "so_cau_thuc_te": q_count,
                "so_cau_approved": app_count,
                "so_modules": modules_count,
                "matrix_status": matrix_status,
                "has_matrices": has_matrices,
                "tien_do_label": tien_do_label,
                "tien_do_color": tien_do_color,
                "tien_do_pct": tien_do_pct,
                "updated_at": c.updated_at.strftime("%d/%m/%Y %H:%M") if c.updated_at else "",
            }
        )

    if current_user.role == "admin":
        total_matrices = db.query(MatrixModel).count()
        total_proposals = db.query(EditProposalModel).count()
        total_audits = db.query(AuditLogModel).count()
    elif accessible_ids:
        total_matrices = db.query(MatrixModel).filter(MatrixModel.course_id.in_(accessible_ids)).count()
        total_proposals = db.query(EditProposalModel).filter(EditProposalModel.course_id.in_(accessible_ids)).count()
        total_audits = db.query(AuditLogModel).filter(AuditLogModel.course_id.in_(accessible_ids)).count()
    else:
        total_matrices = 0
        total_proposals = 0
        total_audits = 0

    return {
        "status": "success",
        "summary": {
            "total_courses": len(courses),
            "total_questions": total_questions,
            "total_approved_questions": total_approved,
            "total_matrices": total_matrices,
            "total_proposals": total_proposals,
            "total_audits": total_audits,
        },
        "courses": courses_data,
    }


@router.get("/courses/{course_id}/state", status_code=status.HTTP_200_OK)
def get_course_full_state(
    course_id: int,
    request: Request,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Truy xuất trạng thái toàn diện của một học phần để giao diện người dùng chuyển đổi làm việc."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", f"ID {course_id}")

    syllabus_data = None
    try:
        syl = get_syllabus_by_course_id(course_id, db)
        if course.syllabus:
            syl.hinh_thuc_thi = course.syllabus.hinh_thuc_thi
            syl.thoi_gian_thi_phut = course.syllabus.thoi_gian_thi_phut
            syl.is_confirmed = bool(course.syllabus.is_confirmed)
        syllabus_data = syl.model_dump()
    except Exception:
        pass

    exam_cfg = course.exam_config
    exam_policy_data = None
    if exam_cfg:
        exam_policy_data = {
            "hinh_thuc": exam_cfg.hinh_thuc,
            "thoi_gian_lam_bai_phut": exam_cfg.thoi_gian_lam_bai_phut,
            "thang_diem": exam_cfg.thang_diem,
            "trac_nghiem": exam_cfg.trac_nghiem,
            "tu_luan": exam_cfg.tu_luan,
            "van_dap": exam_cfg.van_dap,
            "quy_mo_ngan_hang": exam_cfg.quy_mo_ngan_hang,
            "tai_lieu_duoc_su_dung": exam_cfg.tai_lieu_duoc_su_dung,
            "nguon": exam_cfg.nguon or {},
            "ly_do_ngoai_le": exam_cfg.ly_do_ngoai_le,
            "is_confirmed": bool(exam_cfg.is_confirmed),
        }

    matrices = get_matrices_for_course(course_id, db)
    bank_matrix_dict = matrices["bank_matrix"].model_dump() if matrices["bank_matrix"] else None
    exam_matrix_dict = matrices["exam_matrix"].model_dump() if matrices["exam_matrix"] else None

    questions = db.query(QuestionModel).filter_by(course_id=course_id).all()
    q_stats = {
        "total": len(questions),
        "approved": sum(1 for q in questions if q.status == "approved"),
        "draft": sum(1 for q in questions if q.status == "draft"),
        "flagged": sum(1 for q in questions if q.status == "flagged"),
        "archived": sum(1 for q in questions if q.status == "archived"),
        "locked": sum(1 for q in questions if q.is_locked),
    }

    my_course_roles = getattr(request.state, "my_course_roles", [])
    if current_user.role == "admin" and not my_course_roles:
        my_course_roles = ["admin"]

    sibling_query = (
        db.query(CourseModel)
        .filter_by(ma_hoc_phan=course.ma_hoc_phan)
        .order_by(CourseModel.bank_version.desc(), CourseModel.id.desc())
    )
    if current_user.role != "admin":
        member_cids = {
            row[0]
            for row in db.query(CourseMemberModel.course_id)
            .filter_by(user_id=current_user.id)
            .all()
        }
        sibling_query = sibling_query.filter(CourseModel.id.in_(member_cids)) if member_cids else sibling_query.filter(False)
    sibling_versions = [
        {
            "id": sc.id,
            "bank_version": sc.bank_version,
            "version_label": sc.version_label,
            "hinh_thuc_thi": _format_exam_format_vn(sc.exam_config.hinh_thuc if sc.exam_config else None),
            "updated_at": sc.updated_at.strftime("%d/%m/%Y %H:%M") if sc.updated_at else "",
        }
        for sc in sibling_query.all()
    ]

    return {
        "status": "success",
        "course": {
            "id": course.id,
            "ma_hoc_phan": course.ma_hoc_phan,
            "ten_hoc_phan": course.ten_hoc_phan,
            "so_tin_chi": course.so_tin_chi,
            "bank_version": course.bank_version,
            "version_label": course.version_label,
            "doi_tuong": course.doi_tuong,
        },
        "sibling_versions": sibling_versions,
        "syllabus": syllabus_data,
        "exam_policy": exam_policy_data,
        "matrices": {
            "bank_matrix": bank_matrix_dict,
            "exam_matrix": exam_matrix_dict,
        },
        "questions_stats": q_stats,
        "my_course_roles": my_course_roles,
    }


@router.delete("/courses/{course_id}", status_code=status.HTTP_200_OK)
def delete_course_endpoint(
    course_id: int,
    confirm_code: str = Query(..., description="Nhập chính xác mã học phần (ma_hoc_phan) để xác nhận xóa"),
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Xóa bỏ một học phần và toàn bộ dữ liệu liên quan (chỉ ADMIN và phải xác nhận mã HP)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", f"ID {course_id}")

    if (confirm_code or "").strip() != course.ma_hoc_phan:
        raise AQBBException(
            code="CONFIRM_CODE_MISMATCH",
            message=f"Mã xác nhận không khớp với mã học phần '{course.ma_hoc_phan}'.",
            status_code=400,
        )

    code = course.ma_hoc_phan
    name = course.ten_hoc_phan

    db.query(CouncilModel).filter_by(course_id=course_id).delete()
    db.query(CouncilReviewBM02Model).filter_by(course_id=course_id).delete()
    db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).delete()
    db.query(RevisionReportBM04Model).filter_by(course_id=course_id).delete()
    db.query(AgentChatMessageModel).filter_by(course_id=course_id).delete()
    db.query(CourseMemberModel).filter_by(course_id=course_id).delete()
    db.query(MaterialChunkModel).filter_by(course_id=course_id).delete()
    db.query(MaterialModel).filter_by(course_id=course_id).delete()
    db.query(EditProposalModel).filter_by(course_id=course_id).delete()
    db.query(AuditLogModel).filter_by(course_id=course_id).delete()

    db.delete(course)
    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="course",
            entity_id=str(course_id),
            action="delete_course",
            before_state={"ma_hoc_phan": code, "ten_hoc_phan": name},
            user_id=current_user.username,
        )
    )
    db.commit()

    return {
        "status": "success",
        "message": f"Đã xóa thành công học phần {code} ({name}) và toàn bộ dữ liệu liên quan.",
        "course_id": course_id,
    }
