import React, { useState, useEffect } from 'react';

interface QuestionOption {
  key: string;
  text: string;
}

interface RubricItem {
  y: number;
  noi_dung: string;
  diem: number;
}

interface Question {
  id: string; // Mã C[m]-[bloom]-[seq]
  module_id: string;
  clo_ids: string[];
  bloom: string;
  loai: 'trac_nghiem' | 'tu_luan' | 'van_dap';
  noi_dung: string;
  phuong_an?: QuestionOption[];
  dap_an_dung?: string;
  co_dinh?: string[];
  giai_thich?: string;
  diem?: number;
  huong_dan_cham?: RubricItem[];
  source_refs: string[];
  status: 'draft' | 'repaired' | 'approved' | 'flagged' | 'archived';
  is_locked: boolean;
  critic?: any;
}

interface ActualMatrixRow {
  module_id: string;
  ten_module: string;
  ma_kien_thuc: string;
  clo_ids: string[];
  bloom: Record<string, number>;
  tong: number;
  ti_le: number;
}

interface ActualMatrixData {
  course_id: number;
  planned_total: number;
  actual_approved_total: number;
  completion_rate: number;
  rows: ActualMatrixRow[];
  col_totals: Record<string, number>;
}

interface BankManagementViewProps {
  courseId: number;
  onProceedToExport?: () => void;
}

const BLOOM_ORDER = ['nho', 'hieu', 'van_dung', 'phan_tich', 'danh_gia', 'sang_tao'];

export const BankManagementView: React.FC<BankManagementViewProps> = ({
  courseId,
  onProceedToExport,
}) => {
  const [actualMatrix, setActualMatrix] = useState<ActualMatrixData | null>(null);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [totalCount, setTotalCount] = useState<number>(0);
  const [page, setPage] = useState<number>(1);
  const [pageSize] = useState<number>(30);
  const [loading, setLoading] = useState<boolean>(true);
  const [replenishing, setReplenishing] = useState<boolean>(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [filterModule, setFilterModule] = useState<string>('');
  const [filterBloom, setFilterBloom] = useState<string>('');
  const [filterStatus, setFilterStatus] = useState<string>('');
  const [filterLocked, setFilterLocked] = useState<string>('');

  // Modals & Editing
  const [selectedQuestion, setSelectedQuestion] = useState<Question | null>(null);
  const [editingQuestion, setEditingQuestion] = useState<Question | null>(null);
  const [rejectModalQuestion, setRejectModalQuestion] = useState<Question | null>(null);
  const [rejectReason, setRejectReason] = useState<string>('');
  const [statusMsg, setStatusMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const fetchActualMatrix = async () => {
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/bank/actual-matrix`);
      if (res.ok) setActualMatrix(await res.json());
    } catch (err) {
      console.error(err);
    }
  };

  const fetchQuestions = async () => {
    try {
      setLoading(true);
      const params = new URLSearchParams();
      params.append('page', page.toString());
      params.append('page_size', pageSize.toString());
      if (searchQuery.trim()) params.append('query', searchQuery.trim());
      if (filterModule) params.append('module_id', filterModule);
      if (filterBloom) params.append('bloom', filterBloom);
      if (filterStatus) params.append('status', filterStatus);
      if (filterLocked) params.append('is_locked', filterLocked);

      const res = await fetch(`/api/v1/courses/${courseId}/bank/questions?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setQuestions(data.items);
        setTotalCount(data.total);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchActualMatrix();
  }, [courseId]);

  useEffect(() => {
    fetchQuestions();
  }, [courseId, page, searchQuery, filterModule, filterBloom, filterStatus, filterLocked]);

  const handleApprove = async (code: string) => {
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/bank/questions/${code}/approve`, {
        method: 'POST',
      });
      if (res.ok) {
        setStatusMsg({ type: 'success', text: `Đã duyệt câu hỏi ${code}!` });
        await fetchActualMatrix();
        await fetchQuestions();
      }
    } catch (err) {
      setStatusMsg({ type: 'error', text: 'Lỗi khi duyệt câu hỏi.' });
    }
  };

  const handleReject = async () => {
    if (!rejectModalQuestion || !rejectReason.trim()) return;
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/bank/questions/${rejectModalQuestion.id}/reject`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: rejectReason.trim() }),
      });
      if (res.ok) {
        setStatusMsg({ type: 'success', text: `Đã từ chối câu hỏi ${rejectModalQuestion.id}!` });
        setRejectModalQuestion(null);
        setRejectReason('');
        await fetchActualMatrix();
        await fetchQuestions();
      }
    } catch (err) {
      setStatusMsg({ type: 'error', text: 'Lỗi khi từ chối câu hỏi.' });
    }
  };

  const handleToggleLock = async (q: Question) => {
    const action = q.is_locked ? 'unlock' : 'lock';
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/bank/questions/${q.id}/${action}`, {
        method: 'POST',
      });
      if (res.ok) {
        setStatusMsg({
          type: 'success',
          text: `Đã ${q.is_locked ? 'mở khóa' : 'khóa'} câu hỏi ${q.id}!`,
        });
        await fetchQuestions();
      }
    } catch (err) {
      setStatusMsg({ type: 'error', text: 'Lỗi khi đổi trạng thái khóa.' });
    }
  };

  const handleArchive = async (code: string) => {
    if (!window.confirm(`Bạn có chắc muốn lưu trữ (soft-delete) câu hỏi ${code} không?`)) return;
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/bank/questions/${code}/archive`, {
        method: 'POST',
      });
      if (res.ok) {
        setStatusMsg({ type: 'success', text: `Đã chuyển câu hỏi ${code} vào lưu trữ (archived).` });
        await fetchActualMatrix();
        await fetchQuestions();
      } else {
        const err = await res.json();
        throw new Error(err?.error?.message || 'Lỗi khi lưu trữ');
      }
    } catch (err: any) {
      setStatusMsg({ type: 'error', text: err.message || 'Không thể lưu trữ câu hỏi.' });
    }
  };

  const handleRestore = async (code: string) => {
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/bank/questions/${code}/restore`, {
        method: 'POST',
      });
      if (res.ok) {
        setStatusMsg({ type: 'success', text: `Đã khôi phục câu hỏi ${code} về trạng thái Dự thảo!` });
        await fetchActualMatrix();
        await fetchQuestions();
      }
    } catch (err) {
      setStatusMsg({ type: 'error', text: 'Lỗi khi khôi phục câu hỏi.' });
    }
  };

  const handleReplenish = async () => {
    if (!window.confirm('Hệ thống sẽ tự động sinh bù và thẩm định cho các ô chưa đủ câu approved so với kế hoạch ma trận. Tiếp tục?')) {
      return;
    }
    setReplenishing(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/bank/replenish`, {
        method: 'POST',
      });
      if (res.ok) {
        const data = await res.json();
        setStatusMsg({
          type: 'success',
          text: `Đã sinh bù thành công qua ${data.cells_processed} ô, bổ sung ${data.total_approved_replenished} câu đạt chuẩn (approved)!`,
        });
        await fetchActualMatrix();
        await fetchQuestions();
      }
    } catch (err: any) {
      setStatusMsg({ type: 'error', text: 'Lỗi khi sinh bù câu hỏi.' });
    } finally {
      setReplenishing(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Banner tiêu đề & Xuất file */}
      <div style={{
        backgroundColor: '#ffffff',
        border: '1px solid #e2e8f0',
        borderRadius: '8px',
        padding: '20px',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        boxShadow: '0 1px 3px rgba(0,0,0,0.05)',
      }}>
        <div>
          <h2 style={{ fontSize: '18px', fontWeight: 600, color: '#0f172a', margin: 0 }}>
            Quản trị & Duyệt Ngân hàng câu hỏi thi
          </h2>
          <p style={{ fontSize: '13px', color: '#64748b', margin: '4px 0 0 0' }}>
            Quản lý vòng đời câu hỏi: Duyệt, Từ chối, Khóa câu hỏi (SPEC N21), Lưu trữ mềm (SPEC N14), Đối chiếu Mục 6 BM-01.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '12px' }}>
          <button
            onClick={handleReplenish}
            disabled={replenishing}
            style={{
              padding: '10px 18px',
              backgroundColor: replenishing ? '#94a3b8' : '#0284c7',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: 600,
              cursor: replenishing ? 'not-allowed' : 'pointer',
            }}
          >
            {replenishing ? '⚙️ Đang sinh bù...' : '⚡ Sinh bù câu thiếu theo Ma trận'}
          </button>
          {onProceedToExport && (
            <button
              onClick={onProceedToExport}
              style={{
                padding: '10px 18px',
                backgroundColor: '#16a34a',
                color: '#ffffff',
                border: 'none',
                borderRadius: '6px',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Xuất biểu mẫu BM-01 & Word →
            </button>
          )}
        </div>
      </div>

      {statusMsg && (
        <div style={{
          backgroundColor: statusMsg.type === 'success' ? '#f0fdf4' : '#fef2f2',
          border: `1px solid ${statusMsg.type === 'success' ? '#bbf7d0' : '#fecaca'}`,
          color: statusMsg.type === 'success' ? '#15803d' : '#b91c1c',
          padding: '12px 16px',
          borderRadius: '6px',
          fontSize: '14px',
        }}>
          {statusMsg.text}
        </div>
      )}

      {/* Ma trận thống kê thực tế (Mục 6 của BM-01) */}
      {actualMatrix && (
        <div style={{
          backgroundColor: '#ffffff',
          borderRadius: '8px',
          border: '1px solid #e2e8f0',
          padding: '20px',
          display: 'flex',
          flexDirection: 'column',
          gap: '12px',
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 style={{ fontSize: '15px', fontWeight: 600, margin: 0, color: '#0f172a' }}>
              📊 Ma trận thực tế của Ngân hàng câu hỏi (Mục 6 BM-NHCHT-01 - Đếm câu Approved)
            </h3>
            <span style={{ fontSize: '13px', fontWeight: 600, color: actualMatrix.completion_rate >= 100 ? '#15803d' : '#2563eb' }}>
              Đã duyệt: {actualMatrix.actual_approved_total} / {actualMatrix.planned_total} câu ({actualMatrix.completion_rate}%)
            </span>
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px', textAlign: 'center' }}>
              <thead>
                <tr style={{ backgroundColor: '#f1f5f9', borderBottom: '2px solid #cbd5e1' }}>
                  <th style={{ padding: '8px', textAlign: 'left', border: '1px solid #e2e8f0' }}>Mã KT</th>
                  <th style={{ padding: '8px', textAlign: 'left', border: '1px solid #e2e8f0' }}>Tên Module</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0' }}>1. Nhớ</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0' }}>2. Hiểu</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0' }}>3. Vận dụng</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0' }}>4. Phân tích</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0' }}>5. Đánh giá</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0' }}>6. Sáng tạo</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0', backgroundColor: '#e2e8f0' }}>Tổng câu</th>
                  <th style={{ padding: '8px', border: '1px solid #e2e8f0', backgroundColor: '#e2e8f0' }}>Tỷ lệ (%)</th>
                </tr>
              </thead>
              <tbody>
                {actualMatrix.rows.map((r) => (
                  <tr key={r.module_id} style={{ borderBottom: '1px solid #e2e8f0' }}>
                    <td style={{ padding: '8px', textAlign: 'left', fontWeight: 600, border: '1px solid #e2e8f0' }}>
                      {r.ma_kien_thuc}
                    </td>
                    <td style={{ padding: '8px', textAlign: 'left', border: '1px solid #e2e8f0' }}>
                      {r.ten_module}
                    </td>
                    {BLOOM_ORDER.map((b) => (
                      <td key={b} style={{ padding: '8px', border: '1px solid #e2e8f0' }}>
                        {r.bloom[b] || 0}
                      </td>
                    ))}
                    <td style={{ padding: '8px', fontWeight: 700, border: '1px solid #e2e8f0', backgroundColor: '#f8fafc' }}>
                      {r.tong}
                    </td>
                    <td style={{ padding: '8px', fontWeight: 600, border: '1px solid #e2e8f0', backgroundColor: '#f8fafc' }}>
                      {r.ti_le}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Bộ lọc và Tìm kiếm */}
      <div style={{
        backgroundColor: '#ffffff',
        borderRadius: '8px',
        border: '1px solid #e2e8f0',
        padding: '16px',
        display: 'flex',
        flexWrap: 'wrap',
        gap: '12px',
        alignItems: 'center',
      }}>
        <input
          type="text"
          placeholder="🔍 Tìm kiếm theo mã câu, nội dung..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          style={{ padding: '8px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px', width: '260px' }}
        />

        <select
          value={filterStatus}
          onChange={(e) => setFilterStatus(e.target.value)}
          style={{ padding: '8px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px' }}
        >
          <option value="">-- Tất cả trạng thái --</option>
          <option value="approved">Đã duyệt (Approved)</option>
          <option value="draft">Dự thảo (Draft)</option>
          <option value="flagged">Cần rà soát (Flagged)</option>
          <option value="archived">Đã lưu trữ (Archived)</option>
        </select>

        <select
          value={filterLocked}
          onChange={(e) => setFilterLocked(e.target.value)}
          style={{ padding: '8px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px' }}
        >
          <option value="">-- Khóa / Mở khóa --</option>
          <option value="true">Đã khóa (Locked)</option>
          <option value="false">Chưa khóa (Unlocked)</option>
        </select>

        <span style={{ marginLeft: 'auto', fontSize: '13px', color: '#64748b' }}>
          Tìm thấy <strong>{totalCount}</strong> câu hỏi
        </span>
      </div>

      {/* Bảng danh sách câu hỏi */}
      <div style={{
        backgroundColor: '#ffffff',
        borderRadius: '8px',
        border: '1px solid #e2e8f0',
        padding: '16px',
        overflowX: 'auto',
      }}>
        {loading ? (
          <div style={{ textAlign: 'center', padding: '40px', color: '#64748b' }}>Đang nạp danh sách câu hỏi...</div>
        ) : questions.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '48px', color: '#94a3b8', fontStyle: 'italic' }}>
            Không tìm thấy câu hỏi nào phù hợp với điều kiện tìm kiếm.
          </div>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ backgroundColor: '#f8fafc', borderBottom: '2px solid #e2e8f0', textAlign: 'left' }}>
                <th style={{ padding: '10px' }}>Mã câu</th>
                <th style={{ padding: '10px' }}>Module</th>
                <th style={{ padding: '10px' }}>Bloom</th>
                <th style={{ padding: '10px' }}>Nội dung tóm tắt</th>
                <th style={{ padding: '10px' }}>Đáp án / Điểm</th>
                <th style={{ padding: '10px' }}>Trạng thái</th>
                <th style={{ padding: '10px', textAlign: 'center' }}>Khóa</th>
                <th style={{ padding: '10px', textAlign: 'center' }}>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {questions.map((q) => {
                const isApproved = q.status === 'approved';
                const isFlagged = q.status === 'flagged';
                const isArchived = q.status === 'archived';

                return (
                  <tr key={q.id} style={{ borderBottom: '1px solid #e2e8f0', backgroundColor: isArchived ? '#f1f5f9' : '#ffffff' }}>
                    <td style={{ padding: '10px', fontWeight: 700, color: '#1e293b' }}>
                      {q.id}
                    </td>
                    <td style={{ padding: '10px', color: '#475569' }}>
                      {q.module_id}
                    </td>
                    <td style={{ padding: '10px' }}>
                      <span style={{
                        padding: '2px 6px',
                        borderRadius: '4px',
                        backgroundColor: '#e0e7ff',
                        color: '#3730a3',
                        fontSize: '11px',
                        fontWeight: 600,
                      }}>
                        {q.bloom.toUpperCase()}
                      </span>
                    </td>
                    <td style={{ padding: '10px', maxWidth: '300px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      <span
                        onClick={() => setSelectedQuestion(q)}
                        style={{ cursor: 'pointer', color: '#2563eb', textDecoration: 'underline' }}
                        title="Bấm để xem chi tiết câu hỏi"
                      >
                        {q.noi_dung}
                      </span>
                    </td>
                    <td style={{ padding: '10px', fontWeight: 600, color: '#0f172a' }}>
                      {q.loai === 'trac_nghiem' ? `Đáp án ${q.dap_an_dung}` : `${q.diem} điểm`}
                    </td>
                    <td style={{ padding: '10px' }}>
                      <span style={{
                        padding: '3px 8px',
                        borderRadius: '12px',
                        fontSize: '11px',
                        fontWeight: 600,
                        backgroundColor: isApproved ? '#dcfce7' : isFlagged ? '#fee2e2' : isArchived ? '#e2e8f0' : '#fef3c7',
                        color: isApproved ? '#15803d' : isFlagged ? '#b91c1c' : isArchived ? '#475569' : '#92400e',
                      }}>
                        {isApproved ? 'Approved' : isFlagged ? 'Flagged' : isArchived ? 'Archived' : 'Draft'}
                      </span>
                    </td>
                    <td style={{ padding: '10px', textAlign: 'center' }}>
                      <button
                        onClick={() => handleToggleLock(q)}
                        style={{
                          backgroundColor: 'transparent',
                          border: 'none',
                          cursor: 'pointer',
                          fontSize: '16px',
                        }}
                        title={q.is_locked ? 'Mở khóa câu hỏi' : 'Khóa câu hỏi (SPEC N21)'}
                      >
                        {q.is_locked ? '🔒' : '🔓'}
                      </button>
                    </td>
                    <td style={{ padding: '10px', textAlign: 'center' }}>
                      <div style={{ display: 'flex', gap: '6px', justifyContent: 'center' }}>
                        {!isApproved && !isArchived && (
                          <button
                            onClick={() => handleApprove(q.id)}
                            style={{ padding: '4px 8px', backgroundColor: '#10b981', color: '#ffffff', border: 'none', borderRadius: '4px', fontSize: '11px', cursor: 'pointer' }}
                            title="Duyệt câu hỏi"
                          >
                            ✓
                          </button>
                        )}
                        {!isFlagged && !isArchived && (
                          <button
                            onClick={() => setRejectModalQuestion(q)}
                            style={{ padding: '4px 8px', backgroundColor: '#ef4444', color: '#ffffff', border: 'none', borderRadius: '4px', fontSize: '11px', cursor: 'pointer' }}
                            title="Từ chối / Cần sửa"
                          >
                            ✕
                          </button>
                        )}
                        {!isArchived ? (
                          <button
                            onClick={() => handleArchive(q.id)}
                            disabled={q.is_locked}
                            style={{
                              padding: '4px 8px',
                              backgroundColor: q.is_locked ? '#cbd5e1' : '#64748b',
                              color: '#ffffff',
                              border: 'none',
                              borderRadius: '4px',
                              fontSize: '11px',
                              cursor: q.is_locked ? 'not-allowed' : 'pointer',
                            }}
                            title="Lưu trữ (Soft delete)"
                          >
                            📦
                          </button>
                        ) : (
                          <button
                            onClick={() => handleRestore(q.id)}
                            style={{ padding: '4px 8px', backgroundColor: '#0284c7', color: '#ffffff', border: 'none', borderRadius: '4px', fontSize: '11px', cursor: 'pointer' }}
                            title="Khôi phục câu hỏi"
                          >
                            ♻️
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Modal xem chi tiết câu hỏi */}
      {selectedQuestion && (
        <div style={{
          position: 'fixed',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          backgroundColor: 'rgba(0,0,0,0.5)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          zIndex: 1000,
        }}>
          <div style={{
            backgroundColor: '#ffffff',
            borderRadius: '8px',
            width: '650px',
            maxWidth: '90%',
            padding: '24px',
            display: 'flex',
            flexDirection: 'column',
            gap: '16px',
            boxShadow: '0 20px 25px -5px rgba(0, 0, 0, 0.1)',
            maxHeight: '90vh',
            overflowY: 'auto',
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ margin: 0, fontSize: '16px', color: '#0f172a' }}>
                Chi tiết câu hỏi: {selectedQuestion.id}
              </h3>
              <button
                onClick={() => setSelectedQuestion(null)}
                style={{ backgroundColor: 'transparent', border: 'none', fontSize: '18px', cursor: 'pointer' }}
              >
                ✕
              </button>
            </div>

            <div style={{ display: 'flex', gap: '8px', fontSize: '12px' }}>
              <span style={{ padding: '2px 8px', borderRadius: '4px', backgroundColor: '#e2e8f0' }}>
                Module: {selectedQuestion.module_id}
              </span>
              <span style={{ padding: '2px 8px', borderRadius: '4px', backgroundColor: '#e0e7ff', color: '#3730a3' }}>
                Bloom: {selectedQuestion.bloom.toUpperCase()}
              </span>
              <span style={{ padding: '2px 8px', borderRadius: '4px', backgroundColor: '#f1f5f9' }}>
                CLO: {selectedQuestion.clo_ids.join(', ')}
              </span>
            </div>

            <div style={{ fontSize: '14px', lineHeight: '1.6', color: '#1e293b' }}>
              <strong>Nội dung:</strong> {selectedQuestion.noi_dung}
            </div>

            {selectedQuestion.phuong_an && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                <strong>Các phương án lựa chọn:</strong>
                {selectedQuestion.phuong_an.map((opt) => {
                  const isCorrect = opt.key.toUpperCase() === selectedQuestion.dap_an_dung?.toUpperCase();
                  return (
                    <div
                      key={opt.key}
                      style={{
                        padding: '8px 12px',
                        borderRadius: '6px',
                        border: `1px solid ${isCorrect ? '#86efac' : '#e2e8f0'}`,
                        backgroundColor: isCorrect ? '#f0fdf4' : '#ffffff',
                        fontSize: '13px',
                      }}
                    >
                      <strong>{opt.key}.</strong> {opt.text} {isCorrect && '✓ (Đáp án đúng)'}
                    </div>
                  );
                })}
              </div>
            )}

            {selectedQuestion.huong_dan_cham && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <strong>Hướng dẫn chấm ({selectedQuestion.diem} điểm):</strong>
                {selectedQuestion.huong_dan_cham.map((r) => (
                  <div key={r.y} style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 8px', backgroundColor: '#f8fafc', borderRadius: '4px', fontSize: '13px' }}>
                    <span>Ý {r.y}: {r.noi_dung}</span>
                    <strong style={{ color: '#2563eb' }}>{r.diem} điểm</strong>
                  </div>
                ))}
              </div>
            )}

            <div style={{ fontSize: '12px', color: '#64748b', borderTop: '1px solid #e2e8f0', paddingTop: '10px' }}>
              Nguồn tham chiếu: <strong>{selectedQuestion.source_refs.join(', ')}</strong>
            </div>
          </div>
        </div>
      )}

      {/* Modal từ chối câu hỏi */}
      {rejectModalQuestion && (
        <div style={{
          position: 'fixed',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          backgroundColor: 'rgba(0,0,0,0.5)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          zIndex: 1000,
        }}>
          <div style={{
            backgroundColor: '#ffffff',
            borderRadius: '8px',
            width: '450px',
            padding: '20px',
            display: 'flex',
            flexDirection: 'column',
            gap: '14px',
          }}>
            <h3 style={{ margin: 0, fontSize: '15px', color: '#0f172a' }}>
              Từ chối câu hỏi {rejectModalQuestion.id}
            </h3>
            <textarea
              placeholder="Nhập lý do từ chối để giảng viên biên soạn sửa lại..."
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              rows={3}
              style={{ width: '100%', padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px' }}
            />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <button
                onClick={() => setRejectModalQuestion(null)}
                style={{ padding: '6px 12px', backgroundColor: '#e2e8f0', border: 'none', borderRadius: '4px', cursor: 'pointer' }}
              >
                Hủy
              </button>
              <button
                onClick={handleReject}
                disabled={!rejectReason.trim()}
                style={{
                  padding: '6px 14px',
                  backgroundColor: '#ef4444',
                  color: '#ffffff',
                  border: 'none',
                  borderRadius: '4px',
                  fontWeight: 600,
                  cursor: !rejectReason.trim() ? 'not-allowed' : 'pointer',
                }}
              >
                Xác nhận từ chối
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

