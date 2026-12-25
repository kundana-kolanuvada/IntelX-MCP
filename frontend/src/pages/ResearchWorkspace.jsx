import { useMemo, useRef, useState } from "react";
import {
  ChartNoAxesCombined,
  ChevronRight,
  Download,
  FileUp,
  GitCompare,
  LayoutGrid,
  Search,
  Sparkles,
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

function renderInlineMarkdown(text) {
  const normalized = text
    .replace(/\\([*_`#])/g, "$1")
    .replace(/&lt;br\s*\/?&gt;/gi, "\n")
    .replace(/<br\s*\/?\s*>/gi, "\n");
  return normalized.split(/(\n|\*\*[^*]+\*\*|__[^_]+__|`[^`]+`)/g).filter(Boolean).map((part, index) => {
    if (part === "\n") return <br key={index} />;
    if ((part.startsWith("**") && part.endsWith("**")) || (part.startsWith("__") && part.endsWith("__"))) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    return part;
  });
}

function renderReviewMarkdown(markdown) {
  const lines = markdown.replace(/\\\r?\n/g, "\n").split(/\r?\n/);
  const blocks = [];
  let paragraph = [];
  let listItems = [];
  let listType = "";

  function flushParagraph() {
    if (!paragraph.length) return;
    blocks.push(<p key={`p-${blocks.length}`}>{renderInlineMarkdown(paragraph.join(" "))}</p>);
    paragraph = [];
  }

  function flushList() {
    if (!listItems.length) return;
    const List = listType === "ordered" ? "ol" : "ul";
    blocks.push(<List key={`list-${blocks.length}`}>{listItems.map((item, index) => <li key={index}>{renderInlineMarkdown(item)}</li>)}</List>);
    listItems = [];
    listType = "";
  }

  for (let index = 0; index < lines.length; index += 1) {
    const value = lines[index].trim();
    const heading = value.match(/^(#{1,4})\s+(.+)$/);
    const orderedItem = value.match(/^\d+[.)]\s+(.+)$/);
    const unorderedItem = value.match(/^[-*+]\s+(.+)$/);
    if (!value) {
      flushParagraph();
      flushList();
      continue;
    }
    if (heading) {
      flushParagraph();
      flushList();
      const Heading = `h${Math.min(heading[1].length + 1, 5)}`;
      blocks.push(<Heading key={`h-${blocks.length}`}>{renderInlineMarkdown(heading[2])}</Heading>);
      continue;
    }
    if (value.startsWith("|") && value.endsWith("|")) {
      flushParagraph();
      flushList();
      const rows = [];
      while (index < lines.length && lines[index].trim().startsWith("|") && lines[index].trim().endsWith("|")) {
        rows.push(lines[index].trim().slice(1, -1).split("|").map((cell) => cell.trim()));
        index += 1;
      }
      index -= 1;
      const bodyRows = rows.filter((row) => !row.every((cell) => /^:?-{3,}:?$/.test(cell)));
      const [headerRow, ...dataRows] = bodyRows;
      if (headerRow) {
        blocks.push(<div className="review-table-scroll" key={`table-${blocks.length}`}><table><thead><tr>{headerRow.map((cell, cellIndex) => <th key={cellIndex}>{renderInlineMarkdown(cell)}</th>)}</tr></thead><tbody>{dataRows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}>{renderInlineMarkdown(cell)}</td>)}</tr>)}</tbody></table></div>);
      }
      continue;
    }
    if (orderedItem || unorderedItem) {
      flushParagraph();
      const nextType = orderedItem ? "ordered" : "unordered";
      if (listType && listType !== nextType) flushList();
      listType = nextType;
      listItems.push((orderedItem || unorderedItem)[1]);
      continue;
    }
    flushList();
    paragraph.push(value);
  }
  flushParagraph();
  flushList();
  return blocks;
}

function ResearchWorkspace({ initialDocument, initialMode = "compare" }) {
  const mode = initialMode;
  const [literatureStartMode, setLiteratureStartMode] = useState(null);
  const [literatureSearchQuery, setLiteratureSearchQuery] = useState("");
  const [literatureSearchResults, setLiteratureSearchResults] = useState([]);
  const [literatureSelectedPaperIds, setLiteratureSelectedPaperIds] = useState([]);
  const [expandedPaperIds, setExpandedPaperIds] = useState([]);
  const [topicLiteratureReview, setTopicLiteratureReview] = useState("");
  const [topicCitations, setTopicCitations] = useState([]);
  const [isGeneratingTopicReview, setIsGeneratingTopicReview] = useState(false);
  const [isSearchingLiterature, setIsSearchingLiterature] = useState(false);
  const [literatureSearchError, setLiteratureSearchError] = useState("");
  const [uploadedDocuments, setUploadedDocuments] = useState([]);
  const [selectedCriteria, setSelectedCriteria] = useState([]);
  const [question, setQuestion] = useState("");
  const [topic, setTopic] = useState("");
  const [result, setResult] = useState("");
  const [resultSources, setResultSources] = useState([]);
  const [error, setError] = useState("");
  const [isWorking, setIsWorking] = useState(false);
  const [generationStage, setGenerationStage] = useState("idle");
  const [uploadingCount, setUploadingCount] = useState(0);
  const [isDraggingFiles, setIsDraggingFiles] = useState(false);
  const fileInputRef = useRef(null);
  const documents = useMemo(() => {
    if (!initialDocument?.id) return uploadedDocuments;
    const existing = uploadedDocuments.find((item) => item.id === initialDocument.id);
    if (existing) {
      return uploadedDocuments.map((item) => item.id === initialDocument.id
        ? { ...item, name: initialDocument.name || item.name, status: initialDocument.status || item.status }
        : item);
    }
    return [...uploadedDocuments, {
      id: initialDocument.id,
      name: initialDocument.name,
      status: initialDocument.status,
      size: initialDocument.size,
    }];
  }, [uploadedDocuments, initialDocument]);

  async function searchLiteraturePapers(event) {
    event.preventDefault();
    const query = literatureSearchQuery.trim();
    if (!query || isSearchingLiterature) return;
    setIsSearchingLiterature(true);
    setLiteratureSearchError("");
    setLiteratureSearchResults([]);
    try {
      const response = await fetch(`${API_BASE_URL}/api/search?q=${encodeURIComponent(query)}&offset=0&page_size=5`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Paper search could not be completed.");
      const papers = Array.isArray(data.papers) ? data.papers.slice(0, MAX_PAPERS) : [];
      setLiteratureSearchResults(papers);
      setLiteratureSelectedPaperIds([]);
      setExpandedPaperIds([]);
      setTopicLiteratureReview("");
      setTopicCitations([]);
    } catch (searchError) {
      setLiteratureSearchError(searchError instanceof TypeError
        ? "Could not reach the backend. Make sure it is running and try again."
        : searchError.message);
    } finally {
      setIsSearchingLiterature(false);
    }
  }

  async function generateTopicReview() {
    const papers = literatureSearchResults.filter((paper) => literatureSelectedPaperIds.includes(paper.id));
    if (papers.length < 2 || isGeneratingTopicReview) return;
    setIsGeneratingTopicReview(true);
    setLiteratureSearchError("");
    setTopicLiteratureReview("");
    setTopicCitations([]);
    try {
      const response = await fetch(`${API_BASE_URL}/api/literature-review/topic`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ topic: literatureSearchQuery.trim(), papers }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not generate the literature review.");
      setTopicLiteratureReview(data.literature_review || "");
      setTopicCitations(Array.isArray(data.citations) ? data.citations : []);
      if (!data.literature_review) throw new Error("The backend returned an empty literature review.");
    } catch (reviewError) {
      setLiteratureSearchError(reviewError instanceof TypeError
        ? "Could not reach the backend. Make sure it is running and try again."
        : reviewError.message);
    } finally {
      setIsGeneratingTopicReview(false);
    }
  }

  function toggleLiteraturePaper(paperId) {
    setLiteratureSelectedPaperIds((current) => current.includes(paperId)
      ? current.filter((id) => id !== paperId)
      : current.length < MAX_PAPERS ? [...current, paperId] : current);
    setTopicLiteratureReview("");
    setTopicCitations([]);
  }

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
    const availableSlots = MAX_PAPERS - documents.length;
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
        setUploadedDocuments((current) => [...current, record]);
        const ready = await waitUntilReady(record.id);
        setUploadedDocuments((current) => current.map((item) => item.id === record.id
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
    const minimum = 2;
    if (readyDocuments.length < minimum || readyDocuments.length !== documents.length || !cleanPrompt || isWorking) return;

    setError("");
    setResult("");
    setResultSources([]);
    setIsWorking(true);
    try {
      let response;
      let data;
      if (mode === "compare") {
        response = await fetch(`${API_BASE_URL}/api/compare`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ document_ids: readyDocuments.map((item) => item.id), question: cleanPrompt }),
        });
        data = await response.json();
      } else {
        setGenerationStage("compare");
        const comparisonResponse = await fetch(`${API_BASE_URL}/api/compare`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            document_ids: readyDocuments.map((item) => item.id),
            question: `Compare the methods, findings, limitations, and research gaps in these papers for the literature-review topic: ${cleanPrompt}`,
          }),
        });
        const comparisonData = await comparisonResponse.json();
        if (!comparisonResponse.ok) throw new Error(comparisonData.detail || "Could not compare the uploaded papers.");

        setGenerationStage("review");
        response = await fetch(`${API_BASE_URL}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            document_ids: readyDocuments.map((item) => item.id),
            question: `Write a structured literature review about "${cleanPrompt}" using the uploaded papers. Synthesize common themes, compare findings, discuss limitations and research gaps, and cite claims with the supplied paper filenames and page numbers.`,
            task: "notes",
            context: { comparison_summary: comparisonData.comparison },
          }),
        });
        data = await response.json();
      }
      if (!response.ok) throw new Error(data.detail || "The request could not be completed.");
      const output = mode === "compare" ? data.comparison : data.answer;
      if (typeof output !== "string" || !output.trim()) throw new Error("The backend returned an empty result.");
      setResult(output);
      setResultSources(data.data?.sources || []);
      setGenerationStage("complete");
    } catch (requestError) {
      setError(requestError instanceof TypeError
        ? "Could not reach the backend. Make sure it is running and try again."
        : requestError.message);
    } finally {
      setIsWorking(false);
    }
  }

  function removeDocument(id) {
    setUploadedDocuments((current) => current.filter((item) => item.id !== id));
    setResult("");
  }

  function exportResult() {
    const sourceText = resultSources.length
      ? `\n\nSources\n${resultSources.map((source) => `${source.filename}${source.pages?.length ? `, pages ${source.pages.join(", ")}` : ""}`).join("\n")}`
      : "";
    const blob = new Blob([result, sourceText], { type: "text/plain;charset=utf-8" });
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

      {mode === "literature" && !literatureStartMode ? (
        <section className="literature-start-panel" aria-labelledby="literature-start-title">
          <div className="literature-start-heading">
            <h2 id="literature-start-title">How would you like to begin?</h2>
            <span>Choose a workflow</span>
          </div>
          <button type="button" className="literature-start-option" onClick={() => setLiteratureStartMode("topic")}>
            <Search size={24} aria-hidden="true" />
            <span><strong>Search by Topic</strong><small>Discover papers automatically</small></span>
            <ChevronRight size={20} aria-hidden="true" />
          </button>
          <button type="button" className="literature-start-option" onClick={() => setLiteratureStartMode("upload")}>
            <FileUp size={24} aria-hidden="true" />
            <span><strong>Upload PDFs</strong><small>Use your own research papers</small></span>
            <ChevronRight size={20} aria-hidden="true" />
          </button>
        </section>
      ) : mode === "literature" && literatureStartMode === "topic" ? (
        <>
        <button type="button" className="literature-change-mode literature-topic-back" onClick={() => setLiteratureStartMode(null)}>← Back</button>
        <section className="literature-topic-flow">
          <section className="literature-step-block">
            <span className="literature-step-number">1</span>
            <div className="literature-step-content">
              <h3>Enter Research Topic</h3>
              <p>Tell us what you're researching…</p>
              <form className="literature-topic-search" onSubmit={searchLiteraturePapers}>
                <input type="search" value={literatureSearchQuery} onChange={(event) => setLiteratureSearchQuery(event.target.value)} placeholder="Enter a research topic" aria-label="Search papers by topic" minLength={2} />
                <button type="submit" disabled={literatureSearchQuery.trim().length < 2 || isSearchingLiterature}><Search size={16} />{isSearchingLiterature ? "Finding…" : "Find Papers"}</button>
              </form>
            </div>
          </section>
          {literatureSearchError && <p className="workspace-error" role="alert">{literatureSearchError}</p>}
          <section className="literature-step-block literature-results-step">
            <span className="literature-step-number">2</span>
            <div className="literature-step-content">
              <div className="literature-step-title-row"><div><h3>Select Up to 5 Papers</h3><p>Choose which search results to include in your review.</p></div>{literatureSearchResults.length > 0 && <span>{literatureSelectedPaperIds.length} selected</span>}</div>
              {literatureSearchResults.length === 0 ? <div className="literature-no-results">Search a topic to see the top five papers here.</div> : (
                <div className="literature-search-results" aria-live="polite">
                  {literatureSearchResults.map((paper) => (
                    <article className={`literature-search-card ${literatureSelectedPaperIds.includes(paper.id) ? "selected" : ""}`} key={paper.id}>
                      <label className="literature-paper-select"><input type="checkbox" checked={literatureSelectedPaperIds.includes(paper.id)} onChange={() => toggleLiteraturePaper(paper.id)} aria-label={`Select ${paper.title}`} /></label>
                      <div><h3>{paper.title}</h3><p>{Array.isArray(paper.authors) ? paper.authors.join(", ") : paper.authors} · {paper.published?.slice(0, 4)}</p>{expandedPaperIds.includes(paper.id) && <p className="literature-paper-abstract">{paper.abstract}</p>}</div>
                      <button type="button" className="literature-abstract-toggle" onClick={() => setExpandedPaperIds((current) => current.includes(paper.id) ? current.filter((id) => id !== paper.id) : [...current, paper.id])}>{expandedPaperIds.includes(paper.id) ? "Hide Abstract" : "View Abstract"}</button>
                    </article>
                  ))}
                </div>
              )}
              {literatureSearchResults.length > 0 && <button type="button" className="literature-generate-button" onClick={generateTopicReview} disabled={literatureSelectedPaperIds.length < 2 || isGeneratingTopicReview}><Sparkles size={16} />{isGeneratingTopicReview ? "Downloading, reading, comparing, and generating review…" : "Generate Literature Review"}</button>}
            </div>
          </section>
  {topicLiteratureReview && (
  <>
    <article className="literature-topic-result">
      <h3>Literature Review</h3>
      <div className="review-markdown">
        {renderReviewMarkdown(topicLiteratureReview)}
      </div>
    </article>

    {topicCitations.length > 0 && (
      <article className="literature-topic-result literature-citations">
        <h3>References</h3>
        <p>Generated citations for the selected research papers.</p>

        {topicCitations.map((citation) => (
          <div className="citation-card" key={citation.arxiv_id}>
            <h4>{citation.title}</h4>

            {["ieee", "apa", "mla", "bibtex"].map((style) => (
              <div className="citation-format" key={style}>
                <strong>{style.toUpperCase()}</strong>
                <pre>{citation[style]}</pre>

                <button
                  type="button"
                  onClick={() => navigator.clipboard.writeText(citation[style])}
                >
                  Copy {style.toUpperCase()}
                </button>
              </div>
            ))}
          </div>
        ))}
      </article>
    )}
  </>
)}

        </section>
        </>
      ) : (
        <>
        {mode === "literature" && <button type="button" className="literature-change-mode" onClick={() => setLiteratureStartMode(null)}>← Back</button>}
        <form className={mode === "literature" ? "literature-pdf-form" : ""} onSubmit={handleGenerate}>
        <div className={`workspace-layout ${mode === "literature" ? "literature-pdf-layout" : ""}`}>
          <section className="workspace-panel paper-picker" aria-labelledby="selected-papers-title">
            <div className="workspace-panel-heading">
              <h2 id="selected-papers-title">{mode === "literature" ? "2. Upload Research Papers" : "Upload Papers"}</h2>
              {mode === "compare" && <span className="workspace-upload-count">{documents.length} / {MAX_PAPERS} uploaded</span>}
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
            {mode === "literature" ? (
              <div className="workspace-uploaded-files">
                <h3>Uploaded Files ({documents.length} / {MAX_PAPERS})</h3>
                {documents.length === 0 ? <p className="workspace-no-uploaded-files">No files uploaded yet</p> : (
                  <div className="workspace-paper-list">
                    {documents.map((document) => (
                      <article className="workspace-paper-row" key={document.id}>
                        <span className="workspace-pdf-icon" aria-hidden="true">PDF</span>
                        <span className="workspace-paper-details"><strong className="workspace-paper-name" title={document.name}>{document.name}</strong><small>{formatFileSize(document.size)} · {document.status === "ready" ? "Ready for review" : "Preparing paper…"}</small></span>
                        <small className={`workspace-paper-status ${document.status}`}>{document.status === "ready" ? "Ready" : "Processing"}</small>
                        <button type="button" className="workspace-remove-button" onClick={() => removeDocument(document.id)} aria-label={`Remove ${document.name}`} disabled={isWorking}><X size={17} /></button>
                      </article>
                    ))}
                  </div>
                )}
              </div>
            ) : documents.length > 0 && (
              <>
                <div className="workspace-paper-list">
                  {documents.map((document) => (
                    <article className="workspace-paper-row" key={document.id}>
                      <span className="workspace-pdf-icon" aria-hidden="true">PDF</span>
                      <span className="workspace-paper-details"><strong className="workspace-paper-name" title={document.name}>{document.name}</strong><small>{formatFileSize(document.size)} · {document.status === "ready" ? "Ready for comparison" : "Preparing paper…"}</small></span>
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
                <h2 id="criteria-title">1. Enter Research Topic</h2>
                <label className="workspace-field-label" htmlFor="literature-topic">Specify the topic for your literature review</label>
                <input id="literature-topic" type="text" value={topic} onChange={(event) => setTopic(event.target.value)} maxLength={2000} placeholder="For example: retrieval-augmented generation for research assistants" />
              </>
            )}
          </section>
        </div>

        {error && <p className="workspace-error" role="alert">{error}</p>}
        <button className="workspace-submit" type="submit" disabled={isWorking || uploadingCount > 0 || readyDocuments.length < 2 || readyDocuments.length !== documents.length || (mode === "compare" ? (!selectedCriteria.length && !question.trim()) : !topic.trim())}>
          <GitCompare size={18} />
          {isWorking ? (mode === "literature" && generationStage === "review" ? "Generating Literature Review…" : "Comparing papers…") : mode === "compare" ? "Compare Selected Papers" : "Generate Literature Review"}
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
          <article className="workspace-result-content"><h3><ChartNoAxesCombined size={19} /> {mode === "compare" ? "Comparison Summary" : "Review Summary"}</h3><div className="review-markdown">{renderReviewMarkdown(result)}</div></article>
        ) : (
          <div className="workspace-result-empty">
            {mode === "compare" ? <GitCompare size={25} aria-hidden="true" /> : <LayoutGrid size={25} aria-hidden="true" />}
            <h3>{mode === "compare" ? "Your comparison will appear here" : "Your review draft will appear here"}</h3>
            <p>{mode === "compare"
              ? "Upload at least two research papers and select your comparison criteria to generate an AI-powered comparison."
              : "Upload a research paper and enter a topic to create a grounded review draft."}</p>
          </div>
        )}
        {mode === "literature" && resultSources.length > 0 && (
          <div className="literature-source-list">
            <h3>PDF Sources</h3>
            {resultSources.map((source) => <p key={source.document_id}>{source.filename}{source.pages?.length ? ` · pages ${source.pages.join(", ")}` : ""}</p>)}
          </div>
        )}
      </section>
        </>
      )}
    </section>
  );
}

export default ResearchWorkspace;
