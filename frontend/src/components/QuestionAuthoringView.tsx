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
  status: string;
  is_locked: boolean;
}

interface MatrixProgressRow {
  module_id: string;
  clo_ids: string[];
  planned: Record<string, number>;
  actual: Record<string, number>;
  total_planned: number;
  total_actual: number;
  is_complete: boolean;
}

interface MatrixProgressData {
  course_id: number;
  total_planned: number;
  total_actual: number;
  completion_rate: number;
  rows: MatrixProgressRow[];
}

interface QuestionAuthoringViewProps {
  courseId: number;
  onProceedToCritic?: () => void;
}

const BLOOM_COLUMNS = [
  { key: 'nho', label: '1. Nhớ', color: '#eff6ff', border: '#bfdbfe' },
  { key: 'hieu', label: '2. Hiểu', color: '#f0fdf4', border: '#bbf7d0' },
  { key: 'van_dung', label: '3. Vận dụng', color: '#fefce8', border: '#fef08a' },
  { key: 'phan_tich', label: '4. Phân tích', color: '#fff7ed', border: '#fed7aa' },
  { key: 'danh_gia', label: '5. Đánh giá', color: '#faf5ff', border: '#e9d5ff' },
  { key: 'sang_tao', label: '6. Sáng tạo', color: '#fdf2f8', border: '#fbcfe8' },
];

export const QuestionAuthoringView: React.FC<QuestionAuthoringViewProps> = ({
  courseId,
  onProceedToCritic,
}) => {
  const [progress, setProgress] = useState<MatrixProgressData | null>(null);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [generating, setGenerating] = useState<boolean>(false);
  const [filterModule, setFilterModule] = useState<string>('');
  const [filterBloom, setFilterBloom] = useState<string>('');
  const [statusMsg, setStatusMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const fetchProgress = async () => {
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/questions/progress`);
      if (res.ok) {
        const data = await res.json();
        setProgress(data);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const fetchQuestions = async () => {
    try {
      setLoading(true);
      let url = `/api/v1/courses/${courseId}/questions`;
      const params = new URLSearchParams();
      if (filterModule) params.append('module_id', filterModule);
      if (filterBloom) params.append('bloom', filterBloom);
      if (params.toString()) url += `?${params.toString()}`;

      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        setQuestions(data);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchProgress();
    fetchQuestions();
  }, [courseId, filterModule, filterBloom]);

  const handleGenerateEntireBank = async () => {
    if (!window.confirm('Hệ thống sẽ tự động sinh câu hỏi cho toàn bộ các ô ma trận ngân hàng. Bạn có muốn tiếp tục?')) {
      return;
    }
    setGenerating(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/questions/generate-bank`, {
        method: 'POST',
      });
      if (res.ok) {
        const data = await res.json();
        setStatusMsg({
          type: 'success',
          text: `Đã hoàn thành sinh ${data.total_generated}/${data.total_requested} câu hỏi qua ${data.cells_processed} ô ma trận!`,
        });
        await fetchProgress();
        await fetchQuestions();
      } else {
        const err = await res.json();
        throw new Error(err?.error?.message || 'Lỗi khi sinh ngân hàng');
      }
    } catch (err: any) {
      setStatusMsg({ type: 'error', text: err.message || 'Không thể sinh ngân hàng câu hỏi.' });
    } finally {
      setGenerating(false);
    }
  };

  const handleGenerateCell = async (moduleId: string, bloomKey: string, count: number) => {
    setGenerating(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/questions/generate-cell`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ module_id: moduleId, bloom_level: bloomKey, count }),
      });
      if (res.ok) {
        const data = await res.json();
        setStatusMsg({
          type: 'success',
          text: `Đã sinh thành công ${data.length} câu hỏi cho ô (Module ${moduleId}, Bloom ${bloomKey}).`,
        });
        await fetchProgress();
        await fetchQuestions();
      } else {
        const err = await res.json();
        throw new Error(err?.error?.message || 'Lỗi khi sinh ô');
      }
    } catch (err: any) {
      setStatusMsg({ type: 'error', text: err.message || 'Không thể sinh câu hỏi cho ô.' });
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Banner thông báo trạng thái */}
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
            Tiến độ sinh Ngân hàng câu hỏi theo Ma trận
          </h2>
          <p style={{ fontSize: '13px', color: '#64748b', margin: '4px 0 0 0' }}>
            Sinh câu hỏi bám sát từng ô Module × Bloom, kiểm soát CLO, cấp mã định danh bất biến C[m]-[bloom]-[seq].
          </p>
        </div>
        <div style={{ display: 'flex', gap: '12px' }}>
          <button
            onClick={handleGenerateEntireBank}
            disabled={generating}
            style={{
              padding: '10px 20px',
              backgroundColor: generating ? '#94a3b8' : '#2563eb',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: 600,
              cursor: generating ? 'not-allowed' : 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            {generating ? '⚙️ Đang sinh câu hỏi...' : '⚡ Sinh toàn bộ ngân hàng câu hỏi'}
          </button>
          {onProceedToCritic && (
            <button
              onClick={onProceedToCritic}
              style={{
                padding: '10px 20px',
                backgroundColor: '#059669',
                color: '#ffffff',
                border: 'none',
                borderRadius: '6px',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Chuyển sang Thẩm định (Critic) →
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

      {/* Tiến độ tổng quan */}
      {progress && (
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
            <span style={{ fontSize: '15px', fontWeight: 600, color: '#1e293b' }}>
              Tổng số câu hỏi đã sinh: {progress.total_actual} / {progress.total_planned} câu
            </span>
            <span style={{ fontSize: '15px', fontWeight: 700, color: progress.completion_rate >= 100 ? '#059669' : '#2563eb' }}>
              {progress.completion_rate}% Hoàn thành
            </span>
          </div>

          <div style={{ height: '8px', backgroundColor: '#e2e8f0', borderRadius: '4px', overflow: 'hidden' }}>
            <div style={{
              width: `${Math.min(progress.completion_rate, 100)}%`,
              height: '100%',
              backgroundColor: progress.completion_rate >= 100 ? '#10b981' : '#3b82f6',
              transition: 'width 0.3s ease',
            }} />
          </div>

          {/* Bảng tiến độ theo ô */}
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'center' }}>
              <thead>
                <tr style={{ backgroundColor: '#f8fafc', borderBottom: '2px solid #e2e8f0' }}>
                  <th style={{ padding: '10px', textAlign: 'left', border: '1px solid #e2e8f0' }}>Module</th>
                  {BLOOM_COLUMNS.map((col) => (
                    <th key={col.key} style={{ padding: '10px', border: '1px solid #e2e8f0', backgroundColor: col.color }}>
                      {col.label}
                    </th>
                  ))}
                  <th style={{ padding: '10px', border: '1px solid #e2e8f0' }}>Tổng câu</th>
                  <th style={{ padding: '10px', border: '1px solid #e2e8f0' }}>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {progress.rows.map((row) => (
                  <tr key={row.module_id} style={{ borderBottom: '1px solid #e2e8f0' }}>
                    <td style={{ padding: '10px', textAlign: 'left', fontWeight: 600, border: '1px solid #e2e8f0' }}>
                      {row.module_id}
                    </td>
                    {BLOOM_COLUMNS.map((col) => {
                      const planned = row.planned[col.key] || 0;
                      const actual = row.actual[col.key] || 0;
                      const isCellFull = actual >= planned && planned > 0;
                      return (
                        <td
                          key={col.key}
                          style={{
                            padding: '8px',
                            border: '1px solid #e2e8f0',
                            backgroundColor: isCellFull ? '#ecfdf5' : '#ffffff',
                          }}
                        >
                          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '4px' }}>
                            <span style={{ fontWeight: 600, color: isCellFull ? '#059669' : '#1e293b' }}>
                              {actual} / {planned}
                            </span>
                            {planned > 0 && actual < planned && (
                              <button
                                onClick={() => handleGenerateCell(row.module_id, col.key, planned - actual)}
                                disabled={generating}
                                style={{
                                  fontSize: '11px',
                                  padding: '2px 6px',
                                  borderRadius: '4px',
                                  backgroundColor: '#dbeafe',
                                  color: '#1e40af',
                                  border: 'none',
                                  cursor: 'pointer',
                                }}
                              >
                                + Sinh {planned - actual}
                              </button>
                            )}
                          </div>
                        </td>
                      );
                    })}
                    <td style={{ padding: '10px', fontWeight: 600, border: '1px solid #e2e8f0' }}>
                      {row.total_actual} / {row.total_planned}
                    </td>
                    <td style={{ padding: '10px', border: '1px solid #e2e8f0' }}>
                      {row.is_complete ? (
                        <span style={{ color: '#059669', fontWeight: 600 }}>Đủ câu</span>
                      ) : (
                        <span style={{ color: '#d97706', fontWeight: 500 }}>Chưa đủ</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Danh sách câu hỏi đã sinh */}
      <div style={{
        backgroundColor: '#ffffff',
        borderRadius: '8px',
        border: '1px solid #e2e8f0',
        padding: '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
          <h3 style={{ fontSize: '16px', fontWeight: 600, margin: 0, color: '#0f172a' }}>
            Danh sách câu hỏi trong ngân hàng ({questions.length})
          </h3>

          {/* Bộ lọc */}
          <div style={{ display: 'flex', gap: '10px' }}>
            <select
              value={filterBloom}
              onChange={(e) => setFilterBloom(e.target.value)}
              style={{ padding: '6px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px' }}
            >
              <option value="">-- Tất cả mức Bloom --</option>
              {BLOOM_COLUMNS.map((b) => (
                <option key={b.key} value={b.key}>{b.label}</option>
              ))}
            </select>
          </div>
        </div>

        {loading ? (
          <div style={{ textAlign: 'center', padding: '32px', color: '#64748b' }}>Đang tải danh sách câu hỏi...</div>
        ) : questions.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '48px', color: '#94a3b8', fontStyle: 'italic' }}>
            Chưa có câu hỏi nào được sinh. Bấm "Sinh toàn bộ ngân hàng câu hỏi" hoặc sinh từng ô ở bảng trên.
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {questions.map((q) => (
              <div
                key={q.id}
                style={{
                  border: '1px solid #e2e8f0',
                  borderRadius: '8px',
                  padding: '16px',
                  backgroundColor: '#f8fafc',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '10px',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{
                      backgroundColor: '#2563eb',
                      color: '#ffffff',
                      fontWeight: 700,
                      padding: '2px 8px',
                      borderRadius: '4px',
                      fontSize: '12px',
                    }}>
                      {q.id}
                    </span>
                    <span style={{ fontSize: '12px', fontWeight: 600, color: '#475569' }}>
                      Module: {q.module_id}
                    </span>
                    <span style={{
                      fontSize: '11px',
                      padding: '2px 6px',
                      borderRadius: '12px',
                      backgroundColor: '#e0e7ff',
                      color: '#3730a3',
                      fontWeight: 600,
                    }}>
                      Bloom: {q.bloom.toUpperCase()}
                    </span>
                    <span style={{ fontSize: '11px', color: '#64748b' }}>
                      CLO: {q.clo_ids.join(', ')}
                    </span>
                  </div>
                  <span style={{
                    fontSize: '11px',
                    padding: '2px 8px',
                    borderRadius: '12px',
                    backgroundColor: '#fef3c7',
                    color: '#92400e',
                    fontWeight: 600,
                  }}>
                    Dự thảo (Draft)
                  </span>
                </div>

                <div style={{ fontSize: '14px', color: '#1e293b', fontWeight: 500, lineHeight: '1.5' }}>
                  {q.noi_dung}
                </div>

                {/* Phương án trắc nghiệm */}
                {q.phuong_an && q.phuong_an.length > 0 && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', marginTop: '6px' }}>
                    {q.phuong_an.map((opt) => {
                      const isCorrect = opt.key.toUpperCase() === q.dap_an_dung?.toUpperCase();
                      return (
                        <div
                          key={opt.key}
                          style={{
                            padding: '8px 12px',
                            borderRadius: '6px',
                            border: `1px solid ${isCorrect ? '#86efac' : '#cbd5e1'}`,
                            backgroundColor: isCorrect ? '#f0fdf4' : '#ffffff',
                            fontSize: '13px',
                            display: 'flex',
                            gap: '8px',
                          }}
                        >
                          <strong style={{ color: isCorrect ? '#15803d' : '#475569' }}>{opt.key}.</strong>
                          <span style={{ color: isCorrect ? '#14532d' : '#1e293b', fontWeight: isCorrect ? 600 : 400 }}>
                            {opt.text}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Hướng dẫn chấm tự luận */}
                {q.huong_dan_cham && q.huong_dan_cham.length > 0 && (
                  <div style={{ backgroundColor: '#ffffff', padding: '10px', borderRadius: '6px', border: '1px solid #e2e8f0', fontSize: '13px' }}>
                    <div style={{ fontWeight: 600, marginBottom: '4px', color: '#475569' }}>
                      Hướng dẫn chấm ({q.diem} điểm):
                    </div>
                    {q.huong_dan_cham.map((r) => (
                      <div key={r.y} style={{ display: 'flex', justifyContent: 'space-between', padding: '2px 0' }}>
                        <span>Ý {r.y}: {r.noi_dung}</span>
                        <strong style={{ color: '#2563eb' }}>{r.diem} điểm</strong>
                      </div>
                    ))}
                  </div>
                )}

                {/* Footer thông tin nguồn */}
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: '#64748b', borderTop: '1px solid #f1f5f9', paddingTop: '6px' }}>
                  <span>Nguồn tham chiếu: <strong>{q.source_refs.join(', ')}</strong></span>
                  {q.giai_thich && <span>Giải thích: {q.giai_thich}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

