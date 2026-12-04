import { useEffect, useRef, useState } from "react";
import { Bot, FileText, Paperclip, Send, Sparkles, X } from "lucide-react";
import { API_BASE_URL } from "../api.js";

const suggestedQuestions = [
  "What is the main research question?",
  "Summarize the paper's methods",
  "What are the key findings?",
];

function UploadPdf({ document, onUploaded }) {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef(null);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, isLoading]);

  async function handleFileChange(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
    if (!isPdf) {
      setError("Please attach a PDF file.");
      return;
    }

    setError("");
    setIsUploading(true);
    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch(`${API_BASE_URL}/api/upload`, {
        method: "POST",
        body: formData,
      });
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "The PDF could not be uploaded.");
      }
      if (!data.document_id) {
        throw new Error("The upload API did not return a document_id.");
      }

      onUploaded({
        id: data.document_id,
        name: data.filename || file.name,
        pageCount: data.page_count,
        readerResult: {
          status: data.reader_result?.status,
          wordCount: data.reader_result?.word_count,
          paragraphCount: data.reader_result?.paragraph_count,
        },
      });
      setMessages([]);
    } catch (uploadError) {
      setError(
        uploadError instanceof TypeError
          ? "Could not reach the backend. The PDF upload endpoint may not be available yet."
          : uploadError.message,
      );
    } finally {
      setIsUploading(false);
    }
  }

  async function askQuestion(rawQuestion) {
    const cleanQuestion = rawQuestion.trim();
    if (!cleanQuestion || !document?.id || isLoading) return;

    setQuestion("");
    setError("");
    setMessages((current) => [
      ...current,
      { id: `${Date.now()}-user`, role: "user", content: cleanQuestion },
    ]);
    setIsLoading(true);

    try {
      const response = await fetch(`${API_BASE_URL}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_id: document.id, question: cleanQuestion }),
      });
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "I could not answer that question. Please try again.");
      }
      if (typeof data.answer !== "string" || !data.answer.trim()) {
        throw new Error("The chat API did not return an answer.");
      }

      setMessages((current) => [
        ...current,
        {
          id: `${Date.now()}-assistant`,
          role: "assistant",
          content: data.answer,
          sources: Array.isArray(data.sources) ? data.sources : [],
        },
      ]);
    } catch (chatError) {
      setError(
        chatError instanceof TypeError
          ? "The document chat service is not connected yet. Ask the team for the Module 3 chat endpoint."
          : chatError.message,
      );
    } finally {
      setIsLoading(false);
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    askQuestion(question);
  }

  function handleComposerKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <section className="chat-page" aria-labelledby="chat-title">
      <input
        ref={inputRef}
        className="chat-file-input"
        type="file"
        accept="application/pdf,.pdf"
        aria-label="Attach a PDF paper"
        onChange={handleFileChange}
      />

      <header className="chat-header">
        <div>
          <p className="eyebrow">RESEARCH ASSISTANT</p>
          <h1 id="chat-title">Upload and Analyse your paper</h1>
          <p>Upload a paper, then ask questions about its content.</p>
        </div>
        {document && (
          <div className="chat-header-actions">
            <div className="chat-document-pill is-ready" title={document.name}>
              <FileText size={17} aria-hidden="true" />
              <span>{document.name}</span>
              <button type="button" onClick={() => onUploaded(null)} aria-label="Remove active paper">
                <X size={15} />
              </button>
            </div>
          </div>
        )}
      </header>

      {!document && (
        <div className="chat-upload-prompt">
          <FileText size={20} aria-hidden="true" />
          <p>Attach a PDF to start a conversation grounded in your paper.</p>
          <button type="button" onClick={() => inputRef.current?.click()} disabled={isUploading}>
            <Paperclip size={16} aria-hidden="true" /> {isUploading ? "Uploading..." : "Attach PDF"}
          </button>
        </div>
      )}

      {document && (
        <section className="document-reader-panel" aria-labelledby="reader-result-title">
          <div className="document-reader-heading">
            <div>
              <p className="eyebrow">PDF READER</p>
              <h2 id="reader-result-title">Paper processed</h2>
            </div>
            <span className="reader-status">{document.readerResult?.status || "Ready"}</span>
          </div>
          <div className="reader-stats">
            <div><span>Pages</span><strong>{document.pageCount ?? "—"}</strong></div>
            <div><span>Words</span><strong>{document.readerResult?.wordCount ?? "—"}</strong></div>
            <div><span>Paragraphs</span><strong>{document.readerResult?.paragraphCount ?? "—"}</strong></div>
          </div>
        </section>
      )}

      <div className="chat-thread" aria-live="polite" aria-busy={isLoading || isUploading}>
        {messages.length === 0 ? (
          <div className="chat-welcome">
            <div className="chat-welcome-icon"><Sparkles size={23} /></div>
            <h2>{document ? "What would you like to understand?" : "Your paper conversation starts here"}</h2>
            <p>{document ? "Choose a suggestion or type a question about your paper." : "After attaching a paper, ask about its methods, findings, or key ideas."}</p>
            <div className="suggested-questions">
              {suggestedQuestions.map((suggestion) => (
                <button
                  type="button"
                  key={suggestion}
                  disabled={!document || isLoading}
                  onClick={() => askQuestion(suggestion)}
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="chat-messages">
            {messages.map((message) => (
              <article className={`chat-message ${message.role}`} key={message.id}>
                {message.role === "assistant" && (
                  <div className="assistant-avatar"><Bot size={18} /></div>
                )}
                <div className="chat-message-body">
                  <p>{message.content}</p>
                  {message.sources?.length > 0 && (
                    <div className="chat-sources">
                      <strong>Sources</strong>
                      {message.sources.map((source, index) => (
                        <div className="chat-source" key={`${source.page || "source"}-${index}`}>
                          <span>{source.title || document?.name}</span>
                          {source.page && <span>Page {source.page}</span>}
                          {source.quote && <blockquote>{source.quote}</blockquote>}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </article>
            ))}
            {isLoading && (
              <div className="chat-message assistant">
                <div className="assistant-avatar"><Bot size={18} /></div>
                <div className="chat-typing" aria-label="Assistant is thinking"><i /><i /><i /></div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {error && <p className="chat-error" role="alert">{error}</p>}

      <form className="chat-composer" onSubmit={handleSubmit}>
        <textarea
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={handleComposerKeyDown}
          placeholder={document ? "Ask a question about this paper..." : "Attach a PDF to start chatting..."}
          aria-label="Ask a question about the uploaded paper"
          rows={1}
          disabled={!document || isLoading || isUploading}
        />
        <button type="submit" aria-label="Send question" disabled={!document || !question.trim() || isLoading || isUploading}>
          <Send size={17} />
        </button>
      </form>
    </section>
  );
}

export default UploadPdf;
