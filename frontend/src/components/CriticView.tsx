import React, { useState, useEffect } from 'react';

interface SubCriterion {
  pass: boolean;
  ly_do: string;
}

interface DuplicateEval {
  pass: boolean;
  cau_gan_nhat?: string;
  do_tuong_dong: number;
  ly_do: string;
}

interface BloomEval {
  pass: boolean;
  bloom_du_doan: string;
  ly_do: string;
}

interface CriticReport {
  dap_an_hop_ly: SubCriterion;
  khong_trung: DuplicateEval;
  dung_bloom: BloomEval;
  cau_truc: SubCriterion;
  so_vong_sua: number;
}

interface Question {
  id: string;
  module_id: string;
  clo_ids: string[];
  bloom: string;
  loai: 'trac_nghiem' | 'tu_luan' | 'van_dap';
  noi_dung: string;
  phuong_an?: Array<{ key: string; text: string }>;
  dap_an_dung?: string;
  diem?: number;
  huong_dan_cham?: Array<{ y: number; noi_dung: string; diem: number }>;
  source_refs: string[];
  status: 'draft' | 'repaired' | 'approved' | 'flagged' | 'archived';
  critic?: CriticReport;
}

interface CriticSummary {
  course_id: number;
  total_questions: number;
  approved_count: number;
  flagged_count: number;
  draft_count: number;
  criteria_failures: {
    dap_an_hop_ly: number;
    khong_trung: number;
    dung_bloom: number;
    cau_truc: number;
  };
}

interface CriticViewProps {
  courseId: number;
  onProceedToBank?: () => void;
}

export const CriticView: React.FC<CriticViewProps> = ({ courseId, onProceedToBank }) => {
  const [summary, setSummary] = useState<CriticSummary | null>(null);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [running, setRunning] = useState<boolean>(false);
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [editingQuestion, setEditingQuestion] = useState<Question | null>(null);
  const [editContent, setEditContent] = useState<string>('');
  const [editAnswer, setEditAnswer] = useState<string>('');
  const [statusMsg, setStatusMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const fetchSummaryAndQuestions = async () => {
    try {
      setLoading(true);
      const [sumRes, qRes] = await Promise.all([
        fetch(`/api/v1/courses/${courseId}/critic/summary`),
        fetch(`/api/v1/courses/${courseId}/questions`),
      ]);

      if (sumRes.ok) setSummary(await sumRes.json());
      if (qRes.ok) setQuestions(await qRes.json());
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchSummaryAndQuestions();
  }, [courseId]);

  const handleRunCriticBatch = async () => {
    setRunning(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/critic/run`, {
        method: 'POST',
      });
      if (res.ok) {
        const data = await res.json();
        setStatusMsg({
          type: 'success',
          text: `Đã thẩm định xong ${data.total_processed} câu: ${data.approved_count} câu ĐẠT (Approved), ${data.flagged_count} câu CẦN SỬA (Flagged).`,
        });
        await fetchSummaryAndQuestions();
      } else {
        const err = await res.json();
        throw new Error(err?.error?.message || 'Lỗi khi chạy Critic Pipeline');
      }
    } catch (err: any) {
      setStatusMsg({ type: 'error', text: err.message || 'Không thể chạy thẩm định Critic.' });
    } finally {
      setRunning(false);
    }
  };

  const openManualEdit = (q: Question) => {
    setEditingQuestion(q);
    setEditContent(q.noi_dung);
    setEditAnswer(q.dap_an_dung || 'A');
  };

  const handleSaveManualEdit = async () => {
    if (!editingQuestion) return;
    try {
      const res = await fetch(
        `/api/v1/courses/${courseId}/critic/questions/${editingQuestion.id}/manual-edit`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            noi_dung: editContent,
            dap_an_dung: editAnswer,
          }),
        }
      );
      if (res.ok) {
        setStatusMsg({
          type: 'success',
          text: `Đã lưu và thẩm định lại câu hỏi ${editingQuestion.id}!`,
        });
        setEditingQuestion(null);
        await fetchSummaryAndQuestions();
      }
    } catch (err) {
      setStatusMsg({ type: 'error', text: 'Lỗi khi lưu chỉnh sửa thủ công.' });
    }
  };

  const filteredQuestions = questions.filter((q) => {
    if (filterStatus === 'all') return true;
    return q.status === filterStatus;
  });

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Banner tiêu đề & Thao tác chính */}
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
            Thẩm định chất lượng (Critic) & Tự sửa (Auto-Repair)
          </h2>
          <p style={{ fontSize: '13px', color: '#64748b', margin: '4px 0 0 0' }}>
            Pipeline 4 lớp: Solver độc lập • Chống trùng lặp Cosine • Phân loại Bloom • Kiểm tra cấu trúc kỹ thuật (Auto-Repair $\le 3$ vòng).
          </p>
        </div>
        <div style={{ display: 'flex', gap: '12px' }}>
          <button
            onClick={handleRunCriticBatch}
            disabled={running}
            style={{
              padding: '10px 20px',
              backgroundColor: running ? '#94a3b8' : '#7c3aed',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: 600,
              cursor: running ? 'not-allowed' : 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            {running ? '🔍 Đang thẩm định & tự sửa...' : '🛡️ Chạy Thẩm định Critic toàn diện'}
          </button>
          {onProceedToBank && (
            <button
              onClick={onProceedToBank}
              style={{
                padding: '10px 20px',
                backgroundColor: '#2563eb',
                color: '#ffffff',
                border: 'none',
                borderRadius: '6px',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Xem Ngân hàng câu hỏi →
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

      {/* Thẻ thống kê tổng quan */}
      {summary && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
          <div style={{ backgroundColor: '#ffffff', padding: '16px', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
            <div style={{ fontSize: '12px', color: '#64748b', fontWeight: 600 }}>TỔNG SỐ CÂU HỎI</div>
            <div style={{ fontSize: '24px', fontWeight: 700, color: '#0f172a', marginTop: '4px' }}>
              {summary.total_questions}
            </div>
          </div>
          <div style={{ backgroundColor: '#f0fdf4', padding: '16px', borderRadius: '8px', border: '1px solid #bbf7d0' }}>
            <div style={{ fontSize: '12px', color: '#166534', fontWeight: 600 }}>ĐẠT TIÊU CHUẨN (APPROVED)</div>
            <div style={{ fontSize: '24px', fontWeight: 700, color: '#15803d', marginTop: '4px' }}>
              {summary.approved_count}
            </div>
          </div>
          <div style={{ backgroundColor: '#fef2f2', padding: '16px', borderRadius: '8px', border: '1px solid #fecaca' }}>
            <div style={{ fontSize: '12px', color: '#991b1b', fontWeight: 600 }}>CẦN RÀ SOÁT (FLAGGED)</div>
            <div style={{ fontSize: '24px', fontWeight: 700, color: '#b91c1c', marginTop: '4px' }}>
              {summary.flagged_count}
            </div>
          </div>
          <div style={{ backgroundColor: '#f8fafc', padding: '16px', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
            <div style={{ fontSize: '12px', color: '#475569', fontWeight: 600 }}>CHƯA THẨM ĐỊNH (DRAFT)</div>
            <div style={{ fontSize: '24px', fontWeight: 700, color: '#334155', marginTop: '4px' }}>
              {summary.draft_count}
            </div>
          </div>
        </div>
      )}

      {/* Danh sách câu hỏi kèm Báo cáo Thẩm định */}
      <div style={{
        backgroundColor: '#ffffff',
        borderRadius: '8px',
        border: '1px solid #e2e8f0',
        padding: '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ fontSize: '16px', fontWeight: 600, margin: 0, color: '#0f172a' }}>
            Báo cáo chi tiết từng câu hỏi ({filteredQuestions.length})
          </h3>
          <div style={{ display: 'flex', gap: '8px' }}>
            {['all', 'approved', 'flagged', 'draft'].map((st) => (
              <button
                key={st}
                onClick={() => setFilterStatus(st)}
                style={{
                  padding: '6px 12px',
                  borderRadius: '6px',
                  border: filterStatus === st ? '2px solid #7c3aed' : '1px solid #cbd5e1',
                  backgroundColor: filterStatus === st ? '#f5f3ff' : '#ffffff',
                  color: filterStatus === st ? '#6d28d9' : '#475569',
                  fontWeight: filterStatus === st ? 600 : 400,
                  fontSize: '12px',
                  cursor: 'pointer',
                  textTransform: 'capitalize',
                }}
              >
                {st === 'all' ? 'Tất cả' : st === 'approved' ? 'Đã duyệt' : st === 'flagged' ? 'Cần rà soát' : 'Dự thảo'}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div style={{ textAlign: 'center', padding: '32px', color: '#64748b' }}>Đang nạp dữ liệu...</div>
        ) : filteredQuestions.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '48px', color: '#94a3b8', fontStyle: 'italic' }}>
            Không có câu hỏi nào theo bộ lọc đã chọn.
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {filteredQuestions.map((q) => {
              const rep = q.critic;
              const isApproved = q.status === 'approved';
              const isFlagged = q.status === 'flagged';

              return (
                <div
                  key={q.id}
                  style={{
                    border: isApproved ? '1px solid #bbf7d0' : isFlagged ? '1px solid #fecaca' : '1px solid #e2e8f0',
                    backgroundColor: isApproved ? '#f0fdf4' : isFlagged ? '#fff5f5' : '#ffffff',
                    borderRadius: '8px',
                    padding: '16px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '12px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{
                        backgroundColor: '#1e293b',
                        color: '#ffffff',
                        fontWeight: 700,
                        padding: '2px 8px',
                        borderRadius: '4px',
                        fontSize: '12px',
                      }}>
                        {q.id}
                      </span>
                      <span style={{ fontSize: '12px', color: '#475569' }}>
                        Module: {q.module_id} | Bloom: {q.bloom.toUpperCase()}
                      </span>
                    </div>

                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{
                        padding: '3px 10px',
                        borderRadius: '12px',
                        fontSize: '11px',
                        fontWeight: 600,
                        backgroundColor: isApproved ? '#dcfce7' : isFlagged ? '#fee2e2' : '#f1f5f9',
                        color: isApproved ? '#15803d' : isFlagged ? '#b91c1c' : '#475569',
                      }}>
                        {isApproved ? '✓ APPROVED' : isFlagged ? '⚠ FLAGGED' : 'DRAFT'}
                      </span>
                      {isFlagged && (
                        <button
                          onClick={() => openManualEdit(q)}
                          style={{
                            padding: '4px 8px',
                            backgroundColor: '#ef4444',
                            color: '#ffffff',
                            border: 'none',
                            borderRadius: '4px',
                            fontSize: '11px',
                            fontWeight: 600,
                            cursor: 'pointer',
                          }}
                        >
                          Sửa tay & Thẩm định lại
                        </button>
                      )}
                    </div>
                  </div>

                  <div style={{ fontSize: '14px', color: '#1e293b', fontWeight: 500 }}>
                    {q.noi_dung}
                  </div>

                  {/* Báo cáo 4 lớp Critic */}
                  {rep ? (
                    <div style={{
                      backgroundColor: '#ffffff',
                      border: '1px solid #e2e8f0',
                      borderRadius: '6px',
                      padding: '12px',
                      display: 'grid',
                      gridTemplateColumns: 'repeat(4, 1fr)',
                      gap: '8px',
                      fontSize: '12px',
                    }}>
                      {/* Tiêu chí 1 */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 600, color: rep.dap_an_hop_ly.pass ? '#15803d' : '#b91c1c' }}>
                          {rep.dap_an_hop_ly.pass ? '✓' : '✗'} 1. Đáp án độc lập
                        </span>
                        <span style={{ fontSize: '11px', color: '#64748b' }}>
                          {rep.dap_an_hop_ly.ly_do.slice(0, 70)}...
                        </span>
                      </div>

                      {/* Tiêu chí 2 */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 600, color: rep.khong_trung.pass ? '#15803d' : '#b91c1c' }}>
                          {rep.khong_trung.pass ? '✓' : '✗'} 2. Chống trùng lặp
                        </span>
                        <span style={{ fontSize: '11px', color: '#64748b' }}>
                          Tương đồng: {rep.khong_trung.do_tuong_dong * 100}%
                        </span>
                      </div>

                      {/* Tiêu chí 3 */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 600, color: rep.dung_bloom.pass ? '#15803d' : '#b91c1c' }}>
                          {rep.dung_bloom.pass ? '✓' : '✗'} 3. Chuẩn Bloom
                        </span>
                        <span style={{ fontSize: '11px', color: '#64748b' }}>
                          Phân loại: {rep.dung_bloom.bloom_du_doan}
                        </span>
                      </div>

                      {/* Tiêu chí 4 */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 600, color: rep.cau_truc.pass ? '#15803d' : '#b91c1c' }}>
                          {rep.cau_truc.pass ? '✓' : '✗'} 4. Cấu trúc kỹ thuật
                        </span>
                        <span style={{ fontSize: '11px', color: '#64748b' }}>
                          Đã tự sửa: {rep.so_vong_sua} vòng
                        </span>
                      </div>
                    </div>
                  ) : (
                    <div style={{ fontSize: '12px', color: '#94a3b8', fontStyle: 'italic' }}>
                      Chưa chạy thẩm định chất lượng.
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Modal sửa tay thủ công */}
      {editingQuestion && (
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
            width: '600px',
            maxWidth: '90%',
            padding: '24px',
            display: 'flex',
            flexDirection: 'column',
            gap: '16px',
            boxShadow: '0 20px 25px -5px rgba(0, 0, 0, 0.1)',
          }}>
            <h3 style={{ margin: 0, fontSize: '16px', color: '#0f172a' }}>
              Chỉnh sửa thủ công câu hỏi {editingQuestion.id}
            </h3>

            <div>
              <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
                Thân câu hỏi:
              </label>
              <textarea
                value={editContent}
                onChange={(e) => setEditContent(e.target.value)}
                rows={4}
                style={{ width: '100%', padding: '8px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px' }}
              />
            </div>

            {editingQuestion.phuong_an && (
              <div>
                <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
                  Đáp án đúng:
                </label>
                <select
                  value={editAnswer}
                  onChange={(e) => setEditAnswer(e.target.value)}
                  style={{ padding: '6px 12px', borderRadius: '6px', border: '1px solid #cbd5e1' }}
                >
                  {['A', 'B', 'C', 'D'].map((key) => (
                    <option key={key} value={key}>Phương án {key}</option>
                  ))}
                </select>
              </div>
            )}

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
              <button
                onClick={() => setEditingQuestion(null)}
                style={{ padding: '8px 16px', backgroundColor: '#e2e8f0', border: 'none', borderRadius: '6px', cursor: 'pointer' }}
              >
                Hủy
              </button>
              <button
                onClick={handleSaveManualEdit}
                style={{ padding: '8px 16px', backgroundColor: '#2563eb', color: '#ffffff', border: 'none', borderRadius: '6px', fontWeight: 600, cursor: 'pointer' }}
              >
                Lưu & Thẩm định lại
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

