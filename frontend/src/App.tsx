import React, { useState, useEffect } from 'react';
import { Header } from './components/Header';
import { SyllabusView } from './components/SyllabusView';
import { PolicyAndModuleView } from './components/PolicyAndModuleView';
import { MatrixView } from './components/MatrixView';
import { MaterialView } from './components/MaterialView';
import { QuestionAuthoringView } from './components/QuestionAuthoringView';
import { CriticView } from './components/CriticView';
import { BankManagementView } from './components/BankManagementView';
import { ExportView } from './components/ExportView';
import { AgentChatDrawer } from './components/AgentChatDrawer';
import { HealthCheckResponse, Syllabus } from './types';

export const App: React.FC = () => {
  const [currentTab, setCurrentTab] = useState<string>('syllabus');
  const [health, setHealth] = useState<HealthCheckResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [activeCourseId, setActiveCourseId] = useState<number | null>(null);
  const [isChatOpen, setIsChatOpen] = useState<boolean>(false);
  const [dataVersion, setDataVersion] = useState<number>(1);

  useEffect(() => {
    fetch('/api/v1/health')
      .then((res) => res.json())
      .then((data: HealthCheckResponse) => {
        setHealth(data);
        setLoading(false);
      })
      .catch((err) => {
        console.error('Lỗi kiểm tra sức khỏe hệ thống:', err);
        setLoading(false);
      });
  }, []);

  const handleSyllabusConfirmed = (courseId: number, _syllabus: Syllabus) => {
    setActiveCourseId(courseId);
    setCurrentTab('policy');
  };

  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <Header
        currentTab={currentTab}
        onTabChange={setCurrentTab}
        systemStatus={health?.status || 'loading'}
        onToggleChat={() => setIsChatOpen((prev) => !prev)}
        isChatOpen={isChatOpen}
      />

      <main style={{ flex: 1, padding: '32px 24px', maxWidth: '1200px', margin: '0 auto', width: '100%' }}>
        {currentTab === 'syllabus' && (
          <SyllabusView onSyllabusConfirmed={handleSyllabusConfirmed} />
        )}

        {currentTab === 'policy' && (
          activeCourseId ? (
            <PolicyAndModuleView
              courseId={activeCourseId}
              onPolicyConfirmed={() => setCurrentTab('matrix')}
            />
          ) : (
            <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '24px', textAlign: 'center', color: '#64748b' }}>
              Vui lòng tải lên và xác nhận đề cương ở Tab 1 trước khi thiết lập chính sách thi và module.
            </div>
          )
        )}

        {currentTab === 'matrix' && (
          activeCourseId ? (
            <MatrixView
              key={dataVersion}
              courseId={activeCourseId}
              onMatrixApproved={() => setCurrentTab('materials')}
            />
          ) : (
            <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '24px', textAlign: 'center', color: '#64748b' }}>
              Vui lòng tải lên đề cương và thiết lập chính sách thi trước khi xây dựng ma trận.
            </div>
          )
        )}

        {currentTab === 'materials' && (
          activeCourseId ? (
            <MaterialView
              courseId={activeCourseId}
              onProceedToAuthoring={() => setCurrentTab('questions')}
            />
          ) : (
            <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '24px', textAlign: 'center', color: '#64748b' }}>
              Vui lòng tải lên đề cương trước khi quản lý tài liệu tham khảo.
            </div>
          )
        )}

        {currentTab === 'questions' && (
          activeCourseId ? (
            <QuestionAuthoringView
              courseId={activeCourseId}
              onProceedToCritic={() => setCurrentTab('critic')}
            />
          ) : (
            <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '24px', textAlign: 'center', color: '#64748b' }}>
              Vui lòng phê duyệt ma trận trước khi sinh câu hỏi.
            </div>
          )
        )}

        {currentTab === 'critic' && (
          activeCourseId ? (
            <CriticView
              courseId={activeCourseId}
              onProceedToBank={() => setCurrentTab('bank')}
            />
          ) : (
            <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '24px', textAlign: 'center', color: '#64748b' }}>
              Vui lòng sinh câu hỏi trước khi chạy thẩm định chất lượng.
            </div>
          )
        )}

        {currentTab === 'bank' && (
          activeCourseId ? (
            <BankManagementView
              key={dataVersion}
              courseId={activeCourseId}
              onProceedToExport={() => setCurrentTab('export')}
            />
          ) : (
            <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '24px', textAlign: 'center', color: '#64748b' }}>
              Vui lòng sinh câu hỏi trước khi truy cập Ngân hàng câu hỏi.
            </div>
          )
        )}

        {currentTab === 'export' && (
          activeCourseId ? (
            <ExportView
              courseId={activeCourseId}
            />
          ) : (
            <div style={{ backgroundColor: '#ffffff', borderRadius: '8px', border: '1px solid #e2e8f0', padding: '24px', textAlign: 'center', color: '#64748b' }}>
              Vui lòng duyệt ngân hàng câu hỏi trước khi xuất biểu mẫu BM-01.
            </div>
          )
        )}

        {currentTab !== 'syllabus' && currentTab !== 'policy' && currentTab !== 'matrix' && currentTab !== 'materials' && currentTab !== 'questions' && currentTab !== 'critic' && currentTab !== 'bank' && currentTab !== 'export' && (
          <div style={{
            backgroundColor: '#ffffff',
            borderRadius: '8px',
            border: '1px solid #e2e8f0',
            padding: '24px',
            boxShadow: '0 1px 3px rgba(0,0,0,0.05)'
          }}>
            <h2 style={{ fontSize: '18px', fontWeight: 600, marginBottom: '12px' }}>
              Phân hệ đang xây dựng theo lộ trình
            </h2>
            <p style={{ color: '#475569', fontSize: '14px', lineHeight: '1.6' }}>
              Vui lòng hoàn thành các bước trước theo đúng thứ tự lộ trình.
            </p>
          </div>
        )}
        {/* Floating Chat Toggle Button */}
        {activeCourseId && !isChatOpen && (
          <button
            onClick={() => setIsChatOpen(true)}
            style={{
              position: 'fixed',
              bottom: '24px',
              right: '24px',
              backgroundColor: '#2563eb',
              color: '#ffffff',
              border: 'none',
              borderRadius: '28px',
              padding: '12px 20px',
              fontSize: '14px',
              fontWeight: 600,
              boxShadow: '0 4px 12px rgba(37, 99, 235, 0.35)',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              zIndex: 900,
            }}
          >
            <span>🤖</span>
            <span>Trợ lý AI</span>
          </button>
        )}

        {/* AI Edit Agent Drawer */}
        {activeCourseId && (
          <AgentChatDrawer
            courseId={activeCourseId}
            isOpen={isChatOpen}
            onClose={() => setIsChatOpen(false)}
            onDataChanged={() => setDataVersion((v) => v + 1)}
          />
        )}
      </main>
    </div>
  );
};

export default App;

