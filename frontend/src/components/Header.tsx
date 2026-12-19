import React from 'react';

interface HeaderProps {
  currentTab: string;
  onTabChange: (tab: string) => void;
  systemStatus: string;
  onToggleChat?: () => void;
  isChatOpen?: boolean;
}

export const Header: React.FC<HeaderProps> = ({ currentTab, onTabChange, systemStatus, onToggleChat, isChatOpen }) => {
  const tabs = [
    { id: 'syllabus', label: '1. Đề cương & Trích xuất' },
    { id: 'policy', label: '2. Chính sách & Module' },
    { id: 'matrix', label: '3. Ma trận đề & Ngân hàng' },
    { id: 'materials', label: '3b. Tài liệu tham khảo' },
    { id: 'questions', label: '4. Sinh câu hỏi' },
    { id: 'critic', label: '5. Thẩm định & Tự sửa' },
    { id: 'bank', label: '6. Quản trị ngân hàng' },
    { id: 'export', label: '7. Xuất biểu mẫu BM-01' },
  ];

  return (
    <header style={{
      backgroundColor: '#ffffff',
      borderBottom: '1px solid #e2e8f0',
      padding: '0 24px',
      display: 'flex',
      flexDirection: 'column',
      gap: '12px',
      boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
    }}>
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        paddingTop: '16px'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{
            backgroundColor: '#2563eb',
            color: '#ffffff',
            fontWeight: 'bold',
            padding: '6px 12px',
            borderRadius: '6px',
            fontSize: '18px'
          }}>
            AQBB
          </div>
          <div>
            <h1 style={{ fontSize: '18px', fontWeight: 600, color: '#0f172a' }}>
              Assessment Question Bank Builder
            </h1>
            <p style={{ fontSize: '12px', color: '#64748b' }}>
              Xây dựng ngân hàng câu hỏi chuẩn QĐ-1059 & Biểu mẫu BM-NHCHT-01
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{
              display: 'inline-block',
              width: '8px',
              height: '8px',
              borderRadius: '50%',
              backgroundColor: systemStatus === 'healthy' ? '#22c55e' : '#eab308'
            }} />
            <span style={{ fontSize: '12px', color: '#64748b', fontWeight: 500 }}>
              {systemStatus === 'healthy' ? 'Sẵn sàng' : 'Đang kiểm tra...'}
            </span>
          </div>

          {onToggleChat && (
            <button
              onClick={onToggleChat}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                padding: '6px 14px',
                backgroundColor: isChatOpen ? '#1e293b' : '#2563eb',
                color: '#ffffff',
                border: 'none',
                borderRadius: '6px',
                fontSize: '13px',
                fontWeight: 600,
                cursor: 'pointer',
                boxShadow: '0 1px 3px rgba(0,0,0,0.1)',
                transition: 'background-color 0.2s',
              }}
            >
              <span>🤖</span>
              <span>{isChatOpen ? 'Đóng Trợ lý AI' : 'Trợ lý AI'}</span>
            </button>
          )}
        </div>
      </div>

      <nav style={{ display: 'flex', gap: '4px' }}>
        {tabs.map((tab) => {
          const isActive = currentTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => onTabChange(tab.id)}
              style={{
                padding: '10px 16px',
                border: 'none',
                background: 'none',
                fontSize: '14px',
                fontWeight: isActive ? 600 : 500,
                color: isActive ? '#2563eb' : '#64748b',
                borderBottom: isActive ? '2px solid #2563eb' : '2px solid transparent',
                cursor: 'pointer',
                transition: 'all 0.2s'
              }}
            >
              {tab.label}
            </button>
          );
        })}
      </nav>
    </header>
  );
};

