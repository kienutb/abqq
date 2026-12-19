import React, { useState } from 'react';
import { Syllabus, CLO, ModuleSource } from '../types';

interface SyllabusViewProps {
  onSyllabusConfirmed?: (courseId: number, syllabus: Syllabus) => void;
}

export const SyllabusView: React.FC<SyllabusViewProps> = ({ onSyllabusConfirmed }) => {
  const [file, setFile] = useState<File | null>(null);
  const [bm01File, setBm01File] = useState<File | null>(null);
  const [bankFile, setBankFile] = useState<File | null>(null);
  const [syncBankIfEmpty, setSyncBankIfEmpty] = useState<boolean>(true);
  const [uploading, setUploading] = useState<boolean>(false);
  const [syllabus, setSyllabus] = useState<Syllabus | null>(null);
  const [courseId, setCourseId] = useState<number | null>(null);
  const [isConfirmed, setIsConfirmed] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setFile(e.target.files[0]);
      setErrorMsg(null);
    }
  };

  const handleBm01FileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setBm01File(e.target.files[0]);
      setErrorMsg(null);
    } else {
      setBm01File(null);
    }
  };

  const handleBankFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setBankFile(e.target.files[0]);
      setErrorMsg(null);
    } else {
      setBankFile(null);
    }
  };

  const handleUpload = async () => {
    if (!file) {
      setErrorMsg('Vui lòng chọn tệp đề cương chi tiết (PDF hoặc DOCX).');
      return;
    }

    setUploading(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    const formData = new FormData();
    formData.append('file', file);
    if (bm01File) {
      formData.append('bm01_file', bm01File);
      formData.append('sync_bank_if_empty', syncBankIfEmpty ? 'true' : 'false');
    }
    if (bankFile) {
      formData.append('bank_file', bankFile);
      formData.append('replace_existing_bank', 'true');
    }

    try {
      const response = await fetch('/api/v1/syllabus/upload', {
        method: 'POST',
        body: formData,
      });

      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error?.message || data.message || 'Lỗi khi tải lên và phân tích đề cương');
      }

      setCourseId(data.course_id);
      setSyllabus(data.syllabus);
      setIsConfirmed(Boolean(data.bm01_import || data.bank_import));
      const extras: string[] = [];
      if (data.bm01_import) {
        extras.push(`Ma trận BM-01 (${data.bm01_import.imported_exam_total} câu đề thi / ${data.bm01_import.imported_bank_total} câu ngân hàng)`);
      }
      if (data.bank_import) {
        extras.push(`Ngân hàng câu hỏi (${data.bank_import.imported_count} câu)`);
      }
      const extraText = extras.length > 0 ? ` — Đã nạp kèm: ${extras.join(' & ')}` : '';
      setSuccessMsg(`Đã trích xuất thành công: ${data.ten_hoc_phan} (${data.ma_hoc_phan})${extraText}`);
    } catch (err: any) {
      setErrorMsg(err.message || 'Lỗi kết nối máy chủ');
    } finally {
      setUploading(false);
    }
  };

  const handleFieldChange = (field: keyof Syllabus, value: any) => {
    if (!syllabus) return;
    setSyllabus({ ...syllabus, [field]: value });
  };

  const handleSaveDraft = async () => {
    if (!courseId || !syllabus) return;
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const response = await fetch(`/api/v1/syllabus/${courseId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(syllabus),
      });

      const updated = await response.json();
      if (!response.ok) {
        throw new Error(updated.error?.message || 'Không thể lưu chỉnh sửa');
      }

      setSyllabus(updated);
      setSuccessMsg('Đã lưu các chỉnh sửa thông tin đề cương thành công.');
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleConfirm = async () => {
    if (!courseId || !syllabus) return;
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const response = await fetch(`/api/v1/syllabus/${courseId}/confirm`, {
        method: 'POST',
      });

      const res = await response.json();
      if (!response.ok) {
        throw new Error(res.error?.message || 'Không thể xác nhận đề cương');
      }

      setIsConfirmed(true);
      setSuccessMsg('Đề cương đã được xác nhận chính thức! Bạn có thể chuyển sang bước tiếp theo.');
      if (onSyllabusConfirmed) {
        onSyllabusConfirmed(courseId, syllabus);
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Box Upload */}
      <div style={{
        backgroundColor: '#ffffff',
        border: '1px solid #e2e8f0',
        borderRadius: '8px',
        padding: '24px',
        boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
      }}>
        <h3 style={{ fontSize: '16px', fontWeight: 600, marginBottom: '8px' }}>
          Tiếp nhận Đề cương chi tiết học phần
        </h3>
        <p style={{ fontSize: '13px', color: '#64748b', marginBottom: '16px' }}>
          Đầu vào bắt buộc (PDF hoặc DOCX). Hệ thống sẽ tự động trích xuất thông tin học phần, chuẩn đầu ra (CLO) và phân rã các chương thành Module.
        </p>

        <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
          <input
            type="file"
            accept=".pdf,.docx"
            onChange={handleFileChange}
            style={{
              padding: '8px 12px',
              border: '1px solid #cbd5e1',
              borderRadius: '6px',
              fontSize: '14px'
            }}
          />
          <button
            onClick={handleUpload}
            disabled={uploading || !file}
            style={{
              backgroundColor: uploading || !file ? '#94a3b8' : '#2563eb',
              color: '#ffffff',
              border: 'none',
              padding: '9px 18px',
              borderRadius: '6px',
              fontWeight: 500,
              fontSize: '14px',
              cursor: uploading || !file ? 'not-allowed' : 'pointer'
            }}
          >
            {uploading ? 'Đang trích xuất & nạp dữ liệu...' : 'Tải lên & Trích xuất'}
          </button>
        </div>

        {/* Tùy chọn tải kèm BM-NHCHT-01 và Ngân hàng câu hỏi có sẵn */}
        <div style={{
          marginTop: '16px',
          padding: '16px',
          backgroundColor: '#f8fafc',
          border: '1px solid #e2e8f0',
          borderRadius: '8px',
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
          gap: '16px'
        }}>
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: '#0369a1', marginBottom: '4px' }}>
              Tùy chọn 1: Tải kèm Ma trận cấu trúc (BM-NHCHT-01 - .docx)
            </label>
            <input
              type="file"
              accept=".docx"
              onChange={handleBm01FileChange}
              style={{ width: '100%', fontSize: '13px', marginBottom: '6px' }}
            />
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#475569' }}>
              <input
                type="checkbox"
                checked={syncBankIfEmpty}
                onChange={(e) => setSyncBankIfEmpty(e.target.checked)}
              />
              Tự suy ra Ma trận Ngân hàng (Mục 6) nếu file chỉ có Mục 5
            </label>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: '#15803d', marginBottom: '4px' }}>
              Tùy chọn 2: Tải kèm Ngân hàng câu hỏi có sẵn (.docx, .xlsx, .csv, .json, .txt)
            </label>
            <input
              type="file"
              accept=".docx,.xlsx,.csv,.json,.txt"
              onChange={handleBankFileChange}
              style={{ width: '100%', fontSize: '13px', marginBottom: '6px' }}
            />
            <div style={{ fontSize: '12px', color: '#64748b' }}>
              Tự động nạp câu hỏi vào ngân hàng (và hiệu chỉnh ma trận nếu không tải kèm BM-01).
            </div>
          </div>
        </div>

        {errorMsg && (
          <div style={{ marginTop: '12px', padding: '10px 14px', backgroundColor: '#fef2f2', color: '#b91c1c', borderRadius: '6px', fontSize: '13px' }}>
            {errorMsg}
          </div>
        )}

        {successMsg && (
          <div style={{ marginTop: '12px', padding: '10px 14px', backgroundColor: '#f0fdf4', color: '#15803d', borderRadius: '6px', fontSize: '13px' }}>
            {successMsg}
          </div>
        )}
      </div>

      {/* Hiển thị kết quả trích xuất */}
      {syllabus && (
        <div style={{
          backgroundColor: '#ffffff',
          border: '1px solid #e2e8f0',
          borderRadius: '8px',
          padding: '24px',
          boxShadow: '0 1px 3px rgba(0,0,0,0.05)',
          display: 'flex',
          flexDirection: 'column',
          gap: '20px'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 style={{ fontSize: '16px', fontWeight: 600 }}>
              Dữ liệu trích xuất & Kiểm tra trước khi duyệt
            </h3>
            {isConfirmed && (
              <span style={{
                backgroundColor: '#dcfce7',
                color: '#15803d',
                padding: '4px 10px',
                borderRadius: '12px',
                fontSize: '12px',
                fontWeight: 600
              }}>
                ✓ Đã xác nhận
              </span>
            )}
          </div>

          {/* Cảnh báo (nếu có) */}
          {syllabus.warnings && syllabus.warnings.length > 0 && (
            <div style={{ backgroundColor: '#fffbeb', border: '1px solid #fde68a', borderRadius: '6px', padding: '12px 16px' }}>
              <div style={{ fontWeight: 600, color: '#b45309', fontSize: '13px', marginBottom: '4px' }}>
                Lưu ý từ bộ trích xuất:
              </div>
              <ul style={{ paddingLeft: '20px', color: '#92400e', fontSize: '12px' }}>
                {syllabus.warnings.map((w, idx) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Form thông tin chung */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '16px' }}>
            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Tên học phần
              </label>
              <input
                type="text"
                value={syllabus.ten_hoc_phan}
                disabled={isConfirmed}
                onChange={(e) => handleFieldChange('ten_hoc_phan', e.target.value)}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '14px' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Mã học phần
              </label>
              <input
                type="text"
                value={syllabus.ma_hoc_phan}
                disabled={isConfirmed}
                onChange={(e) => handleFieldChange('ma_hoc_phan', e.target.value)}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '14px' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Số tín chỉ
              </label>
              <input
                type="number"
                value={syllabus.so_tin_chi}
                disabled={isConfirmed}
                onChange={(e) => handleFieldChange('so_tin_chi', parseInt(e.target.value) || 1)}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '14px' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Hình thức thi (trong đề cương)
              </label>
              <input
                type="text"
                value={syllabus.hinh_thuc_thi || ''}
                placeholder="Chưa xác định"
                disabled={isConfirmed}
                onChange={(e) => handleFieldChange('hinh_thuc_thi', e.target.value)}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '14px' }}
              />
            </div>
          </div>

          {/* Bảng CLO */}
          <div>
            <h4 style={{ fontSize: '14px', fontWeight: 600, marginBottom: '8px', color: '#1e293b' }}>
              Danh sách Chuẩn đầu ra (CLO) — Giữ nguyên văn
            </h4>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
              <thead>
                <tr style={{ backgroundColor: '#f8fafc', borderBottom: '1px solid #e2e8f0', textAlign: 'left' }}>
                  <th style={{ padding: '8px 12px', width: '90px' }}>Mã CLO</th>
                  <th style={{ padding: '8px 12px' }}>Nội dung chuẩn đầu ra</th>
                </tr>
              </thead>
              <tbody>
                {syllabus.clos.map((clo, idx) => (
                  <tr key={clo.id || idx} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '8px 12px', fontWeight: 600, color: '#2563eb' }}>{clo.id}</td>
                    <td style={{ padding: '8px 12px' }}>{clo.noi_dung}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Bảng Modules */}
          <div>
            <h4 style={{ fontSize: '14px', fontWeight: 600, marginBottom: '8px', color: '#1e293b' }}>
              Danh sách Module (Khởi tạo từ các chương đề cương)
            </h4>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
              <thead>
                <tr style={{ backgroundColor: '#f8fafc', borderBottom: '1px solid #e2e8f0', textAlign: 'left' }}>
                  <th style={{ padding: '8px 12px', width: '70px' }}>Mã</th>
                  <th style={{ padding: '8px 12px' }}>Tên Module / Chương</th>
                  <th style={{ padding: '8px 12px', width: '75px' }}>Số tiết</th>
                  <th style={{ padding: '8px 12px', width: '90px' }}>Mã KT</th>
                  <th style={{ padding: '8px 12px' }}>CLO liên quan</th>
                </tr>
              </thead>
              <tbody>
                {syllabus.modules.map((mod) => (
                  <tr key={mod.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '8px 12px', fontWeight: 600 }}>{mod.id}</td>
                    <td style={{ padding: '8px 12px' }}>{mod.ten}</td>
                    <td style={{ padding: '8px 12px' }}>{mod.so_tiet}</td>
                    <td style={{ padding: '8px 12px', color: '#0369a1', fontWeight: 500 }}>{mod.ma_kien_thuc}</td>
                    <td style={{ padding: '8px 12px', color: '#64748b' }}>{mod.clo_ids.join(', ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Nút hành động */}
          <div style={{ display: 'flex', gap: '12px', justifyContent: 'flex-end', marginTop: '12px' }}>
            <button
              onClick={handleSaveDraft}
              disabled={isConfirmed}
              style={{
                backgroundColor: '#ffffff',
                border: '1px solid #cbd5e1',
                padding: '8px 16px',
                borderRadius: '6px',
                fontSize: '13px',
                fontWeight: 500,
                cursor: isConfirmed ? 'not-allowed' : 'pointer',
                color: '#334155'
              }}
            >
              Lưu chỉnh sửa
            </button>
            <button
              onClick={handleConfirm}
              disabled={isConfirmed}
              style={{
                backgroundColor: isConfirmed ? '#16a34a' : '#2563eb',
                color: '#ffffff',
                border: 'none',
                padding: '8px 20px',
                borderRadius: '6px',
                fontSize: '13px',
                fontWeight: 600,
                cursor: isConfirmed ? 'default' : 'pointer'
              }}
            >
              {isConfirmed ? '✓ Đã xác nhận đề cương' : 'Xác nhận đề cương & Tiếp tục'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

