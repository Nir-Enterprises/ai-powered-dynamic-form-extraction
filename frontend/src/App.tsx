import { useCallback, useState } from "react";
import { apiUrl } from "./api";
import "./App.css";

type FieldSource = "ai" | "registry" | "heuristic" | "merged" | null;

type FieldItem = {
  label: string;
  type: string;
  value: string | number | boolean | null;
  source?: FieldSource;
};

type AnalyzeResponse = {
  document_id: number;
  doc_type_key: string;
  fields: FieldItem[];
  extraction_source: string;
};

function sourceBadge(source: FieldSource | undefined) {
  if (!source) return null;
  const map: Record<string, string> = {
    ai: "AI",
    registry: "Registry",
    heuristic: "Heuristic",
    merged: "Merged",
  };
  const cls = source === "ai" ? "ai" : source === "registry" ? "registry" : source === "heuristic" ? "heuristic" : "merged";
  return (
    <span className={`badge ${cls}`} title="Field origin">
      {map[source] ?? source}
    </span>
  );
}

export default function App() {
  const [docType, setDocType] = useState("default");
  const [fields, setFields] = useState<FieldItem[]>([]);
  const [documentId, setDocumentId] = useState<number | null>(null);
  const [extractionSource, setExtractionSource] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const [newFieldLabel, setNewFieldLabel] = useState("");

  const onFile = useCallback(
    async (file: File) => {
      setError(null);
      setLoading(true);
      try {
        const fd = new FormData();
        fd.append("file", file);
        fd.append("doc_type_key", docType.trim() || "default");
        const res = await fetch(apiUrl("/api/upload-analyze"), { method: "POST", body: fd });
        if (!res.ok) {
          const t = await res.text();
          throw new Error(t || res.statusText);
        }
        const data: AnalyzeResponse = await res.json();
        setDocumentId(data.document_id);
        setExtractionSource(data.extraction_source);
        setFields(
          data.fields.map((f) => ({
            ...f,
            value: f.value ?? "",
          }))
        );
      } catch (e) {
        setError(e instanceof Error ? e.message : "Upload failed");
      } finally {
        setLoading(false);
      }
    },
    [docType]
  );

  const updateField = (index: number, patch: Partial<FieldItem>) => {
    setFields((prev) => prev.map((f, i) => (i === index ? { ...f, ...patch } : f)));
  };

  const addCustomField = () => {
    const label = newFieldLabel.trim();
    if (!label) return;
    setFields((prev) => [...prev, { label, type: "text", value: "", source: "registry" }]);
    setNewFieldLabel("");
  };

  const saveToRegistry = async () => {
    if (documentId == null) return;
    setError(null);
    setLoading(true);
    try {
      const res = await fetch(apiUrl(`/api/documents/${documentId}/save-fields`), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          doc_type_key: docType.trim() || "default",
          fields: fields.map((f) => ({
            label: f.label,
            type: f.type || "text",
            value: f.value === "" ? null : f.value,
          })),
        }),
      });
      if (!res.ok) throw new Error(await res.text());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app">
      <header>
        <h1>Dynamic form extraction</h1>
        <p className="sub">
          Local FastAPI server merges AI-extracted fields with your shared registry for each document type.
        </p>
      </header>

      <section className="panel">
        <h2>1. Document type &amp; upload</h2>
        <div className="row">
          <div className="field-group">
            <label htmlFor="docType">Document type key (registry bucket)</label>
            <input
              id="docType"
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              placeholder="e.g. tax_return_2024"
            />
          </div>
        </div>
        <div
          className={`dropzone ${drag ? "drag" : ""}`}
          role="button"
          tabIndex={0}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            const f = e.dataTransfer.files[0];
            if (f) void onFile(f);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              document.getElementById("file-input")?.click();
            }
          }}
          onClick={() => document.getElementById("file-input")?.click()}
        >
          <p>
            Drop a <strong>PDF</strong> or <strong>image</strong> here, or click to choose.
          </p>
          <input
            id="file-input"
            type="file"
            accept=".pdf,image/*"
            style={{ display: "none" }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void onFile(f);
              e.target.value = "";
            }}
          />
        </div>
        {error && <div className="error">{error}</div>}
        {extractionSource && (
          <p className="status">
            Last extraction engine: <span className="mono">{extractionSource}</span>
            {extractionSource === "heuristic" && (
              <> — add <span className="mono">GOOGLE_API_KEY</span> or Ollama vision for multimodal extraction.</>
            )}
          </p>
        )}
      </section>

      {fields.length > 0 && (
        <section className="panel">
          <h2>2. Merged fields</h2>
          <p className="sub" style={{ marginTop: "-0.5rem" }}>
            AI-filled values are highlighted; registry-only rows start empty for similar future uploads.
          </p>
          <div className="form-rows">
            {fields.map((f, i) => (
              <div key={`${f.label}-${i}`} className="form-row">
                <div>
                  <span>{f.label}</span>
                  {sourceBadge(f.source)}
                </div>
                <select
                  value={f.type}
                  onChange={(e) => updateField(i, { type: e.target.value })}
                  aria-label={`Type for ${f.label}`}
                >
                  <option value="text">text</option>
                  <option value="date">date</option>
                  <option value="number">number</option>
                  <option value="checkbox">checkbox</option>
                  <option value="signature">signature</option>
                  <option value="other">other</option>
                </select>
                <input
                  value={f.value === null || f.value === undefined ? "" : String(f.value)}
                  onChange={(e) => updateField(i, { value: e.target.value })}
                  placeholder="Value"
                  style={{
                    borderColor:
                      f.source === "ai" || f.source === "merged"
                        ? "rgba(52, 211, 153, 0.45)"
                        : undefined,
                  }}
                />
              </div>
            ))}
          </div>

          <div className="add-row">
            <h3>Add extra field (saved to registry on submit)</h3>
            <div className="inline">
              <input
                value={newFieldLabel}
                onChange={(e) => setNewFieldLabel(e.target.value)}
                placeholder="e.g. Manager approval"
                onKeyDown={(e) => e.key === "Enter" && addCustomField()}
              />
              <button type="button" className="btn btn-secondary" onClick={addCustomField}>
                Add field
              </button>
            </div>
          </div>

          <div className="actions">
            <button type="button" className="btn btn-primary" disabled={loading} onClick={() => void saveToRegistry()}>
              Save &amp; register fields
            </button>
          </div>
        </section>
      )}

      {loading && <p className="status">Working…</p>}
    </div>
  );
}
