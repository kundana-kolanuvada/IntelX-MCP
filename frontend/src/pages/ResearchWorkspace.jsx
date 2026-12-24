import { useEffect, useMemo, useRef, useState } from "react";
import {
  ChartNoAxesCombined,
  Download,
  FileText,
  GitCompare,
  LayoutGrid,
  SlidersHorizontal,
  Upload,
  X,
} from "lucide-react";
import { API_BASE_URL } from "../api.js";

const MAX_PAPERS = 5;
const COMPARISON_CRITERIA = [
  "Methodology",
  "Results and Findings",
  "Datasets",
  "Advantages and Limitations",
  "Research Gaps",
  "Future Scope",
];

function formatFileSize(bytes) {
  if (!Number.isFinite(bytes)) return "PDF paper";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function ResearchWorkspace({ initialDocument, initialMode = "compare" }) {
  const [mode, setMode] = useState(initialMode);
  const [documents, setDocuments] = useState([]);
  const [selectedCriteria, setSelectedCriteria] = useState([]);
  const [question, setQuestion] = useState("");
  const [topic, setTopic] = useState("");
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const [isWorking, setIsWorking] = useState(false);
  const [uploadingCount, setUploadingCount] = useState(0);
  const [isDraggingFiles, setIsDraggingFiles] = useState(false);
  const fileInputRef = useRef(null);
  const currentDocuments = useRef(documents);
  currentDocuments.current = documents;

  useEffect(() => setMode(initialMode), [initialMode]);

  useEffect(() => {
    if (!initialDocument?.id) return;
    setDocuments((current) => {
      if (current.some((item) => item.id === initialDocument.id)) {
        return current.map((item) => item.id === initialDocument.id
          ? { ...item, name: initialDocument.name || item.name, status: initialDocument.status || item.status }
          : item);
      }
      return [...current, {
        id: initialDocument.id,
        name: initialDocument.name,
        status: initialDocument.status,
        size: initialDocument.size,
      }];
    });
  }, [initialDocument?.id, initialDocument?.name, initialDocument?.size, initialDocument?.status]);

  const readyDocuments = useMemo(() => documents.filter((document) => document.status === "ready"), [documents]);

  async function waitUntilReady(documentId) {
    for (let attempt = 0; attempt < 300; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 1000));
      const response = await fetch(`${API_BASE_URL}/api/documents/${encodeURIComponent(documentId)}/status`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not check PDF processing status.");
      if (data.status === "ready") return data;
      if (data.status === "failed") throw new Error(data.detail || "The PDF could not be processed.");
    }
    throw new Error("PDF processing is taking longer than expected.");
  }

  async function uploadFiles(files) {
    const fileList = Array.from(files);
    const pdfs = fileList.filter((file) => file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf"));
    if (pdfs.length !== fileList.length) {
      setError("Only PDF files can be added.");
      if (fileInputRef.current) fileInputRef.current.value = "";
      return;
    }
    if (!pdfs.length) return;
    const availableSlots = MAX_PAPERS - currentDocuments.current.length;
    if (pdfs.length > availableSlots) {
      setError(`You can upload up to ${MAX_PAPERS} PDFs. ${availableSlots} slot${availableSlots === 1 ? " is" : "s are"} left.`);
      if (fileInputRef.current) fileInputRef.current.value = "";
      return;
    }

    setError("");
    setResult("");
    setUploadingCount(pdfs.length);
    try {
      await Promise.all(pdfs.map(async (file) => {
        const formData = new FormData();
        formData.append("file", file);
        const response = await fetch(`${API_BASE_URL}/api/upload`, { method: "POST", body: formData });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || `Could not upload ${file.name}.`);
        if (!data.document_id) throw new Error(`The upload API did not return an ID for ${file.name}.`);

        const record = {
          id: data.document_id,
          name: data.filename || file.name,
          size: file.size,
          status: "processing",
        };
        setDocuments((current) => [...current, record]);
        const ready = await waitUntilReady(record.id);
        setDocuments((current) => current.map((item) => item.id === record.id
          ? { ...item, name: ready.filename || record.name, status: "ready" }
          : item));
      }));
    } catch (uploadError) {
      setError(uploadError instanceof TypeError
        ? "Could not reach the backend. Make sure it is running and try again."
        : uploadError.message);
    } finally {
      setUploadingCount(0);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  function toggleCriterion(criterion) {
    setSelectedCriteria((current) => current.includes(criterion)
      ? current.filter((item) => item !== criterion)
      : [...current, criterion]);
    setResult("");
  }

  async function handleGenerate(event) {
    event.preventDefault();
    const cleanPrompt = mode === "compare"
      ? [
        selectedCriteria.length ? `Compare these papers by ${selectedCriteria.join(", ")}.` : "",
        question.trim(),
      ].filter(Boolean).join(" ")
      : topic.trim();
    const minimum = mode === "compare" ? 2 : 1;
    if (readyDocuments.length < minimum || readyDocuments.length !== documents.length || !cleanPrompt || isWorking) return;

    setError("");
    setResult("");
    setIsWorking(true);
    try {
      const response = mode === "compare"
        ? await fetch(`${API_BASE_URL}/api/compare`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ document_ids: readyDocuments.map((item) => item.id), question: cleanPrompt }),
        })
        : await fetch(`${API_BASE_URL}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            document_ids: readyDocuments.map((item) => item.id),
            question: `Create a grounded literature review draft about "${cleanPrompt}" using the selected papers. Synthesize common themes, agreements, differences, and research gaps. Use only the selected papers and do not invent citation details.`,
            task: "notes",
          }),
        });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "The request could not be completed.");
      const output = mode === "compare" ? data.comparison : data.answer;
      if (typeof output !== "string" || !output.trim()) throw new Error("The backend returned an empty result.");
      setResult(output);
    } catch (requestError) {
      setError(requestError instanceof TypeError
        ? "Could not reach the backend. Make sure it is running and try again."
        : requestError.message);
    } finally {
      setIsWorking(false);
    }
  }

  function removeDocument(id) {
    setDocuments((current) => current.filter((item) => item.id !== id));
    setResult("");
  }

  function exportResult() {
    const blob = new Blob([result], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = window.document.createElement("a");
    link.href = url;
    link.download = mode === "compare" ? "paper-comparison.txt" : "literature-review-draft.txt";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="research-workspace" aria-labelledby="workspace-title">
      <header className="workspace-page-header">
        <p className="workspace-eyebrow">RESEARCH TOOLS</p>
        <h1 id="workspace-title">{mode === "compare" ? "Compare Papers" : "Literature Review"}</h1>
        <p>{mode === "compare"
          ? "Analyze multiple research papers and discover similarities, differences, and research gaps."
          : "Create a topic-focused synthesis grounded in your selected papers."}</p>
      </header>

      <form onSubmit={handleGenerate}>
        <div className="workspace-layout">
          <section className="workspace-panel paper-picker" aria-labelledby="selected-papers-title">
            <div className="workspace-panel-heading">
              <h2 id="selected-papers-title">Upload Papers</h2>
              <span className="workspace-upload-count">{documents.length} / {MAX_PAPERS} uploaded</span>
            </div>
            <input ref={fileInputRef} type="file" accept="application/pdf,.pdf" multiple className="workspace-file-input" onChange={(event) => uploadFiles(event.target.files || [])} aria-label="Upload research papers" />
            <button
              type="button"
              className={`workspace-dropzone ${isDraggingFiles ? "is-dragging" : ""}`}
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(event) => { event.preventDefault(); setIsDraggingFiles(true); }}
              onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setIsDraggingFiles(false); }}
              onDrop={(event) => { event.preventDefault(); setIsDraggingFiles(false); uploadFiles(event.dataTransfer.files); }}
              disabled={uploadingCount > 0 || documents.length >= MAX_PAPERS}
            >
              <Upload size={31} aria-hidden="true" />
              <strong>Drag and drop your research papers</strong>
              <span>PDF files only · Maximum {MAX_PAPERS} papers</span>
              <span className="workspace-browse-label">Browse files</span>
            </button>
            {uploadingCount > 0 && <p className="workspace-upload-status" role="status"><span className="loading-spinner" /> Uploading and preparing papers…</p>}
            {documents.length > 0 && (
              <>
                <p className="workspace-files-caption">After uploading, each paper appears as a separate file card.</p>
                <div className="workspace-paper-list">
                  {documents.map((document) => (
                    <article className="workspace-paper-row" key={document.id}>
                      <span className="workspace-pdf-icon" aria-hidden="true">PDF</span>
                      <span className="workspace-paper-details">
                        <strong className="workspace-paper-name" title={document.name}>{document.name}</strong>
                        <small>{formatFileSize(document.size)} · {document.status === "ready" ? "Ready for comparison" : "Preparing paper…"}</small>
                      </span>
                      <small className={`workspace-paper-status ${document.status}`}>{document.status === "ready" ? "Ready" : "Processing"}</small>
                      <button type="button" className="workspace-remove-button" onClick={() => removeDocument(document.id)} aria-label={`Remove ${document.name}`} disabled={isWorking}><X size={17} /></button>
                    </article>
                  ))}
                </div>
              </>
            )}
          </section>

          <section className="workspace-panel workspace-request-panel" aria-labelledby="criteria-title">
            {mode === "compare" ? (
              <>
                <h2 id="criteria-title"><SlidersHorizontal size={20} /> Comparison Criteria</h2>
                <label className="workspace-field-label">What should the comparison focus on?</label>
                <p className="workspace-criteria-hint">Choose comparison criteria or enter your own instructions.</p>
                <div className="workspace-criteria-list" aria-label="Comparison criteria">
                  {COMPARISON_CRITERIA.map((criterion) => {
                    const isSelected = selectedCriteria.includes(criterion);
                    return (
                      <button
                        type="button"
                        key={criterion}
                        className={`workspace-criterion ${isSelected ? "selected" : ""}`}
                        aria-pressed={isSelected}
                        onClick={() => toggleCriterion(criterion)}
                      >
                        {isSelected && <span aria-hidden="true">✓</span>}{criterion}
                      </button>
                    );
                  })}
                </div>
                <div className="workspace-additional-instructions">
                  <label htmlFor="compare-question">Additional instructions</label>
                  <textarea id="compare-question" value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={2000} placeholder="Compare methods, findings, limitations..." />
                </div>
              </>
            ) : (
              <>
                <h2 id="criteria-title">2. Literature Review Topic</h2>
                <label className="workspace-field-label" htmlFor="literature-topic">What topic should the review cover?</label>
                <input id="literature-topic" type="text" value={topic} onChange={(event) => setTopic(event.target.value)} maxLength={2000} placeholder="For example: retrieval-augmented generation for research assistants" />
                <p className="workspace-note">The draft is grounded in the uploaded papers. Formatted citations are not available from the current backend yet.</p>
              </>
            )}
          </section>
        </div>

        {error && <p className="workspace-error" role="alert">{error}</p>}
        <button className="workspace-submit" type="submit" disabled={isWorking || uploadingCount > 0 || readyDocuments.length < (mode === "compare" ? 2 : 1) || readyDocuments.length !== documents.length || (mode === "compare" ? (!selectedCriteria.length && !question.trim()) : !topic.trim())}>
          <GitCompare size={18} />
          {isWorking ? "Comparing papers…" : mode === "compare" ? "Compare Selected Papers" : "Generate Review Draft"}
        </button>
      </form>

      <section className="workspace-result" aria-live="polite" aria-busy={isWorking}>
        <div className="workspace-result-heading">
          <h2>{mode === "compare" ? "Comparison Results" : "Literature Review Draft"}</h2>
          {result && <button className="workspace-export-button" type="button" onClick={exportResult}><Download size={15} /> Export report</button>}
        </div>
        {isWorking ? (
          <div className="workspace-result-empty"><span className="loading-spinner" /><p>{mode === "compare" ? "Comparing the selected papers…" : "Drafting a review from the selected papers…"}</p></div>
        ) : result ? (
          <article className="workspace-result-content"><h3><ChartNoAxesCombined size={19} /> {mode === "compare" ? "Comparison Summary" : "Review Summary"}</h3><div>{result.split(/\n{2,}/).map((paragraph, index) => <p key={index}>{paragraph.replace(/\*\*(.*?)\*\*/g, "$1").replace(/__(.*?)__/g, "$1").replace(/^#{1,3}\s+/gm, "")}</p>)}</div></article>
        ) : (
          <div className="workspace-result-empty">
            {mode === "compare" ? <GitCompare size={25} aria-hidden="true" /> : <LayoutGrid size={25} aria-hidden="true" />}
            <h3>{mode === "compare" ? "Your comparison will appear here" : "Your review draft will appear here"}</h3>
            <p>{mode === "compare"
              ? "Upload at least two research papers and select your comparison criteria to generate an AI-powered comparison."
              : "Upload a research paper and enter a topic to create a grounded review draft."}</p>
          </div>
        )}
      </section>
    </section>
  );
}

export default ResearchWorkspace;
