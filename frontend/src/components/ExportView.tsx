import React, { useState, useEffect } from 'react';

interface ExportViewProps {
  courseId: number;
}

interface VerificationResult {
  is_valid: boolean;
  tables_count: number;
  total_actual_str: string;
  total_pct_str: string;
  errors: string[];
}

interface VerifyResponse {
  course_id: number;
  bm01_verification: VerificationResult;
  is_ready_for_release: boolean;
}

export const ExportView: React.FC<ExportViewProps> = ({ courseId }) => {
  const [onlyApproved, setOnlyApproved] = useState<boolean>(true);
  const [isVerifying, setIsVerifying] = useState<boolean>(false);
  const [verifyData, setVerifyData] = useState<VerifyResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [downloadingType, setDownloadingType] = useState<string | null>(null);

  // Tự động kiểm tra chất lượng khi mở tab
  useEffect(() => {
    handleRunVerification();
  }, [courseId]);

  const handleRunVerification = async () => {
    setIsVerifying(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/export/verify`, {
        method: 'POST',
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.message || `Lỗi kiểm tra chất lượng (${res.status})`);
      }
      const data: VerifyResponse = await res.json();
      setVerifyData(data);
    } catch (err: any) {
      setErrorMsg(err.message || 'Không thể thực hiện kiểm tra hậu kiểm.');
    } finally {
      setIsVerifying(false);
    }
  };

  const handleDownloadBM01 = () => {
    setDownloadingType('bm01');
    const url = `/api/v1/courses/${courseId}/export/bm01`;
    window.open(url, '_blank');
    setTimeout(() => setDownloadingType(null), 2000);
  };

  const handleDownloadQuestions = () => {
    setDownloadingType('questions');
    const url = `/api/v1/courses/${courseId}/export/questions?only_approved=${onlyApproved}`;
    window.open(url, '_blank');
    setTimeout(() => setDownloadingType(null), 2000);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Header & Tiêu đề */}
      <div style={{
        backgroundColor: '#ffffff',
        borderRadius: '8px',
        border: '1px solid #e2e8f0',
        padding: '24px',
        boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <h2 style={{ fontSize: '20px', fontWeight: 600, color: '#0f172a', marginBottom: '8px' }}>
              7. Xuất Biểu Mẫu BM-NHCHT-01 & Mẫu Word Câu Hỏi
            </h2>
            <p style={{ color: '#475569', fontSize: '14px', lineHeight: '1.5' }}>
              Xuất tài liệu bàn giao ngân hàng câu hỏi phục vụ Hội đồng nghiệm thu và công tác khảo thí của Nhà trường.
              Tự động điền dữ liệu vào biểu mẫu chuẩn định dạng Microsoft Word (.docx).
            </p>
          </div>
          <button
            onClick={handleRunVerification}
            disabled={isVerifying}
            style={{
              padding: '10px 18px',
              backgroundColor: '#f1f5f9',
              color: '#334155',
              border: '1px solid #cbd5e1',
              borderRadius: '6px',
              fontWeight: 500,
              fontSize: '14px',
              cursor: isVerifying ? 'not-allowed' : 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px'
            }}
          >
            {isVerifying ? 'Đang thẩm tra...' : '🔍 Thẩm tra lại chất lượng'}
          </button>
        </div>

        {errorMsg && (
          <div style={{ marginTop: '16px', padding: '12px 16px', backgroundColor: '#fef2f2', border: '1px solid #fecaca', borderRadius: '6px', color: '#b91c1c', fontSize: '14px' }}>
            ⚠️ {errorMsg}
          </div>
        )}
      </div>

      {/* Kết quả Thẩm tra chất lượng (Golden Validator) */}
      <div style={{
        backgroundColor: '#ffffff',
        borderRadius: '8px',
        border: '1px solid #e2e8f0',
        padding: '24px',
        boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
      }}>
        <h3 style={{ fontSize: '16px', fontWeight: 600, color: '#1e293b', marginBottom: '16px' }}>
          Hậu kiểm chất lượng hồ sơ (Pre-Release Golden Check)
        </h3>

        {isVerifying ? (
          <div style={{ color: '#64748b', fontSize: '14px', padding: '12px 0' }}>
            Đang phân tích cấu trúc văn bản và số liệu ma trận...
          </div>
        ) : verifyData ? (
          <div>
            <div style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              padding: '8px 16px',
              borderRadius: '20px',
              backgroundColor: verifyData.is_ready_for_release ? '#ecfdf5' : '#fffbeb',
              border: `1px solid ${verifyData.is_ready_for_release ? '#a7f3d0' : '#fde68a'}`,
              color: verifyData.is_ready_for_release ? '#065f46' : '#92400e',
              fontWeight: 600,
              fontSize: '14px',
              marginBottom: '16px'
            }}>
              <span>{verifyData.is_ready_for_release ? '✅ Hồ sơ sẵn sàng ban hành' : '⚠️ Cần kiểm tra lại một số điểm'}</span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '16px', marginTop: '8px' }}>
              <div style={{ padding: '12px 16px', backgroundColor: '#f8fafc', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                <div style={{ fontSize: '12px', color: '#64748b' }}>Bảng ma trận BM-01</div>
                <div style={{ fontSize: '18px', fontWeight: 600, color: '#0f172a', marginTop: '4px' }}>
                  {verifyData.bm01_verification.tables_count} bảng (Mục 5 & Mục 6)
                </div>
              </div>

              <div style={{ padding: '12px 16px', backgroundColor: '#f8fafc', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                <div style={{ fontSize: '12px', color: '#64748b' }}>Tổng câu thực tế (Mục 6)</div>
                <div style={{ fontSize: '18px', fontWeight: 600, color: '#2563eb', marginTop: '4px' }}>
                  {verifyData.bm01_verification.total_actual_str} câu
                </div>
              </div>

              <div style={{ padding: '12px 16px', backgroundColor: '#f8fafc', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                <div style={{ fontSize: '12px', color: '#64748b' }}>Tỷ lệ tổng ma trận thực tế</div>
                <div style={{ fontSize: '18px', fontWeight: 600, color: '#16a34a', marginTop: '4px' }}>
                  {verifyData.bm01_verification.total_pct_str || '100%'}
                </div>
              </div>
            </div>

            {verifyData.bm01_verification.errors && verifyData.bm01_verification.errors.length > 0 && (
              <div style={{ marginTop: '16px', padding: '12px', backgroundColor: '#fff1f2', borderRadius: '6px', border: '1px solid #fecdd3' }}>
                <div style={{ fontWeight: 600, fontSize: '13px', color: '#9f1239', marginBottom: '6px' }}>Cảnh báo cấu trúc:</div>
                <ul style={{ margin: 0, paddingLeft: '20px', color: '#be123c', fontSize: '13px' }}>
                  {verifyData.bm01_verification.errors.map((err, i) => (
                    <li key={i}>{err}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <div style={{ color: '#64748b', fontSize: '14px' }}>Chưa có dữ liệu kiểm tra.</div>
        )}
      </div>

      {/* Danh mục tài liệu xuất file */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '20px' }}>
        {/* Card 1: Biểu mẫu BM-NHCHT-01 */}
        <div style={{
          backgroundColor: '#ffffff',
          borderRadius: '8px',
          border: '1px solid #cbd5e1',
          padding: '24px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          boxShadow: '0 2px 4px rgba(0,0,0,0.04)'
        }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
              <span style={{ fontSize: '28px' }}>📄</span>
              <div>
                <h4 style={{ fontSize: '17px', fontWeight: 600, color: '#0f172a', margin: 0 }}>
                  Biểu mẫu BM-NHCHT-01
                </h4>
                <span style={{ fontSize: '12px', color: '#64748b' }}>Định dạng Microsoft Word (.docx)</span>
              </div>
            </div>

            <p style={{ fontSize: '13.5px', color: '#475569', lineHeight: '1.5', marginBottom: '16px' }}>
              Bao gồm thông tin học phần (Mục 1), chuẩn đầu ra CLO (Mục 2), danh sách giảng viên biên soạn (Mục 3),
              hội đồng nghiệm thu (Mục 4), ma trận cấu trúc đề thi kế hoạch (Mục 5), ma trận số lượng câu hỏi thực tế trong ngân hàng (Mục 6) và phần chữ ký phê duyệt (Mục 7).
            </p>

            <div style={{ padding: '10px 14px', backgroundColor: '#f0fdf4', borderRadius: '6px', border: '1px solid #bbf7d0', fontSize: '12.5px', color: '#166534', marginBottom: '20px' }}>
              ✓ Đã điền sẵn thông tin hội đồng và căn lề theo đúng mẫu QĐ-1059 của Trường Đại học Tây Bắc.
            </div>
          </div>

          <button
            onClick={handleDownloadBM01}
            disabled={downloadingType === 'bm01'}
            style={{
              width: '100%',
              padding: '12px',
              backgroundColor: '#1d4ed8',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: 600,
              fontSize: '14px',
              cursor: downloadingType === 'bm01' ? 'wait' : 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px'
            }}
          >
            <span>📥</span> {downloadingType === 'bm01' ? 'Đang tạo văn bản...' : 'Tải về BM-NHCHT-01 (.docx)'}
          </button>
        </div>

        {/* Card 2: Danh sách câu hỏi kèm đáp án */}
        <div style={{
          backgroundColor: '#ffffff',
          borderRadius: '8px',
          border: '1px solid #cbd5e1',
          padding: '24px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          boxShadow: '0 2px 4px rgba(0,0,0,0.04)'
        }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
              <span style={{ fontSize: '28px' }}>📑</span>
              <div>
                <h4 style={{ fontSize: '17px', fontWeight: 600, color: '#0f172a', margin: 0 }}>
                  Ngân Hàng Câu Hỏi & Đáp Án
                </h4>
                <span style={{ fontSize: '12px', color: '#64748b' }}>Theo mẫu Mau_TracNghiem / Mau_TuLuan</span>
              </div>
            </div>

            <p style={{ fontSize: '13.5px', color: '#475569', lineHeight: '1.5', marginBottom: '16px' }}>
              Xuất toàn bộ câu hỏi với mã định danh bất biến (C[m]-[bloom]-[seq]), thân câu hỏi, phương án trắc nghiệm hoặc barem điểm tự luận từng ý, đáp án đúng và cột cố định.
            </p>

            {/* Checkbox lọc câu hỏi */}
            <div style={{ marginBottom: '20px', padding: '10px 14px', backgroundColor: '#f8fafc', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontSize: '13px', color: '#1e293b' }}>
                <input
                  type="checkbox"
                  checked={onlyApproved}
                  onChange={(e) => setOnlyApproved(e.target.checked)}
                  style={{ width: '16px', height: '16px' }}
                />
                <span style={{ fontWeight: 500 }}>Chỉ xuất các câu hỏi đã duyệt (Approved)</span>
              </label>
              <div style={{ fontSize: '11.5px', color: '#64748b', marginTop: '4px', marginLeft: '24px' }}>
                Khuyến nghị bật để đảm bảo ngân hàng đạt chuẩn nghiệm thu chính thức.
              </div>
            </div>
          </div>

          <button
            onClick={handleDownloadQuestions}
            disabled={downloadingType === 'questions'}
            style={{
              width: '100%',
              padding: '12px',
              backgroundColor: '#059669',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: 600,
              fontSize: '14px',
              cursor: downloadingType === 'questions' ? 'wait' : 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px'
            }}
          >
            <span>📥</span> {downloadingType === 'questions' ? 'Đang xuất tài liệu...' : 'Tải Ngân hàng câu hỏi (.docx / .zip)'}
          </button>
        </div>
      </div>

      {/* Hướng dẫn hoàn thiện hồ sơ nghiệm thu */}
      <div style={{
        backgroundColor: '#f8fafc',
        borderRadius: '8px',
        border: '1px dashed #cbd5e1',
        padding: '20px',
        fontSize: '13px',
        color: '#475569',
        lineHeight: '1.6'
      }}>
        <div style={{ fontWeight: 600, color: '#0f172a', marginBottom: '8px', fontSize: '14px' }}>
          📌 Lưu ý hoàn tất quy trình bàn giao ngân hàng câu hỏi:
        </div>
        <ol style={{ margin: 0, paddingLeft: '20px' }}>
          <li>Sau khi tải về, giảng viên kiểm tra lại ngày nghiệm thu và số quyết định thành lập hội đồng trên văn bản Word.</li>
          <li>In 01 bản BM-NHCHT-01 kèm danh sách câu hỏi để xin chữ ký của Chủ tịch Hội đồng và Giảng viên biên soạn.</li>
          <li>Nộp file mềm và bản cứng có chữ ký về Phòng Quản lý Đào tạo / Khảo thí theo đúng quy định tại QĐ-1059.</li>
        </ol>
      </div>
    </div>
  );
};

