import React, { useState, useEffect } from 'react';
import { ExamConfig, ModuleItem } from '../types';

interface PolicyAndModuleViewProps {
  courseId: number;
  onPolicyConfirmed?: () => void;
}

export const PolicyAndModuleView: React.FC<PolicyAndModuleViewProps> = ({ courseId, onPolicyConfirmed }) => {
  const [config, setConfig] = useState<ExamConfig | null>(null);
  const [modules, setModules] = useState<ModuleItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Thao tác đổi tên
  const [renameId, setRenameId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState<string>('');

  const loadData = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      // 1. Tải Exam Policy
      const policyRes = await fetch(`/api/v1/courses/${courseId}/exam-policy`);
      if (!policyRes.ok) throw new Error('Không thể tải chính sách thi');
      const policyData = await policyRes.json();
      setConfig(policyData);

      // 2. Tải danh sách Module
      const modRes = await fetch(`/api/v1/courses/${courseId}/modules`);
      if (!modRes.ok) throw new Error('Không thể tải danh sách module');
      const modData = await modRes.json();
      setModules(modData);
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

  const handleFormatChange = async (newFormat: string) => {
    if (!config) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/exam-policy/propose?hinh_thuc=${encodeURIComponent(newFormat)}`);
      if (res.ok) {
        const data = await res.json();
        if (data && data.config) {
          setConfig(data.config);
          setSuccessMsg('Đã tự động đồng bộ các tham số (thời gian, số câu, quy mô ngân hàng) theo hình thức thi mới.');
          return;
        }
      }
    } catch (err) {
      console.warn('Propose policy on format change failed:', err);
    }
    setConfig({ ...config, hinh_thuc: newFormat as any });
  };

  const handleSavePolicy = async () => {
    if (!config) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/exam-policy`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error?.message || 'Lỗi khi lưu chính sách');
      setConfig(data);
      setSuccessMsg('Đã lưu các tùy chỉnh chính sách đề thi thành công.');
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleConfirmPolicy = async () => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/exam-policy/confirm`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) {
        const details = data.error?.details ? data.error.details.join('; ') : data.error?.message;
        throw new Error(details || 'Lỗi khi xác nhận chính sách thi');
      }
      setSuccessMsg('Chính sách thi đã được xác nhận chính thức theo QĐ-1059!');
      if (onPolicyConfirmed) onPolicyConfirmed();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleRename = async (moduleId: string) => {
    if (!renameValue.trim()) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/modules/rename`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ module_id: moduleId, new_name: renameValue.trim() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error?.message || 'Lỗi khi đổi tên module');
      setModules(data);
      setRenameId(null);
      setRenameValue('');
      setSuccessMsg('Đã cập nhật tên module (Mã kiến thức C1, C2... giữ nguyên).');
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  if (loading) {
    return <div style={{ padding: '24px', textAlign: 'center' }}>Đang tải dữ liệu chính sách và module...</div>;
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

      {/* Part A: Exam Policy */}
      {config && (
        <div style={{
          backgroundColor: '#ffffff',
          border: '1px solid #e2e8f0',
          borderRadius: '8px',
          padding: '24px',
          boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
            <div>
              <h3 style={{ fontSize: '16px', fontWeight: 600, color: '#0f172a' }}>
                Chính sách đề thi & Quy mô ngân hàng (QĐ-1059)
              </h3>
              <p style={{ fontSize: '12px', color: '#64748b' }}>
                Hệ thống đề xuất tự động kèm nguồn provenance; giảng viên có thể điều chỉnh và xác nhận.
              </p>
            </div>
            {config.is_confirmed && (
              <span style={{ backgroundColor: '#dcfce7', color: '#15803d', padding: '4px 10px', borderRadius: '12px', fontSize: '12px', fontWeight: 600 }}>
                ✓ Đã xác nhận chính sách
              </span>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '16px', marginBottom: '16px' }}>
            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Hình thức thi
              </label>
              <select
                value={config.hinh_thuc}
                disabled={config.is_confirmed}
                onChange={(e) => handleFormatChange(e.target.value)}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '14px' }}
              >
                <option value="trac_nghiem">Trắc nghiệm</option>
                <option value="tu_luan">Tự luận</option>
                <option value="tn_ket_hop_tl">Trắc nghiệm kết hợp Tự luận</option>
                <option value="van_dap">Vấn đáp</option>
              </select>
              <span style={{ fontSize: '11px', color: '#64748b' }}>Nguồn: {config.nguon?.hinh_thuc || 'qd1059'}</span>
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Thời gian làm bài (phút)
              </label>
              <input
                type="number"
                value={config.thoi_gian_lam_bai_phut || 60}
                disabled={config.is_confirmed}
                onChange={(e) => setConfig({ ...config, thoi_gian_lam_bai_phut: parseInt(e.target.value) || 60 })}
                style={{ width: '100%', padding: '8px', border: '1px solid #cbd5e1', borderRadius: '4px', fontSize: '14px' }}
              />
              <span style={{ fontSize: '11px', color: '#64748b' }}>Theo Điều 10 QĐ-1059</span>
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                Quy mô ngân hàng tối thiểu
              </label>
              <div style={{ padding: '8px 12px', backgroundColor: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '4px', fontSize: '14px', fontWeight: 600, color: '#1e293b' }}>
                {config.hinh_thuc === 'trac_nghiem' && `${config.quy_mo_ngan_hang.trac_nghiem} câu trắc nghiệm`}
                {config.hinh_thuc === 'tu_luan' && `${config.quy_mo_ngan_hang.tu_luan} câu tự luận`}
                {config.hinh_thuc === 'tn_ket_hop_tl' && `${config.quy_mo_ngan_hang.trac_nghiem} câu TN + ${config.quy_mo_ngan_hang.tu_luan} câu TL`}
                {config.hinh_thuc === 'van_dap' && `${config.quy_mo_ngan_hang.van_dap} câu vấn đáp`}
              </div>
              <span style={{ fontSize: '11px', color: '#64748b' }}>Theo Điều 25 QĐ-1059</span>
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '12px' }}>
            <button
              onClick={handleSavePolicy}
              disabled={config.is_confirmed}
              style={{ padding: '8px 16px', border: '1px solid #cbd5e1', borderRadius: '6px', background: '#ffffff', cursor: 'pointer', fontSize: '13px' }}
            >
              Lưu thay đổi
            </button>
            <button
              onClick={handleConfirmPolicy}
              disabled={config.is_confirmed}
              style={{ padding: '8px 20px', borderRadius: '6px', background: config.is_confirmed ? '#16a34a' : '#2563eb', color: '#ffffff', border: 'none', cursor: 'pointer', fontSize: '13px', fontWeight: 600 }}
            >
              {config.is_confirmed ? '✓ Đã xác nhận' : 'Xác nhận chính sách thi'}
            </button>
          </div>
        </div>
      )}

      {/* Part B: Module Management */}
      <div style={{
        backgroundColor: '#ffffff',
        border: '1px solid #e2e8f0',
        borderRadius: '8px',
        padding: '24px',
        boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
          <div>
            <h3 style={{ fontSize: '16px', fontWeight: 600, color: '#0f172a' }}>
              Quản lý Module học phần (SPEC N17)
            </h3>
            <p style={{ fontSize: '12px', color: '#64748b' }}>
              Các module được khởi tạo từ chương đề cương. Giảng viên được đổi tên, thêm, bớt, tách, gộp bằng thuật toán xác định.
            </p>
          </div>
        </div>

        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
          <thead>
            <tr style={{ backgroundColor: '#f8fafc', borderBottom: '1px solid #e2e8f0', textAlign: 'left' }}>
              <th style={{ padding: '10px 12px', width: '70px' }}>Mã</th>
              <th style={{ padding: '10px 12px' }}>Tên Module / Chương</th>
              <th style={{ padding: '10px 12px', width: '80px' }}>Số tiết</th>
              <th style={{ padding: '10px 12px', width: '90px' }}>Mã KT</th>
              <th style={{ padding: '10px 12px', width: '120px' }}>CLO</th>
              <th style={{ padding: '10px 12px', width: '140px', textAlign: 'center' }}>Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {modules.map((m) => (
              <tr key={m.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                <td style={{ padding: '10px 12px', fontWeight: 600 }}>{m.id}</td>
                <td style={{ padding: '10px 12px' }}>
                  {renameId === m.id ? (
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <input
                        type="text"
                        value={renameValue}
                        onChange={(e) => setRenameValue(e.target.value)}
                        style={{ padding: '4px 8px', border: '1px solid #2563eb', borderRadius: '4px', fontSize: '13px', width: '100%' }}
                      />
                      <button onClick={() => handleRename(m.id)} style={{ padding: '4px 8px', background: '#2563eb', color: '#fff', border: 'none', borderRadius: '4px', fontSize: '12px', cursor: 'pointer' }}>Lưu</button>
                      <button onClick={() => setRenameId(null)} style={{ padding: '4px 8px', background: '#e2e8f0', border: 'none', borderRadius: '4px', fontSize: '12px', cursor: 'pointer' }}>Hủy</button>
                    </div>
                  ) : (
                    <span>{m.ten}</span>
                  )}
                </td>
                <td style={{ padding: '10px 12px' }}>{m.so_tiet}</td>
                <td style={{ padding: '10px 12px', color: '#0369a1', fontWeight: 600 }}>{m.ma_kien_thuc}</td>
                <td style={{ padding: '10px 12px', color: '#64748b' }}>{m.clo_ids.join(', ')}</td>
                <td style={{ padding: '10px 12px', textAlign: 'center' }}>
                  <button
                    onClick={() => { setRenameId(m.id); setRenameValue(m.ten); }}
                    style={{ background: 'none', border: 'none', color: '#2563eb', cursor: 'pointer', fontSize: '12px', textDecoration: 'underline' }}
                  >
                    Đổi tên
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

