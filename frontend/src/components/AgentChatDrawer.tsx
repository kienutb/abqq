import React, { useState, useEffect, useRef } from 'react';
import { ChatHistoryItem, ChatMessageResponse, EditProposal } from '../types';

interface AgentChatDrawerProps {
  courseId: number;
  isOpen: boolean;
  onClose: () => void;
  selectedQuestionMas?: string[];
  onClearSelected?: () => void;
  onDataChanged?: () => void;
}

export const AgentChatDrawer: React.FC<AgentChatDrawerProps> = ({
  courseId,
  isOpen,
  onClose,
  selectedQuestionMas = [],
  onClearSelected,
  onDataChanged,
}) => {
  const [messages, setMessages] = useState<ChatHistoryItem[]>([]);
  const [inputText, setInputText] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [conversationId, setConversationId] = useState<string>('');
  const [actionLoadingId, setActionLoadingId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (courseId && !conversationId) {
      const newConvId = `conv_${Date.now()}`;
      setConversationId(newConvId);
      // Tin nhắn chào mừng ban đầu
      setMessages([
        {
          id: 'welcome',
          sender: 'assistant',
          text: 'Xin chào Thầy/Cô! Tôi là Trợ lý AI chỉnh sửa của AQBB. Tôi có thể hỗ trợ Thầy/Cô tra cứu thông tin, điều chỉnh ma trận đề thi hoặc chỉnh sửa ngân hàng câu hỏi. Mọi thay đổi dữ liệu sẽ được tạo đề xuất (EditProposal) và chỉ áp dụng khi Thầy/Cô xác nhận.',
          type: 'answer',
          timestamp: new Date().toISOString(),
        },
      ]);
    }
  }, [courseId, conversationId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  const handleSendMessage = async (textToSend?: string) => {
    const text = textToSend || inputText;
    if (!text.trim() || loading) return;

    const userMsg: ChatHistoryItem = {
      id: `user_${Date.now()}`,
      sender: 'user',
      text: text,
      type: 'user',
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg]);
    if (!textToSend) setInputText('');
    setLoading(true);

    try {
      const res = await fetch(`/api/v1/courses/${courseId}/agent/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: text,
          selected_question_mas: selectedQuestionMas,
          conversation_id: conversationId,
        }),
      });

      if (!res.ok) {
        throw new Error(`Lỗi kết nối API (${res.status})`);
      }

      const data: ChatMessageResponse = await res.json();
      if (data.conversation_id) {
        setConversationId(data.conversation_id);
      }

      const botMsg: ChatHistoryItem = {
        id: `assistant_${Date.now()}`,
        sender: 'assistant',
        text: data.reply,
        type: data.type,
        proposal: data.proposal,
        timestamp: new Date().toISOString(),
      };

      setMessages((prev) => [...prev, botMsg]);

      // Nếu là lệnh hoàn tác thành công, refresh dữ liệu giao diện
      if (data.type === 'undo' && onDataChanged) {
        onDataChanged();
      }
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err_${Date.now()}`,
          sender: 'assistant',
          text: `Đã xảy ra lỗi: ${err.message || 'Không thể phản hồi'}. Vui lòng thử lại.`,
          type: 'rejected',
          timestamp: new Date().toISOString(),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleApplyProposal = async (proposalId: string) => {
    setActionLoadingId(proposalId);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/proposals/${proposalId}/apply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail?.message || 'Không thể áp dụng đề xuất');
      }
      // Cập nhật trạng thái tin nhắn cục bộ
      setMessages((prev) =>
        prev.map((m) => {
          if (m.proposal && m.proposal.id === proposalId) {
            return {
              ...m,
              proposal: { ...m.proposal, trang_thai: 'applied' },
            };
          }
          return m;
        })
      );
      // Báo dữ liệu đã thay đổi để UI reload ma trận / ngân hàng
      if (onDataChanged) {
        onDataChanged();
      }
      alert('Đã áp dụng thành công đề xuất chỉnh sửa!');
    } catch (err: any) {
      alert(`Lỗi khi áp dụng: ${err.message}`);
    } finally {
      setActionLoadingId(null);
    }
  };

  const handleRejectProposal = async (proposalId: string) => {
    setActionLoadingId(proposalId);
    try {
      const res = await fetch(`/api/v1/courses/${courseId}/proposals/${proposalId}/reject`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail?.message || 'Không thể hủy đề xuất');
      }
      setMessages((prev) =>
        prev.map((m) => {
          if (m.proposal && m.proposal.id === proposalId) {
            return {
              ...m,
              proposal: { ...m.proposal, trang_thai: 'rejected' },
            };
          }
          return m;
        })
      );
    } catch (err: any) {
      alert(`Lỗi khi hủy: ${err.message}`);
    } finally {
      setActionLoadingId(null);
    }
  };

  const handleUndo = async () => {
    handleSendMessage('Hoàn tác thao tác vừa rồi');
  };

  if (!isOpen) return null;

  return (
    <div
      style={{
        position: 'fixed',
        top: 0,
        right: 0,
        bottom: 0,
        width: '450px',
        backgroundColor: '#ffffff',
        boxShadow: '-4px 0 16px rgba(0, 0, 0, 0.15)',
        zIndex: 1000,
        display: 'flex',
        flexDirection: 'column',
        borderLeft: '1px solid #e2e8f0',
      }}
    >
      {/* Header */}
      <div
        style={{
          padding: '16px 20px',
          borderBottom: '1px solid #e2e8f0',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          backgroundColor: '#0f172a',
          color: '#ffffff',
        }}
      >
        <div>
          <div style={{ fontWeight: 600, fontSize: '16px', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span>🤖 Trợ lý AI Chỉnh sửa AQBB</span>
          </div>
          <div style={{ fontSize: '12px', color: '#94a3b8' }}>
            Tuân thủ SPEC N18-N25 (Human-in-the-loop)
          </div>
        </div>
        <button
          onClick={onClose}
          style={{
            background: 'none',
            border: 'none',
            color: '#94a3b8',
            fontSize: '20px',
            cursor: 'pointer',
            padding: '4px',
          }}
          title="Đóng khung chat"
        >
          ✕
        </button>
      </div>

      {/* Selected Items Context Banner */}
      {selectedQuestionMas.length > 0 && (
        <div
          style={{
            padding: '8px 16px',
            backgroundColor: '#eff6ff',
            borderBottom: '1px solid #bfdbfe',
            fontSize: '12px',
            color: '#1e40af',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
          }}
        >
          <span>
            Đang chọn <strong>{selectedQuestionMas.length}</strong> câu hỏi ({selectedQuestionMas.slice(0, 3).join(', ')}
            {selectedQuestionMas.length > 3 ? '...' : ''})
          </span>
          {onClearSelected && (
            <button
              onClick={onClearSelected}
              style={{
                background: 'none',
                border: 'none',
                color: '#ef4444',
                cursor: 'pointer',
                fontSize: '12px',
                textDecoration: 'underline',
              }}
            >
              Bỏ chọn
            </button>
          )}
        </div>
      )}

      {/* Quick Prompts */}
      <div
        style={{
          padding: '8px 12px',
          backgroundColor: '#f8fafc',
          borderBottom: '1px solid #e2e8f0',
          display: 'flex',
          gap: '6px',
          overflowX: 'auto',
          whiteSpace: 'nowrap',
        }}
      >
        <button
          onClick={() => handleSendMessage('Thống kê số lượng câu hỏi hiện tại')}
          style={{
            padding: '4px 8px',
            fontSize: '11px',
            borderRadius: '12px',
            border: '1px solid #cbd5e1',
            backgroundColor: '#ffffff',
            cursor: 'pointer',
          }}
        >
          📊 Thống kê
        </button>
        <button
          onClick={() => handleSendMessage('Kiểm tra các câu có vấn đề hoặc lỗi')}
          style={{
            padding: '4px 8px',
            fontSize: '11px',
            borderRadius: '12px',
            border: '1px solid #cbd5e1',
            backgroundColor: '#ffffff',
            cursor: 'pointer',
          }}
        >
          ⚠️ Câu hỏi lỗi
        </button>
        <button
          onClick={() => handleSendMessage('Kiểm tra xem có câu nào bị trùng lặp không')}
          style={{
            padding: '4px 8px',
            fontSize: '11px',
            borderRadius: '12px',
            border: '1px solid #cbd5e1',
            backgroundColor: '#ffffff',
            cursor: 'pointer',
          }}
        >
          🔍 Trùng lặp
        </button>
        <button
          onClick={() => handleSendMessage('Xem trước dữ liệu chuẩn bị xuất BM-01')}
          style={{
            padding: '4px 8px',
            fontSize: '11px',
            borderRadius: '12px',
            border: '1px solid #cbd5e1',
            backgroundColor: '#ffffff',
            cursor: 'pointer',
          }}
        >
          📄 Tiến độ BM-01
        </button>
        <button
          onClick={handleUndo}
          style={{
            padding: '4px 8px',
            fontSize: '11px',
            borderRadius: '12px',
            border: '1px solid #f97316',
            backgroundColor: '#fff7ed',
            color: '#c2410c',
            cursor: 'pointer',
          }}
        >
          ↩️ Hoàn tác
        </button>
      </div>

      {/* Messages List */}
      <div style={{ flex: 1, padding: '16px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '14px' }}>
        {messages.map((msg) => (
          <div
            key={msg.id}
            style={{
              alignSelf: msg.sender === 'user' ? 'flex-end' : 'flex-start',
              maxWidth: '90%',
            }}
          >
            <div
              style={{
                padding: '10px 14px',
                borderRadius: msg.sender === 'user' ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                backgroundColor: msg.sender === 'user' ? '#2563eb' : '#f1f5f9',
                color: msg.sender === 'user' ? '#ffffff' : '#1e293b',
                fontSize: '13px',
                lineHeight: '1.5',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}
            >
              {msg.text}
            </div>

            {/* Proposal Card if present */}
            {msg.proposal && (
              <div
                style={{
                  marginTop: '10px',
                  backgroundColor: '#ffffff',
                  border: '1px solid #cbd5e1',
                  borderRadius: '8px',
                  padding: '12px',
                  boxShadow: '0 2px 6px rgba(0,0,0,0.06)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                  <span style={{ fontWeight: 600, fontSize: '13px', color: '#0f172a' }}>
                    📋 Đề xuất #{msg.proposal.id.slice(-6)}
                  </span>
                  <span
                    style={{
                      fontSize: '11px',
                      padding: '2px 8px',
                      borderRadius: '10px',
                      backgroundColor:
                        msg.proposal.trang_thai === 'applied'
                          ? '#dcfce7'
                          : msg.proposal.trang_thai === 'rejected'
                          ? '#fee2e2'
                          : '#fef3c7',
                      color:
                        msg.proposal.trang_thai === 'applied'
                          ? '#15803d'
                          : msg.proposal.trang_thai === 'rejected'
                          ? '#b91c1c'
                          : '#b45309',
                      fontWeight: 600,
                    }}
                  >
                    {msg.proposal.trang_thai === 'applied'
                      ? 'ĐÃ ÁP DỤNG'
                      : msg.proposal.trang_thai === 'rejected'
                      ? 'ĐÃ HỦY'
                      : 'CHỜ DUYỆT'}
                  </span>
                </div>

                {/* Diff Ma trận */}
                {msg.proposal.diff.ma_tran && msg.proposal.diff.ma_tran.length > 0 && (
                  <div style={{ marginBottom: '8px', fontSize: '12px' }}>
                    <div style={{ fontWeight: 600, color: '#475569', marginBottom: '4px' }}>Thay đổi ma trận:</div>
                    <div style={{ backgroundColor: '#f8fafc', padding: '6px', borderRadius: '4px', border: '1px solid #e2e8f0' }}>
                      {msg.proposal.diff.ma_tran.map((dm, idx) => (
                        <div key={idx} style={{ display: 'flex', justifyContent: 'space-between', padding: '2px 0' }}>
                          <span>Ô ({dm.module_id}, {dm.bloom}):</span>
                          <span>
                            {dm.truoc} ➔ <strong>{dm.sau}</strong> ({dm.thay_doi})
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Diff Câu hỏi */}
                {msg.proposal.diff.cau_hoi && msg.proposal.diff.cau_hoi.length > 0 && (
                  <div style={{ marginBottom: '8px', fontSize: '12px' }}>
                    <div style={{ fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
                      Câu hỏi ảnh hưởng ({msg.proposal.diff.cau_hoi.length}):
                    </div>
                    {msg.proposal.diff.cau_hoi.map((dq, idx) => (
                      <div
                        key={idx}
                        style={{
                          backgroundColor: '#f8fafc',
                          padding: '6px',
                          borderRadius: '4px',
                          border: '1px solid #e2e8f0',
                          marginBottom: '4px',
                        }}
                      >
                        <div style={{ fontWeight: 600, color: '#2563eb' }}>{dq.ma}</div>
                        {dq.sau.noi_dung && (
                          <div style={{ color: '#334155', marginTop: '2px' }}>
                            Nội dung mới: <em>"{dq.sau.noi_dung.slice(0, 70)}..."</em>
                          </div>
                        )}
                        {dq.sau.dap_an_dung && (
                          <div style={{ color: '#16a34a' }}>
                            Đáp án: {dq.truoc.dap_an_dung || '?'} ➔ <strong>{dq.sau.dap_an_dung}</strong>
                          </div>
                        )}
                        {dq.sau.status && (
                          <div style={{ color: '#d97706' }}>
                            Trạng thái: {dq.truoc.status || '?'} ➔ <strong>{dq.sau.status}</strong>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {/* Cảnh báo nếu có */}
                {msg.proposal.canh_bao && msg.proposal.canh_bao.length > 0 && (
                  <div
                    style={{
                      backgroundColor: '#fffbeb',
                      border: '1px solid #fef3c7',
                      color: '#b45309',
                      padding: '6px 8px',
                      borderRadius: '4px',
                      fontSize: '11px',
                      marginBottom: '8px',
                    }}
                  >
                    {msg.proposal.canh_bao.map((w, idx) => (
                      <div key={idx}>⚠️ {w}</div>
                    ))}
                  </div>
                )}

                {/* Nút hành động */}
                {msg.proposal.trang_thai === 'pending' && (
                  <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                    <button
                      onClick={() => handleApplyProposal(msg.proposal!.id)}
                      disabled={actionLoadingId === msg.proposal.id}
                      style={{
                        flex: 1,
                        padding: '6px 12px',
                        backgroundColor: '#16a34a',
                        color: '#ffffff',
                        border: 'none',
                        borderRadius: '4px',
                        fontWeight: 600,
                        fontSize: '12px',
                        cursor: 'pointer',
                      }}
                    >
                      {actionLoadingId === msg.proposal.id ? 'Đang áp dụng...' : '✓ Áp dụng'}
                    </button>
                    <button
                      onClick={() => handleRejectProposal(msg.proposal!.id)}
                      disabled={actionLoadingId === msg.proposal.id}
                      style={{
                        padding: '6px 12px',
                        backgroundColor: '#ef4444',
                        color: '#ffffff',
                        border: 'none',
                        borderRadius: '4px',
                        fontWeight: 600,
                        fontSize: '12px',
                        cursor: 'pointer',
                      }}
                    >
                      ✕ Hủy
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div style={{ alignSelf: 'flex-start', padding: '8px 12px', backgroundColor: '#f1f5f9', borderRadius: '8px', fontSize: '12px', color: '#64748b' }}>
            🤖 Đang phân tích yêu cầu và tính toán...
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input Form */}
      <div style={{ padding: '12px 16px', borderTop: '1px solid #e2e8f0', backgroundColor: '#ffffff' }}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSendMessage();
          }}
          style={{ display: 'flex', gap: '8px' }}
        >
          <input
            type="text"
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            placeholder={
              selectedQuestionMas.length > 0
                ? `Nhập lệnh (VD: Khóa các câu đã chọn)...`
                : 'Nhập câu hỏi hoặc lệnh chỉnh sửa...'
            }
            disabled={loading}
            style={{
              flex: 1,
              padding: '10px 12px',
              border: '1px solid #cbd5e1',
              borderRadius: '6px',
              fontSize: '13px',
              outline: 'none',
            }}
          />
          <button
            type="submit"
            disabled={loading || !inputText.trim()}
            style={{
              padding: '10px 16px',
              backgroundColor: inputText.trim() && !loading ? '#2563eb' : '#94a3b8',
              color: '#ffffff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: 600,
              fontSize: '13px',
              cursor: inputText.trim() && !loading ? 'pointer' : 'not-allowed',
            }}
          >
            Gửi
          </button>
        </form>
      </div>
    </div>
  );
};

