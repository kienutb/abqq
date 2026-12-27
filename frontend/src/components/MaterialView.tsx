import { FileText, UploadCloud } from "lucide-react";
import { useState } from "react";
import { Editor, Info, Load, useApp, useRead, type Row } from "../ui";
import { Upload } from "./MatrixView";
export default function Materials() {
  const { base, write, state } = useApp(),
    path = base + "/materials",
    q = useRead(path),
    [id, set] = useState(""),
    [upload, toggle] = useState(false),
    [result, show] = useState(),
    chunks = useRead(id ? path + "/" + id + "/chunks" : ""),
    options = {
      module_id: state.syllabus?.modules?.map((x: Row) => x.id),
      clo_ids: state.syllabus?.clos?.map((x: Row) => x.id),
    };
  return (
    <>
      <section>
        <div className="heading">
          <h2>Thư viện học phần</h2>
          {write && (
            <button className="primary" onClick={() => toggle(true)}>
              <UploadCloud />
              Thêm tài liệu · tối đa 30 MB/tệp
            </button>
          )}
        </div>
        {upload && (
          <Upload
            multiple
            path={path + "/upload"}
            close={() => toggle(false)}
          />
        )}
        <Load q={q}>
          {(list) =>
            list.length ? (
              list.map((x: Row) => (
                <button
                  className="fileRow"
                  aria-pressed={x.id === id}
                  key={x.id}
                  onClick={() => set(x.id)}
                >
                  <FileText />
                  <span>{x.file_name}</span>
                  <span className="chip">{x.embedding_status}</span>
                  {x.total_chunks} đoạn
                </button>
              ))
            ) : (
              <p className="muted">Chưa có tài liệu để tra cứu.</p>
            )
          }
        </Load>
      </section>
      {id && (
        <Load q={chunks}>
          {(rows) =>
            rows.length
              ? rows.map((x: Row) => (
                  <section key={x.id}>
                    <small>
                      {x.file_name} · {x.page_or_slide}
                    </small>
                    <p>{x.text}</p>
                    {x.needs_review && write ? (
                      <Editor
                        type="UpdateChunkMappingRequest"
                        initial={x}
                        options={options}
                        path={path + "/" + id + "/chunks/" + x.id}
                        submit="Cập nhật liên kết"
                      />
                    ) : (
                      <span className="chip">
                        {x.module_id} · {x.clo_ids?.join(", ")}
                      </span>
                    )}
                  </section>
                ))
              : "Chưa có đoạn trích"
          }
        </Load>
      )}
      <h2>Thử truy xuất tài liệu</h2>
      <Editor
        type="RetrievalQuery"
        options={options}
        path={path + "/retrieve"}
        method="POST"
        done={show}
        submit="Truy xuất"
      />
      {result && (
        <section>
          <Info value={result} />
        </section>
      )}
    </>
  );
}
