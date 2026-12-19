import React, { useState, useEffect } from 'react';

interface MaterialInfo {
  id: number;
  course_id: number;
  file_name: string;
  file_type: 'pdf' | 'docx' | 'pptx';
  file_size_bytes: number;
  file_hash: string;
  total_chunks: number;
  created_at: string;
}

interface MaterialChunk {
  id: number;
  material_id: number;
  chunk_id: string;
  file_name: string;
  page_or_slide: string;
  text: string;
  module_id?: string;
  clo_ids: string[];
  needs_review: boolean;
  chunk_hash: string;
}

interface RetrievalResult {
  context: string;
  source_refs: string[];
  has_material: boolean;
  chunks: MaterialChunk[];
}

interface MaterialViewProps {
  courseId: number;
  onProceedToAuthoring?: () => void;
}

export const MaterialView: React.FC<MaterialViewProps> = ({ courseId, onProceedToAuthoring }) => {
  const [materials, setMaterials] = useState<MaterialInfo[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [uploading, setUploading] = useState<boolean>(false);
  const [selectedMaterialId, setSelectedMaterialId] = useState<number | null>(null);
  const [chunks, setChunks] = useState<MaterialChunk[]>([]);
  const [loadingChunks, setLoadingChunks] = useState<boolean>(false);
  
  // Test retrieval
  const [testQuery, setTestQuery] = useState<string>('');
  const [retrievalResult, setRetrievalResult] = useState<RetrievalResult | null>(null);
  const [retrieving, setRetrieving] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const fetchMaterials = async () => {
    try {
      setLoading(true);
      const res = await fetch(`/api/v1/courses/${courseId}/materials`);
      if (res.ok) {
        const data = await res.json();
        setMaterials(data);
        if (data.length > 0 && !selectedMaterialId) {
          setSelectedMaterialId(data[0].id);
        }
      }
    } catch (err: any) {
      setErrorMessage('Không thể tải danh sách tài liệu tham khảo.');
    } finally {
      setLoading(false);
    }
  };

  const fetchChunks = async (matId: number) => {
    try {
      setLoadingChunks(true);
      const res = await fetch(`/api/v1/courses/${courseId}/materials/${matId}/chunks`);
      if (res.ok) {
        const data = await res.json();
        setChunks(data);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoadingChunks(false);
    }
  };

  useEffect(() => {
    fetchMaterials();
  }, [courseId]);

  useEffect(() => {
    if (selectedMaterialId) {
      fetchChunks(selectedMaterialId);
    } else {
      setChunks([]);
    }
  }, [selectedMaterialId]);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setErrorMessage(null);
    setSuccessMessage(null);

    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch(`/api/v1/courses/${courseId}/materials/upload`, {
        method: 'POST',
        body: formData,
      });

      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData?.error?.message || 'Lỗi khi tải tài liệu lên');
      }

      const uploaded: MaterialInfo = await res.json();
      setSuccessMessage(`Đã xử lý tài liệu '${uploaded.file_name}' (${uploaded.total_chunks} đoạn trích xuất).`);
      await fetchMaterials();
      setSelectedMaterialId(uploaded.id);
    } catch (err: any) {
      setErrorMessage(err.message || 'Không thể tải lên tài liệu.');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const handleDelete = async (matId: number, fileName: string) => {
    if (!window.confirm(`Bạn có chắc chắn muốn xóa tài liệu '${fileName}' không?`)) return;

    try {
      const res = await fetch(`/api/v1/courses/${courseId}/materials/${matId}`, {
        method: 'DELETE',
      });
      if (res.ok) {
        setSuccessMessage(`Đã xóa tài liệu '${fileName}'.`);
        if (selectedMaterialId === matId) {
          setSelectedMaterialId(null);
        }
        await fetchMaterials();
      }
    } catch (err) {
      setErrorMessage('Không thể xóa tài liệu.');
    }
  };

  const handleTestRetrieve = async () => {
    if (!testQuery.trim()) return;
    setRetrieving(true);
    setRetrievalResult(null);

    try {
      const res = await fetch(`/api/v1/courses/${courseId}/materials/retrieve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: testQuery, top_k: 3 }),
      });
      if (res.ok) {
        const data = await res.json();
        setRetrievalResult(data);
      }
    } catch (err) {
      setErrorMessage('Lỗi khi tra cứu ngữ liệu.');
    } finally {
      setRetrieving(false);
    }
  };

  const formatFileSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Banner hướng dẫn tùy chọn */}
      <div style={{
        backgroundColor: '#f8fafc',
        border: '1px solid #cbd5e1',
        borderRadius: '8px',
        padding: '16px 20px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
      }}>
        <div>
          <h2 style={{ fontSize: '18px', fontWeight: 600, color: '#0f172a', margin: 0 }}>
            Tài liệu tham khảo, Giáo trình & Bài giảng (Tùy chọn)
          </h2>
          <p style={{ fontSize: '13px', color: '#64748b', margin: '4px 0 0 0' }}>
            Hỗ trợ định dạng <strong>.PDF, .DOCX, .PPTX</strong>. Nếu không có tài liệu bổ sung, hệ thống sẽ tự động sử dụng nội dung <strong>Đề cương chi tiết</strong> để sinh câu hỏi theo chuẩn quy định.
          </p>
        </div>
        {onProceedToAuthoring && (
          <button
            onClick={onProceedToAuthoring}
            style={{
              padding: '8px 16px',
              backgroundColor: '#2563eb',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: 500,
              cursor: 'pointer',
            }}
          >
            Tiếp tục sang Sinh câu hỏi →
          </button>
        )}
      </div>

      {/* Thông báo Thành công / Thất bại */}
      {errorMessage && (
        <div style={{ backgroundColor: '#fef2f2', border: '1px solid #fecaca', color: '#b91c1c', padding: '12px 16px', borderRadius: '6px', fontSize: '14px' }}>
          {errorMessage}
        </div>
      )}
      {successMessage && (
        <div style={{ backgroundColor: '#f0fdf4', border: '1px solid #bbf7d0', color: '#15803d', padding: '12px 16px', borderRadius: '6px', fontSize: '14px' }}>
          {successMessage}
        </div>
      )}

      {/* Khu vực Upload */}
      <div style={{
        backgroundColor: '#ffffff',
        border: '2px dashed #cbd5e1',
        borderRadius: '8px',
        padding: '32px',
        textAlign: 'center',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: '12px',
      }}>
        <div style={{ fontSize: '36px' }}>📚</div>
        <div style={{ fontSize: '15px', fontWeight: 600, color: '#1e293b' }}>
          Tải lên Giáo trình / Slide bài giảng tham khảo
        </div>
        <p style={{ fontSize: '13px', color: '#64748b', maxWidth: '500px', margin: 0 }}>
          Hệ thống sẽ tự động tách Slide, chia mục, trích xuất văn bản và liên kết với các Module tương ứng trong đề cương.
        </p>
        <label style={{
          marginTop: '8px',
          padding: '10px 20px',
          backgroundColor: uploading ? '#94a3b8' : '#0284c7',
          color: '#ffffff',
          borderRadius: '6px',
          cursor: uploading ? 'not-allowed' : 'pointer',
          fontWeight: 500,
          fontSize: '14px',
        }}>
          {uploading ? 'Đang trích xuất & phân tích...' : '+ Chọn tệp (.pdf, .docx, .pptx)'}
          <input
            type="file"
            accept=".pdf,.docx,.pptx"
            style={{ display: 'none' }}
            disabled={uploading}
            onChange={handleFileUpload}
          />
        </label>
      </div>

      {/* Danh sách tài liệu và Xem trước đoạn trích */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 2fr', gap: '20px' }}>
        {/* Cột trái: Danh sách file */}
        <div style={{
          backgroundColor: '#ffffff',
          borderRadius: '8px',
          border: '1px solid #e2e8f0',
          padding: '16px',
          display: 'flex',
          flexDirection: 'column',
          gap: '12px',
        }}>
          <h3 style={{ fontSize: '15px', fontWeight: 600, margin: 0, color: '#0f172a' }}>
            Tài liệu đã nạp ({materials.length})
          </h3>
          {loading ? (
            <div style={{ color: '#64748b', fontSize: '13px', padding: '12px 0' }}>Đang nạp danh sách...</div>
          ) : materials.length === 0 ? (
            <div style={{ color: '#94a3b8', fontSize: '13px', fontStyle: 'italic', padding: '16px 0', textAlign: 'center' }}>
              Chưa có tài liệu nào. (Hệ thống sẽ dùng Đề cương chi tiết).
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {materials.map((m) => {
                const isSelected = selectedMaterialId === m.id;
                return (
                  <div
                    key={m.id}
                    onClick={() => setSelectedMaterialId(m.id)}
                    style={{
                      padding: '12px',
                      borderRadius: '6px',
                      border: isSelected ? '2px solid #2563eb' : '1px solid #e2e8f0',
                      backgroundColor: isSelected ? '#eff6ff' : '#ffffff',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '4px',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontWeight: 600, fontSize: '13px', color: '#1e293b', wordBreak: 'break-all' }}>
                        {m.file_name}
                      </span>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDelete(m.id, m.file_name);
                        }}
                        style={{
                          backgroundColor: 'transparent',
                          border: 'none',
                          color: '#ef4444',
                          cursor: 'pointer',
                          fontSize: '14px',
                          padding: '2px 6px',
                        }}
                        title="Xóa tài liệu"
                      >
                        ✕
                      </button>
                    </div>
                    <div style={{ display: 'flex', gap: '8px', fontSize: '11px', color: '#64748b' }}>
                      <span style={{
                        padding: '1px 6px',
                        borderRadius: '4px',
                        backgroundColor: m.file_type === 'pptx' ? '#ea580c' : m.file_type === 'docx' ? '#2563eb' : '#dc2626',
                        color: '#ffffff',
                        fontWeight: 600,
                        textTransform: 'uppercase',
                      }}>
                        {m.file_type}
                      </span>
                      <span>{formatFileSize(m.file_size_bytes)}</span>
                      <span>• {m.total_chunks} đoạn</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Cột phải: Chi tiết các đoạn (Chunks) */}
        <div style={{
          backgroundColor: '#ffffff',
          borderRadius: '8px',
          border: '1px solid #e2e8f0',
          padding: '16px',
          display: 'flex',
          flexDirection: 'column',
          gap: '12px',
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 style={{ fontSize: '15px', fontWeight: 600, margin: 0, color: '#0f172a' }}>
              Danh sách các đoạn trích xuất (Chunks)
            </h3>
            <span style={{ fontSize: '12px', color: '#64748b' }}>
              {chunks.length} đoạn nội dung
            </span>
          </div>

          {loadingChunks ? (
            <div style={{ color: '#64748b', fontSize: '13px', padding: '20px 0', textAlign: 'center' }}>
              Đang tải danh sách đoạn...
            </div>
          ) : chunks.length === 0 ? (
            <div style={{ color: '#94a3b8', fontSize: '13px', fontStyle: 'italic', padding: '32px 0', textAlign: 'center' }}>
              Chọn một tài liệu bên trái để xem các đoạn trích xuất và module liên kết.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', maxHeight: '420px', overflowY: 'auto', paddingRight: '4px' }}>
              {chunks.map((c) => (
                <div
                  key={c.id}
                  style={{
                    padding: '12px',
                    borderRadius: '6px',
                    border: '1px solid #e2e8f0',
                    backgroundColor: '#f8fafc',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '6px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ fontWeight: 600, fontSize: '12px', color: '#2563eb' }}>
                      📍 {c.page_or_slide} ({c.chunk_id})
                    </span>
                    <div style={{ display: 'flex', gap: '6px' }}>
                      {c.module_id ? (
                        <span style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '12px', backgroundColor: '#dbeafe', color: '#1e40af', fontWeight: 500 }}>
                          Module: {c.module_id}
                        </span>
                      ) : (
                        <span style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '12px', backgroundColor: '#fef3c7', color: '#92400e', fontWeight: 500 }}>
                          Chưa gán module
                        </span>
                      )}
                      {c.needs_review && (
                        <span style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '12px', backgroundColor: '#fee2e2', color: '#991b1b', fontWeight: 500 }}>
                          Cần rà soát
                        </span>
                      )}
                    </div>
                  </div>
                  <p style={{ fontSize: '13px', color: '#334155', margin: 0, whiteSpace: 'pre-wrap', lineHeight: '1.5' }}>
                    {c.text.length > 250 ? `${c.text.slice(0, 250)}...` : c.text}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Khu vực Thử nghiệm Tra cứu (RAG Test Sandbox) */}
      <div style={{
        backgroundColor: '#ffffff',
        borderRadius: '8px',
        border: '1px solid #e2e8f0',
        padding: '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
      }}>
        <h3 style={{ fontSize: '15px', fontWeight: 600, margin: 0, color: '#0f172a' }}>
          🔍 Thử nghiệm tra cứu ngữ liệu (BM25 Hybrid RAG)
        </h3>
        <p style={{ fontSize: '13px', color: '#64748b', margin: 0 }}>
          Nhập từ khóa hoặc nội dung câu hỏi muốn sinh để kiểm tra trích xuất context và nguồn tham chiếu (`source_refs`).
        </p>

        <div style={{ display: 'flex', gap: '8px' }}>
          <input
            type="text"
            placeholder="Ví dụ: Định lý giới hạn kẹp, đạo hàm hàm hợp, QuickSort..."
            value={testQuery}
            onChange={(e) => setTestQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleTestRetrieve()}
            style={{
              flex: 1,
              padding: '8px 12px',
              borderRadius: '6px',
              border: '1px solid #cbd5e1',
              fontSize: '14px',
            }}
          />
          <button
            onClick={handleTestRetrieve}
            disabled={retrieving || !testQuery.trim()}
            style={{
              padding: '8px 20px',
              backgroundColor: retrieving ? '#94a3b8' : '#2563eb',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              cursor: retrieving ? 'not-allowed' : 'pointer',
              fontWeight: 500,
            }}
          >
            {retrieving ? 'Đang tìm...' : 'Tra cứu'}
          </button>
        </div>

        {retrievalResult && (
          <div style={{
            marginTop: '12px',
            backgroundColor: '#f8fafc',
            border: '1px solid #e2e8f0',
            borderRadius: '6px',
            padding: '16px',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '13px', fontWeight: 600, color: retrievalResult.has_material ? '#059669' : '#d97706' }}>
                {retrievalResult.has_material ? '✅ Tìm thấy trong Tài liệu tham khảo' : 'ℹ️ Fallback về Đề cương chi tiết (Không có tài liệu)'}
              </span>
              <div style={{ fontSize: '12px', color: '#64748b' }}>
                Nguồn: {retrievalResult.source_refs.join(', ')}
              </div>
            </div>
            <div style={{
              backgroundColor: '#ffffff',
              padding: '12px',
              borderRadius: '4px',
              border: '1px solid #e2e8f0',
              fontSize: '13px',
              color: '#1e293b',
              whiteSpace: 'pre-wrap',
              maxHeight: '200px',
              overflowY: 'auto',
              fontFamily: 'monospace',
            }}>
              {retrievalResult.context}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

