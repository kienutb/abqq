import React, { useState, useEffect, useRef } from 'react';
import { Matrix, MatrixType, BloomLevel, CouncilInfo } from '../types';

interface MatrixViewProps {
  courseId: number;
  onMatrixApproved?: () => void;
}

const BLOOM_COLUMNS: { id: BloomLevel; label: string }[] = [
  { id: 'nho', label: 'Nhớ (1)' },
  { id: 'hieu', label: 'Hiểu (2)' },
  { id: 'van_dung', label: 'Vận dụng (3)' },
  { id: 'phan_tich', label: 'Phân tích (4)' },
  { id: 'danh_gia', label: 'Đánh giá (5)' },
  { id: 'sang_tao', label: 'Sáng tạo (6)' },
];

export const MatrixView: React.FC<MatrixViewProps> = ({ courseId, onMatrixApproved }) => {
  const [activeType, setActiveType] = useState<MatrixType>('exam_matrix');
  const [bankMatrix, setBankMatrix] = useState<Matrix | null>(null);
  const [examMatrix, setExamMatrix] = useState<Matrix | null>(null);
  const [council, setCouncil] = useState<CouncilInfo | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [calculating, setCalculating] = useState<boolean>(false);
  const [uploadingBm01, setUploadingBm01] = useState<boolean>(false);
  const [isEditMode, setIsEditMode] = useState<boolean>(false);
  const [showAddModuleForm, setShowAddModuleForm] = useState<boolean>(false);
  const [newModName, setNewModName] = useState<string>('');
  const [newModHours, setNewModHours] = useState<number>(5);
  const [newModClos, setNewModClos] = useState<string>('CLO1');
  const [savingModule, setSavingModule] = useState<boolean>(false);
  const [moduleNames, setModuleNames] = useState<Record<string, string>>({});
  const [renamingModuleId, setRenamingModuleId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState<string>('');
  const bm01InputRef = useRef<HTMLInputElement | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      // 1. Tải ma trận
      const matRes = await fetch(`/api/v1/courses/${courseId}/matrix`);
      if (!matRes.ok) throw new Error('Không thể tải dữ liệu ma trận');
      const matData = await matRes.json();
      setBankMatrix(matData.bank_matrix);
      setExamMatrix(matData.exam_matrix);

      // 2. Tải danh sách module (tên hiển thị) và thông tin hội đồng
      const [modRes, councilRes] = await Promise.all([
        fetch(`/api/v1/courses/${courseId}/modules`),
        fetch(`/api/v1/courses/${courseId}/council`),
      ]);
      if (modRes.ok) {
        const mods = await modRes.json();
        const nameMap: Record<string, string> = {};
        if (Array.isArray(mods)) {
          mods.forEach((m: any) => {
            if (m && m.id) nameMap[m.id] = m.ten || m.id;
          });
        }
        setModuleNames(nameMap);
      }
      if (councilRes.ok) {
        const cData = await councilRes.json();
        setCouncil(cData);
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (courseId) {
      loadData();
    }
  }, [courseId]);

  const handleGenerate = async () => {
    setCalculating(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/matrix/generate`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error?.message || 'Lỗi khi tính toán ma trận');
      setBankMatrix(data.bank_matrix);
      setExamMatrix(data.exam_matrix);
      setSuccessMsg('Đã tính toán phân bổ cả 2 ma trận thành công theo thuật toán xác định Largest Remainder.');
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setCalculating(false);
    }
  };

  const handleUploadBm01File = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setUploadingBm01(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('sync_bank_if_empty', 'true');
      const res = await fetch(`/api/v1/courses/${courseId}/matrix/upload-bm01`, {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.message || data.error?.message || 'Lỗi khi tải lên BM-NHCHT-01');
      setExamMatrix(data.exam_matrix);
      setBankMatrix(data.bank_matrix);
      setWarnings(data.warnings || []);
      setSuccessMsg(data.message || 'Đã cập nhật ma trận từ file BM-NHCHT-01.');
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setUploadingBm01(false);
      if (event.target) event.target.value = '';
    }
  };

  const handleCellChange = async (moduleId: string, bloomLevel: string, value: number) => {
    if (!isEditMode || value < 0) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/matrix/cell`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          matrix_type: activeType,
          module_id: moduleId,
          bloom_level: bloomLevel,
          new_value: value,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error?.message || 'Lỗi khi cập nhật ô');

      if (activeType === 'bank_matrix') {
        setBankMatrix(data.matrix);
      } else {
        setExamMatrix(data.matrix);
      }
      setWarnings(data.warnings || []);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleAddModule = async () => {
    if (!newModName.trim()) {
      setErrorMsg('Vui lòng nhập tên module mới.');
      return;
    }
    const clos = newModClos.split(',').map((s) => s.trim()).filter(Boolean);
    if (clos.length === 0) {
      setErrorMsg('Mỗi module cần ít nhất 1 CLO.');
      return;
    }
    setSavingModule(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/modules/add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ten: newModName.trim(),
          so_tiet: Math.max(1, newModHours || 5),
          clo_ids: clos,
          noi_dung: '',
          preserve_existing_matrix: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        const errObj = data.error || data;
        const details = Array.isArray(errObj.details) ? ': ' + errObj.details.join('; ') : '';
        throw new Error((errObj.message || 'Lỗi khi thêm module') + details);
      }
      setNewModName('');
      setShowAddModuleForm(false);
      setSuccessMsg('Đã thêm module mới vào cả 2 ma trận thành công.');
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setSavingModule(false);
    }
  };

  const handleRemoveModule = async (moduleId: string) => {
    const rows = currentMatrix?.rows || [];
    if (rows.length <= 1) {
      setErrorMsg('Không thể xóa module cuối cùng của học phần.');
      return;
    }
    const fallbackDest = rows.find((r) => r.module_id !== moduleId)?.module_id || null;
    setSavingModule(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/modules/remove`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          module_id: moduleId,
          transfer_clos_to: fallbackDest,
          preserve_existing_matrix: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        const errObj = data.error || data;
        const details = Array.isArray(errObj.details) ? ': ' + errObj.details.join('; ') : '';
        throw new Error((errObj.message || 'Lỗi khi xóa module') + details);
      }
      setSuccessMsg(`Đã xóa module ${moduleId} khỏi cả 2 ma trận thành công.`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setSavingModule(false);
    }
  };

  const handleStartRename = (moduleId: string) => {
    setRenamingModuleId(moduleId);
    setRenameValue(moduleNames[moduleId] || moduleId);
    setErrorMsg(null);
    setSuccessMsg(null);
  };

  const handleConfirmRename = async (moduleId: string) => {
    const trimmed = renameValue.trim();
    if (!trimmed) {
      setErrorMsg('Tên module mới không được để trống.');
      return;
    }
    setSavingModule(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/modules/rename`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          module_id: moduleId,
          new_name: trimmed,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        const errObj = data.error || data;
        const details = Array.isArray(errObj.details) ? ': ' + errObj.details.join('; ') : '';
        throw new Error((errObj.message || 'Lỗi khi đổi tên module') + details);
      }
      setRenamingModuleId(null);
      setRenameValue('');
      setSuccessMsg(`Đã đổi tên module ${moduleId} thành "${trimmed}" (giữ nguyên mã kiến thức và số liệu ma trận).`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setSavingModule(false);
    }
  };

  const handleSubmitReview = async () => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/matrix/submit-review`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) {
        const details = data.error?.details ? data.error.details.join('; ') : data.error?.message;
        throw new Error(details || 'Lỗi khi gửi duyệt ma trận');
      }
      setSuccessMsg('Đã chuyển ma trận sang trạng thái Chờ thẩm định (Pending Review).');
      loadData();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleApprove = async () => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/matrix/approve`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) {
        const details = data.error?.details ? data.error.details.join('; ') : data.error?.message;
        throw new Error(details || 'Lỗi khi duyệt ma trận');
      }
      setSuccessMsg('Cả hai ma trận đã được phê duyệt chính thức (Approved)!');
      setIsEditMode(false);
      setShowAddModuleForm(false);
      loadData();
      if (onMatrixApproved) onMatrixApproved();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleSaveCouncil = async () => {
    if (!council) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/council`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(council),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error?.message || 'Không thể lưu thông tin hội đồng');
      setCouncil(data);
      setSuccessMsg('Đã lưu thông tin giảng viên biên soạn và hội đồng nghiệm thu thành công.');
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const currentMatrix = activeType === 'exam_matrix' ? examMatrix : bankMatrix;
  const currentStatus = currentMatrix?.status || 'draft';

  if (loading) {
    return <div style={{ padding: '24px', textAlign: 'center' }}>Đang tải ma trận và hội đồng...</div>;
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Alert Messages */}
      {errorMsg && (
        <div style={{ padding: '12px 16px', backgroundColor: '#fef2f2', color: '#b91c1c', borderRadius: '6px', fontSize: '13px' }}>
          {errorMsg}
        </div>
      )}
      {successMsg && (
        <div style={{ padding: '12px 16px', backgroundColor: '#f0fdf4', color: '#15803d', borderRadius: '6px', fontSize: '13px' }}>
          {successMsg}
        </div>
      )}
      {warnings.length > 0 && (
        <div style={{ padding: '12px 16px', backgroundColor: '#fffbeb', border: '1px solid #fde68a', borderRadius: '6px', fontSize: '13px', color: '#92400e' }}>
          <strong>Cảnh báo ràng buộc (SPEC N3):</strong>
          <ul style={{ paddingLeft: '20px', marginTop: '4px' }}>
            {warnings.map((w, idx) => <li key={idx}>{w}</li>)}
          </ul>
        </div>
      )}

      {/* Workflow Status Bar (SPEC N8 & Prompt 05) */}
      <div style={{
        backgroundColor: '#ffffff',
        border: '1px solid #e2e8f0',
        borderRadius: '8px',
        padding: '16px 24px',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '16px',
        boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <span style={{ fontSize: '13px', fontWeight: 600, color: '#475569' }}>Trạng thái phê duyệt:</span>
          {currentStatus === 'draft' && (
            <span style={{ backgroundColor: '#f1f5f9', color: '#475569', padding: '4px 12px', borderRadius: '12px', fontSize: '12px', fontWeight: 600 }}>
              1. Dự thảo (Draft)
            </span>
          )}
          {currentStatus === 'pending_review' && (
            <span style={{ backgroundColor: '#fef9c3', color: '#854d0e', padding: '4px 12px', borderRadius: '12px', fontSize: '12px', fontWeight: 600 }}>
              2. Chờ thẩm định (Pending Review)
            </span>
          )}
          {currentStatus === 'approved' && (
            <span style={{ backgroundColor: '#dcfce7', color: '#15803d', padding: '4px 12px', borderRadius: '12px', fontSize: '12px', fontWeight: 600 }}>
              3. Đã duyệt (Approved)
            </span>
          )}
        </div>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <button
            onClick={() => {
              const next = !isEditMode;
              setIsEditMode(next);
              if (!next) setShowAddModuleForm(false);
            }}
            style={{
              padding: '8px 14px',
              backgroundColor: isEditMode ? '#f59e0b' : '#f1f5f9',
              color: isEditMode ? '#ffffff' : '#334155',
              border: isEditMode ? '1px solid #d97706' : '1px solid #cbd5e1',
              borderRadius: '6px',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            {isEditMode ? '🔓 Tắt chế độ chỉnh sửa' : '✏️ Bật chế độ chỉnh sửa'}
          </button>

          {isEditMode && (
            <button
              onClick={() => setShowAddModuleForm(!showAddModuleForm)}
              disabled={savingModule}
              style={{ padding: '8px 14px', backgroundColor: '#16a34a', color: '#ffffff', border: 'none', borderRadius: '6px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}
            >
              ➕ Thêm Module
            </button>
          )}

          <input
            ref={bm01InputRef}
            type="file"
            accept=".docx"
            onChange={handleUploadBm01File}
            style={{ display: 'none' }}
          />
          <button
            onClick={() => bm01InputRef.current?.click()}
            disabled={uploadingBm01}
            style={{ padding: '8px 14px', backgroundColor: '#f0f9ff', color: '#0369a1', border: '1px solid #7dd3fc', borderRadius: '6px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}
          >
            {uploadingBm01 ? 'Đang đọc BM-01...' : '📄 Tải lên BM-NHCHT-01'}
          </button>

          <button
            onClick={handleGenerate}
            disabled={!isEditMode || calculating || currentStatus === 'approved'}
            style={{ padding: '8px 14px', backgroundColor: '#f8fafc', border: '1px solid #cbd5e1', borderRadius: '6px', fontSize: '13px', cursor: isEditMode ? 'pointer' : 'not-allowed', opacity: isEditMode ? 1 : 0.6 }}
          >
            {calculating ? 'Đang tính...' : '⚡ Tính lại ma trận'}
          </button>

          {currentStatus === 'draft' && (
            <button
              onClick={handleSubmitReview}
              style={{ padding: '8px 16px', backgroundColor: '#eab308', color: '#ffffff', border: 'none', borderRadius: '6px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}
            >
              Gửi thẩm định
            </button>
          )}

          {currentStatus === 'pending_review' && (
            <button
              onClick={handleApprove}
              style={{ padding: '8px 18px', backgroundColor: '#16a34a', color: '#ffffff', border: 'none', borderRadius: '6px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}
            >
              Phê duyệt chính thức
            </button>
          )}

          {currentStatus === 'approved' && (
            <span style={{ fontSize: '13px', color: '#16a34a', fontWeight: 600, alignSelf: 'center' }}>
              ✓ Ma trận đã hoàn thiện
            </span>
          )}
        </div>
      </div>

      {/* Tabs chuyển đổi giữa 2 ma trận */}
      <div style={{ display: 'flex', gap: '8px', borderBottom: '1px solid #e2e8f0' }}>
        <button
          onClick={() => setActiveType('exam_matrix')}
          style={{
            padding: '10px 18px',
            background: 'none',
            border: 'none',
            fontSize: '14px',
            fontWeight: activeType === 'exam_matrix' ? 600 : 500,
            color: activeType === 'exam_matrix' ? '#2563eb' : '#64748b',
            borderBottom: activeType === 'exam_matrix' ? '2px solid #2563eb' : '2px solid transparent',
            cursor: 'pointer'
          }}
        >
          1. Ma trận cấu trúc đề thi (exam_matrix) {examMatrix ? `(${examMatrix.tong_cau} câu)` : ''}
        </button>
        <button
          onClick={() => setActiveType('bank_matrix')}
          style={{
            padding: '10px 18px',
            background: 'none',
            border: 'none',
            fontSize: '14px',
            fontWeight: activeType === 'bank_matrix' ? 600 : 500,
            color: activeType === 'bank_matrix' ? '#2563eb' : '#64748b',
            borderBottom: activeType === 'bank_matrix' ? '2px solid #2563eb' : '2px solid transparent',
            cursor: 'pointer'
          }}
        >
          2. Ma trận ngân hàng câu hỏi (bank_matrix) {bankMatrix ? `(${bankMatrix.tong_cau} câu)` : ''}
        </button>
      </div>

      {/* Form thêm nhanh Module khi bật chế độ chỉnh sửa */}
      {isEditMode && showAddModuleForm && (
        <div style={{ backgroundColor: '#f0fdf4', border: '1px solid #86efac', borderRadius: '8px', padding: '14px 18px', display: 'flex', flexWrap: 'wrap', gap: '10px', alignItems: 'flex-end' }}>
          <div style={{ flex: '2 1 200px' }}>
            <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#166534', marginBottom: '4px' }}>Tên Module mới</label>
            <input
              type="text"
              value={newModName}
              onChange={(e) => setNewModName(e.target.value)}
              placeholder="Ví dụ: Chương 5: Bảo mật hệ thống"
              style={{ width: '100%', padding: '6px 8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '13px' }}
            />
          </div>
          <div style={{ width: '90px' }}>
            <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#166534', marginBottom: '4px' }}>Số tiết</label>
            <input
              type="number"
              min="1"
              value={newModHours}
              onChange={(e) => setNewModHours(parseInt(e.target.value) || 1)}
              style={{ width: '100%', padding: '6px 8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '13px' }}
            />
          </div>
          <div style={{ flex: '1 1 140px' }}>
            <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#166534', marginBottom: '4px' }}>CLO (dấu phẩy)</label>
            <input
              type="text"
              value={newModClos}
              onChange={(e) => setNewModClos(e.target.value)}
              placeholder="CLO1, CLO2"
              style={{ width: '100%', padding: '6px 8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '13px' }}
            />
          </div>
          <button
            onClick={handleAddModule}
            disabled={savingModule}
            style={{ padding: '7px 14px', backgroundColor: '#16a34a', color: '#ffffff', border: 'none', borderRadius: '6px', fontSize: '13px', fontWeight: 600, cursor: 'pointer' }}
          >
            {savingModule ? 'Đang thêm...' : 'Lưu Module'}
          </button>
          <button
            onClick={() => setShowAddModuleForm(false)}
            style={{ padding: '7px 12px', backgroundColor: '#ffffff', color: '#475569', border: '1px solid #cbd5e1', borderRadius: '6px', fontSize: '13px', cursor: 'pointer' }}
          >
            Hủy
          </button>
        </div>
      )}

      {/* Bảng Ma trận */}
      {currentMatrix ? (
        <div style={{
          backgroundColor: '#ffffff',
          border: '1px solid #e2e8f0',
          borderRadius: '8px',
          overflowX: 'auto',
          boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
        }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ backgroundColor: '#f8fafc', borderBottom: '2px solid #cbd5e1', textAlign: 'center' }}>
                <th style={{ padding: '10px 12px', textAlign: 'left', width: '80px' }}>Module</th>
                <th style={{ padding: '10px 12px', textAlign: 'left', width: '90px' }}>CLO</th>
                {BLOOM_COLUMNS.map(col => (
                  <th key={col.id} style={{ padding: '10px 8px', width: '85px' }}>{col.label}</th>
                ))}
                <th style={{ padding: '10px 10px', width: '80px', backgroundColor: '#f1f5f9' }}>Tổng câu</th>
                <th style={{ padding: '10px 10px', width: '80px', backgroundColor: '#f1f5f9' }}>Tỉ lệ (%)</th>
                {isEditMode && <th style={{ padding: '10px 8px', width: '96px', backgroundColor: '#f8fafc', color: '#334155' }}>Thao tác</th>}
              </tr>
            </thead>
            <tbody>
              {currentMatrix.rows.map((row) => (
                <tr key={row.module_id} style={{ borderBottom: '1px solid #f1f5f9', textAlign: 'center' }}>
                  <td style={{ padding: '10px 12px', textAlign: 'left', fontWeight: 600 }}>
                    {renamingModuleId === row.module_id ? (
                      <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
                        <input
                          type="text"
                          value={renameValue}
                          onChange={(e) => setRenameValue(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') handleConfirmRename(row.module_id);
                            if (e.key === 'Escape') setRenamingModuleId(null);
                          }}
                          style={{ width: '160px', padding: '4px 6px', border: '1px solid #6366f1', borderRadius: '4px', fontSize: '12px' }}
                        />
                        <button
                          onClick={() => handleConfirmRename(row.module_id)}
                          disabled={savingModule}
                          style={{ padding: '4px 7px', backgroundColor: '#4f46e5', color: '#fff', border: 'none', borderRadius: '4px', fontSize: '11px', cursor: 'pointer' }}
                        >
                          Lưu
                        </button>
                        <button
                          onClick={() => setRenamingModuleId(null)}
                          style={{ padding: '4px 7px', backgroundColor: '#f1f5f9', color: '#475569', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '11px', cursor: 'pointer' }}
                        >
                          Hủy
                        </button>
                      </div>
                    ) : (
                      <div>
                        <span>{row.module_id}</span>
                        {moduleNames[row.module_id] && moduleNames[row.module_id] !== row.module_id && (
                          <div style={{ fontSize: '11px', color: '#475569', fontWeight: 400 }}>{moduleNames[row.module_id]}</div>
                        )}
                      </div>
                    )}
                  </td>
                  <td style={{ padding: '10px 12px', textAlign: 'left', color: '#64748b' }}>{row.clo_ids.join(', ')}</td>
                  {BLOOM_COLUMNS.map(col => (
                    <td key={col.id} style={{ padding: '6px 4px' }}>
                      {isEditMode ? (
                        <input
                          type="number"
                          min="0"
                          value={row.bloom[col.id] || 0}
                          onChange={(e) => handleCellChange(row.module_id, col.id, parseInt(e.target.value) || 0)}
                          style={{
                            width: '56px',
                            textAlign: 'center',
                            padding: '4px',
                            border: '1px solid #cbd5e1',
                            borderRadius: '4px',
                            fontSize: '13px',
                            fontWeight: 500
                          }}
                        />
                      ) : (
                        <span style={{ fontWeight: 500, color: '#1e293b' }}>{row.bloom[col.id] || 0}</span>
                      )}
                    </td>
                  ))}
                  <td style={{ padding: '10px 10px', fontWeight: 600, backgroundColor: '#f8fafc' }}>
                    {row.tong}
                  </td>
                  <td style={{ padding: '10px 10px', fontWeight: 500, color: '#0369a1', backgroundColor: '#f8fafc' }}>
                    {row.ti_le.toFixed(2)}%
                  </td>
                  {isEditMode && (
                    <td style={{ padding: '6px 4px' }}>
                      <div style={{ display: 'flex', justifyContent: 'center', gap: '4px' }}>
                        <button
                          onClick={() => handleStartRename(row.module_id)}
                          disabled={savingModule}
                          title={`Đổi tên module ${row.module_id}`}
                          style={{
                            padding: '4px 7px',
                            backgroundColor: '#eef2ff',
                            color: '#4338ca',
                            border: '1px solid #c7d2fe',
                            borderRadius: '4px',
                            fontSize: '12px',
                            cursor: 'pointer',
                          }}
                        >
                          ✏️
                        </button>
                        <button
                          onClick={() => handleRemoveModule(row.module_id)}
                          disabled={savingModule || currentMatrix.rows.length <= 1}
                          title={currentMatrix.rows.length <= 1 ? 'Không thể xóa module cuối cùng' : `Xóa module ${row.module_id}`}
                          style={{
                            padding: '4px 7px',
                            backgroundColor: '#fef2f2',
                            color: '#dc2626',
                            border: '1px solid #fecaca',
                            borderRadius: '4px',
                            fontSize: '12px',
                            cursor: currentMatrix.rows.length <= 1 ? 'not-allowed' : 'pointer',
                            opacity: currentMatrix.rows.length <= 1 ? 0.45 : 1,
                          }}
                        >
                          🗑️
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
              <tr style={{ backgroundColor: '#f1f5f9', fontWeight: 700, borderTop: '2px solid #cbd5e1', textAlign: 'center' }}>
                <td style={{ padding: '12px', textAlign: 'left' }} colSpan={2}>TỔNG CỘNG</td>
                {BLOOM_COLUMNS.map(col => (
                  <td key={col.id} style={{ padding: '12px 8px' }}>
                    {currentMatrix.tong_cot[col.id] || 0}
                  </td>
                ))}
                <td style={{ padding: '12px', color: '#2563eb' }}>
                  {currentMatrix.tong_cau}
                </td>
                <td style={{ padding: '12px', color: '#059669' }}>
                  {currentMatrix.tong_cau > 0 ? '100.00%' : '0.00%'}
                </td>
                {isEditMode && <td style={{ padding: '12px 4px' }} />}
              </tr>
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '32px', textAlign: 'center', color: '#64748b' }}>
          Chưa có ma trận nào được tính toán. Nhấn "⚡ Tính lại ma trận" để khởi tạo.
        </div>
      )}

      {/* Form Thông tin Hội đồng & Quyết định (SPEC N8 & BM-01) */}
      {council && (
        <div style={{
          backgroundColor: '#ffffff',
          border: '1px solid #e2e8f0',
          borderRadius: '8px',
          padding: '24px',
          boxShadow: '0 1px 3px rgba(0,0,0,0.05)',
          display: 'flex',
          flexDirection: 'column',
          gap: '16px'
        }}>
          <h3 style={{ fontSize: '16px', fontWeight: 600, color: '#0f172a' }}>
            Thông tin Giảng viên biên soạn & Hội đồng thẩm định (BM-NHCHT-01)
          </h3>
          <p style={{ fontSize: '12px', color: '#64748b' }}>
            Thông tin hành chính dùng để điền biểu mẫu BM-01 khi xuất file Word chính thức.
          </p>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '16px' }}>
            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Chủ tịch hội đồng
              </label>
              <input
                type="text"
                value={council.chu_tich || ''}
                disabled={currentStatus === 'approved'}
                onChange={(e) => setCouncil({ ...council, chu_tich: e.target.value })}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '13px' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Thư ký hội đồng
              </label>
              <input
                type="text"
                value={council.thu_ky || ''}
                disabled={currentStatus === 'approved'}
                onChange={(e) => setCouncil({ ...council, thu_ky: e.target.value })}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '13px' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Số quyết định thành lập HĐ
              </label>
              <input
                type="text"
                value={council.so_quyet_dinh || ''}
                disabled={currentStatus === 'approved'}
                onChange={(e) => setCouncil({ ...council, so_quyet_dinh: e.target.value })}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '13px' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Ngày ký quyết định
              </label>
              <input
                type="text"
                value={council.ngay_quyet_dinh || ''}
                disabled={currentStatus === 'approved'}
                onChange={(e) => setCouncil({ ...council, ngay_quyet_dinh: e.target.value })}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '13px' }}
              />
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '8px' }}>
            <button
              onClick={handleSaveCouncil}
              disabled={currentStatus === 'approved'}
              style={{ padding: '8px 18px', backgroundColor: '#ffffff', border: '1px solid #cbd5e1', borderRadius: '6px', fontSize: '13px', cursor: 'pointer' }}
            >
              Lưu thông tin hội đồng
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
