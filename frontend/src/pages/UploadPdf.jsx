import { useEffect, useRef, useState } from "react";
import { Bot, FileText, Paperclip, Send, Sparkles, X } from "lucide-react";
import { API_BASE_URL } from "../api.js";

const suggestedQuestions = [
  "What is the main research question?",
  "Summarize the paper's methods",
  "What are the key findings?",
];

function renderInlineMarkdown(text) {
  const tokens = text.split(/(\*\*.+?\*\*|__.+?__|`[^`]+`|\*[^*]+\*|_[^_]+_)/g);
  return tokens.filter(Boolean).map((token, index) => {
    const key = `inline-${index}`;
    if ((token.startsWith("**") && token.endsWith("**")) || (token.startsWith("__") && token.endsWith("__"))) {
      return <strong key={key}>{token.slice(2, -2)}</strong>;
    }
    if (token.startsWith("`") && token.endsWith("`")) {
      return <code key={key}>{token.slice(1, -1)}</code>;
    }
    if ((token.startsWith("*") && token.endsWith("*")) || (token.startsWith("_") && token.endsWith("_"))) {
      return <em key={key}>{token.slice(1, -1)}</em>;
    }
    return token;
  });
}

function renderAssistantMarkdown(markdown) {
  const blocks = [];
  let paragraph = [];
  let items = [];
  let listType = null;
  let nextOrderedNumber = 1;

  function flushParagraph() {
    if (paragraph.length) {
      blocks.push(<p key={`p-${blocks.length}`}>{renderInlineMarkdown(paragraph.join(" "))}</p>);
      paragraph = [];
    }
  }

  function flushList() {
    if (items.length) {
      const List = listType === "ordered" ? "ol" : "ul";
      const start = nextOrderedNumber;
      blocks.push(
        <List key={`list-${blocks.length}`} start={listType === "ordered" ? start : undefined}>
          {items.map((item, index) => <li key={`item-${index}`}>{renderInlineMarkdown(item)}</li>)}
        </List>,
      );
      if (listType === "ordered") nextOrderedNumber += items.length;
      items = [];
      listType = null;
    }
  }

  const normalized = markdown
    .replace(/\\\r?\n/g, "\n")
    .replaceAll("\\*", "*")
    .replaceAll("\\_", "_")
    .replaceAll("\\`", "`")
    .replaceAll("\\#", "#")
    .replaceAll("\\.", ".");

  for (const line of normalized.split(/\r?\n/)) {
    const value = line.trim();
    const heading = value.match(/^(#{1,3})\s+(.+)$/);
    const ordered = value.match(/^\d+[.)]\s+(.+)$/);
    const unordered = value.match(/^[-*+]\s+(.+)$/);

    if (!value) {
      flushParagraph();
    } else if (heading) {
      flushParagraph();
      flushList();
      nextOrderedNumber = 1;
      const Heading = `h${heading[1].length}`;
      blocks.push(<Heading key={`h-${blocks.length}`}>{renderInlineMarkdown(heading[2])}</Heading>);
    } else if (ordered || unordered) {
      flushParagraph();
      const type = ordered ? "ordered" : "unordered";
      if (listType && listType !== type) flushList();
      listType = type;
      items.push((ordered || unordered)[1]);
    } else {
      flushList();
      nextOrderedNumber = 1;
      paragraph.push(value);
    }
  }

  flushParagraph();
  flushList();
  return blocks;
}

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

  async function waitForDocumentReady(documentId, filename) {
    try {
      for (let attempt = 0; attempt < 300; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
        const response = await fetch(
          `${API_BASE_URL}/api/documents/${encodeURIComponent(documentId)}/status`,
        );
        const data = await response.json();

        if (!response.ok) {
          throw new Error(data.detail || "Could not check PDF processing status.");
        }
        if (data.status === "ready") {
          onUploaded({
            id: documentId,
            name: data.filename || filename,
            status: "ready",
          });
          return;
        }
        if (data.status === "failed") {
          throw new Error(data.detail || "The PDF could not be processed.");
        }
      }

      throw new Error("PDF processing is taking longer than expected. Check the backend and try again.");
    } catch (processingError) {
      onUploaded(null);
      setError(processingError.message);
    }
  }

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
    setMessages([]);
    onUploaded({ name: file.name, status: "processing" });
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
        status: "processing",
      });
      void waitForDocumentReady(data.document_id, data.filename || file.name);
    } catch (uploadError) {
      onUploaded(null);
      setError(
        uploadError instanceof TypeError
          ? "Could not reach the backend. Make sure it is running and try again."
          : uploadError.message,
      );
    } finally {
      setIsUploading(false);
    }
  }

  async function askQuestion(rawQuestion) {
    const cleanQuestion = rawQuestion.trim();
    if (!cleanQuestion || document?.status !== "ready" || isLoading) return;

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
        body: JSON.stringify({
          document_id: document.id,
          question: cleanQuestion,
          task: "read",
        }),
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
        },
      ]);
    } catch (chatError) {
      setError(
        chatError instanceof TypeError
          ? "Could not reach the backend. Make sure it is running and try again."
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

  function handleRemoveDocument() {
    setMessages([]);
    setQuestion("");
    setError("");
    onUploaded(null);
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
            <div className={`chat-document-pill ${document.status === "ready" ? "is-ready" : ""}`} title={document.name}>
              <FileText size={17} aria-hidden="true" />
              <span>{document.name}</span>
              {document.status === "ready" ? (
                <small className="chat-document-status is-ready">Uploaded</small>
              ) : (
                <span className="chat-document-spinner" role="status" aria-label="Rendering PDF" title="Rendering PDF" />
              )}
              <button type="button" onClick={handleRemoveDocument} aria-label="Remove active paper" disabled={document.status === "processing" || isLoading}>
                <X size={15} />
              </button>
            </div>
          </div>
        )}
      </header>

      {!document && (
        <div className="chat-upload-prompt">
          <FileText size={20} aria-hidden="true" />
          <p>Attach a PDF to start a conversation.</p>
          <button type="button" onClick={() => inputRef.current?.click()} disabled={isUploading}>
            <Paperclip size={16} aria-hidden="true" /> {isUploading ? "Uploading..." : "Attach PDF"}
          </button>
        </div>
      )}

      <div className="chat-thread" aria-live="polite" aria-busy={isLoading || isUploading || document?.status === "processing"}>
        {messages.length === 0 ? (
          <div className="chat-welcome">
            <div className="chat-welcome-icon"><Sparkles size={23} /></div>
            <h2>{document?.status === "ready" ? "What would you like to understand?" : "Your paper conversation starts here"}</h2>
            <p>{document?.status === "ready" ? "Choose a suggestion or type a question about your paper." : "After attaching a paper, ask about its methods, findings, or key ideas."}</p>
            <div className="suggested-questions">
              {suggestedQuestions.map((suggestion) => (
                <button
                  type="button"
                  key={suggestion}
                  disabled={document?.status !== "ready" || isLoading}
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
                  {message.role === "assistant" ? (
                    <div className="chat-markdown">{renderAssistantMarkdown(message.content)}</div>
                  ) : (
                    <p>{message.content}</p>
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
          disabled={document?.status !== "ready" || isLoading || isUploading}
        />
        <button type="submit" aria-label="Send question" disabled={document?.status !== "ready" || !question.trim() || isLoading || isUploading}>
          <Send size={17} />
        </button>
      </form>
    </section>
  );
}

export default UploadPdf;
