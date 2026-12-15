import { BookOpenText, ClipboardPaste, FileText, Search, Trash2, Upload } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNotice, Field, Input, Modal, PageHeader, Spinner, Textarea, useToast } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtInt, plural, timeAgo } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { DocumentItem, Passage } from "../lib/types";

export default function KnowledgePage() {
  const { can } = useAuth();
  const toast = useToast();
  const docs = useApi<{ items: DocumentItem[]; embedder: string }>("/knowledge/documents");
  const [query, setQuery] = useState("What approval is needed for a refund over $500?");
  const [results, setResults] = useState<Passage[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [paste, setPaste] = useState({ title: "", content: "" });
  const [pasteError, setPasteError] = useState<ApiError | null>(null);
  const [viewing, setViewing] = useState<{ document: DocumentItem; chunks: { ordinal: number; content: string }[] } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const writable = can("knowledge:write");

  async function search(e?: FormEvent) {
    e?.preventDefault();
    setSearching(true);
    try {
      setResults((await api<{ results: Passage[] }>("/knowledge/search", { method: "POST", json: { query, top_k: 5 } })).results);
    } catch (err) { toast("error", (err as Error).message); } finally { setSearching(false); }
  }
  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setUploading(true);
    for (const file of Array.from(files)) {
      const form = new FormData();
      form.append("file", file);
      try {
        const doc = await api<DocumentItem>("/knowledge/upload", { method: "POST", body: form });
        toast("success", `Indexed "${doc.title}" (${plural(doc.chunk_count, "chunk")})`);
      } catch (err) { toast("error", `${file.name}: ${(err as Error).message}`); }
    }
    setUploading(false);
    if (fileRef.current) fileRef.current.value = "";
    void docs.reload();
  }
  async function savePaste() {
    try {
      await api("/knowledge/documents", { method: "POST", json: paste });
      toast("success", `Indexed "${paste.title}"`);
      setPasteOpen(false);
      setPaste({ title: "", content: "" });
      void docs.reload();
    } catch (err) { setPasteError(err as ApiError); }
  }
  async function remove(doc: DocumentItem) {
    if (!confirm(`Remove "${doc.title}" from the knowledge base?`)) return;
    try { await api(`/knowledge/documents/${doc.id}`, { method: "DELETE" }); toast("success", "Document removed"); void docs.reload(); }
    catch (err) { toast("error", (err as Error).message); }
  }

  return (
    <>
      <PageHeader eyebrow="Build" title="Knowledge base" description="Documents are split into overlapping chunks, embedded and stored in pgvector. Agents with knowledge access and Knowledge-search steps retrieve from here, scoped to your organization."
        actions={writable && <>
          <Button icon={ClipboardPaste} onClick={() => setPasteOpen(true)}>Paste text</Button>
          <Button variant="primary" icon={Upload} loading={uploading} onClick={() => fileRef.current?.click()}>Upload files</Button>
          <input ref={fileRef} type="file" multiple accept=".pdf,.txt,.md,.csv,.json" className="hidden" onChange={(e) => upload(e.target.files)} data-testid="kb-upload" />
        </>} />
      <ErrorNotice error={docs.error} onRetry={docs.reload} />
      <div className="grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader title="Documents" description={docs.data ? `${docs.data.items.length} indexed · embedder ${docs.data.embedder}` : undefined} />
          {!docs.data ? <Spinner /> : docs.data.items.length === 0 ? (
            <EmptyState icon={BookOpenText} title="No documents yet" description="Upload PDFs, Markdown or text to ground your agents' answers." />
          ) : (
            <ul className="divide-y divide-line">
              {docs.data.items.map((d) => (
                <li key={d.id} className="flex items-center gap-3 px-5 py-3">
                  <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-subtle text-muted"><FileText className="size-4" /></div>
                  <button className="min-w-0 flex-1 text-left" onClick={async () => setViewing(await api(`/knowledge/documents/${d.id}/chunks`))}>
                    <div className="truncate text-sm font-medium hover:text-accent">{d.title}</div>
                    <div className="text-xs text-muted">{fmtInt(d.char_count)} chars · {plural(d.chunk_count, "chunk")} · {d.mime_type} · {timeAgo(d.created_at)}</div>
                  </button>
                  <Badge>{d.embedding_model}</Badge>
                  {writable && <button aria-label={`Delete ${d.title}`} onClick={() => remove(d)} className="rounded-md p-1.5 text-muted hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-500/10"><Trash2 className="size-4" /></button>}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="Retrieval tester" description="Run the same similarity search agents use" />
          <form onSubmit={search} className="flex gap-2 p-4">
            <Input aria-label="Search query" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Ask a question…" />
            <Button type="submit" variant="primary" icon={Search} loading={searching} disabled={query.trim().length < 2}>Search</Button>
          </form>
          <div className="space-y-3 px-4 pb-4">
            {results === null ? <p className="text-sm text-muted">Results show the matched chunk and its cosine similarity.</p>
              : results.length === 0 ? <p className="text-sm text-muted">No matching passages.</p>
              : results.map((p, i) => (
                <div key={p.chunk_id} className="rounded-lg border border-line p-3">
                  <div className="mb-1 flex items-center justify-between gap-2 text-xs"><span className="font-medium">#{i + 1} · {p.document}</span><Badge tone="accent">score {p.score.toFixed(3)}</Badge></div>
                  <p className="line-clamp-4 text-sm text-muted">{p.content}</p>
                </div>
              ))}
          </div>
        </Card>
      </div>

      <Modal open={pasteOpen} onClose={() => setPasteOpen(false)} title="Add text to the knowledge base" wide
        footer={<><Button onClick={() => setPasteOpen(false)}>Cancel</Button><Button variant="primary" onClick={savePaste} disabled={paste.title.length < 2 || paste.content.length < 20}>Index document</Button></>}>
        <div className="space-y-4">
          <Field label="Title"><Input value={paste.title} onChange={(e) => setPaste({ ...paste, title: e.target.value })} /></Field>
          <Field label="Content" hint="Markdown headings are used as preferred split points."><Textarea rows={12} value={paste.content} onChange={(e) => setPaste({ ...paste, content: e.target.value })} /></Field>
          <ErrorNotice error={pasteError} />
        </div>
      </Modal>
      <Modal open={Boolean(viewing)} onClose={() => setViewing(null)} wide title={viewing?.document.title ?? ""} description={viewing ? `${viewing.chunks.length} chunks · ${viewing.document.embedding_model}` : ""}>
        <ol className="space-y-3">{viewing?.chunks.map((c) => (
          <li key={c.ordinal} className="rounded-lg border border-line p-3 text-sm"><div className="mb-1 text-xs font-medium text-muted">Chunk {c.ordinal + 1}</div><p className="whitespace-pre-wrap">{c.content}</p></li>))}</ol>
      </Modal>
    </>
  );
}
