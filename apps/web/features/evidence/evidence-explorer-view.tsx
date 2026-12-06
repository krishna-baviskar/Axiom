"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";
import {
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  FileText,
  Image as ImageIcon,
  Search,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useDocumentFragmentsQuery,
  useDocumentSpreadsheetQuery,
  useDocumentsQuery,
  useEvidenceQuery,
  useRequirementsQuery,
} from "@/hooks/use-axiom";
import { axiomApi } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";

interface RawBbox {
  x0?: number;
  y0?: number;
  x1?: number;
  y1?: number;
  page_width?: number;
  page_height?: number;
}

function columnLetters(colIndexZeroBased: number): string {
  let n = colIndexZeroBased + 1;
  let out = "";
  while (n > 0) {
    const rem = (n - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

export function EvidenceExplorerView({ tenderId }: { tenderId: string }) {
  const sp = useSearchParams();
  const initialDoc = sp.get("doc");
  const initialFrag = sp.get("frag");
  const initialReq = sp.get("req");

  const documents = useDocumentsQuery(tenderId);
  const requirements = useRequirementsQuery(tenderId);
  const evidence = useEvidenceQuery(tenderId);

  const [selectedDocId, setSelectedDocId] = React.useState<string | null>(initialDoc);
  const [selectedFragId, setSelectedFragId] = React.useState<string | null>(initialFrag);
  const [selectedReqId, setSelectedReqId] = React.useState<string | null>(initialReq);
  const [pageNumber, setPageNumber] = React.useState<number>(1);
  const [sheetIdx, setSheetIdx] = React.useState<number>(0);
  const [zoom, setZoom] = React.useState<number>(1);
  const [reqSearch, setReqSearch] = React.useState("");

  React.useEffect(() => {
    if (!selectedDocId && documents.data?.items[0]) {
      setSelectedDocId(documents.data.items[0].id);
    }
  }, [documents.data?.items, selectedDocId]);

  const activeDoc = React.useMemo(
    () => (documents.data?.items ?? []).find((d) => d.id === selectedDocId) ?? null,
    [documents.data?.items, selectedDocId]
  );

  const fragments = useDocumentFragmentsQuery(tenderId, selectedDocId);
  const spreadsheet = useDocumentSpreadsheetQuery(
    tenderId,
    activeDoc?.detected_type === "xlsx" ? selectedDocId : null
  );

  const activeFrag = React.useMemo(
    () => (fragments.data?.items ?? []).find((f) => f.id === selectedFragId) ?? null,
    [fragments.data?.items, selectedFragId]
  );

  usePageContext({
    pageType: "evidence",
    selectedDocumentId: selectedDocId,
    selectedFragmentId: selectedFragId,
    selectedRequirementId: selectedReqId,
    currentPdfPage: pageNumber,
    currentSheetName: spreadsheet.data?.sheets?.[sheetIdx]?.sheet_name ?? null,
  });

  React.useEffect(() => {
    if (activeFrag) {
      setPageNumber(Math.max(1, activeFrag.page_number));
    }
  }, [activeFrag]);

  // PDF.js Canvas rendering for real PDF files
  const canvasRef = React.useRef<HTMLCanvasElement | null>(null);
  const [pdfNumPages, setPdfNumPages] = React.useState<number>(1);
  const [pdfSize, setPdfSize] = React.useState<{ width: number; height: number } | null>(null);
  const [pdfError, setPdfError] = React.useState<string | null>(null);
  const [plainTextBody, setPlainTextBody] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!activeDoc || activeDoc.detected_type !== "pdf") return;
    let cancelled = false;
    setPdfError(null);

    const renderPdfPage = async () => {
      try {
        const pdfjs = await import("pdfjs-dist");
        pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
        const contentUrl = axiomApi.getDocumentContentUrl(tenderId, activeDoc.id);
        const loadingTask = pdfjs.getDocument({ url: contentUrl, withCredentials: true });
        const pdfDoc = await loadingTask.promise;
        if (cancelled) return;
        setPdfNumPages(pdfDoc.numPages);
        const clampedPage = Math.max(1, Math.min(pageNumber, pdfDoc.numPages));
        const page = await pdfDoc.getPage(clampedPage);
        if (cancelled) return;
        const viewport = page.getViewport({ scale: zoom * 1.15 });
        const canvas = canvasRef.current;
        if (!canvas) return;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        canvas.width = Math.floor(viewport.width);
        canvas.height = Math.floor(viewport.height);
        setPdfSize({ width: viewport.width, height: viewport.height });
        await page.render({ canvasContext: ctx, viewport, canvas }).promise;
      } catch (err) {
        if (!cancelled) {
          setPdfError(err instanceof Error ? err.message : "PDF rendering unavailable");
        }
      }
    };
    void renderPdfPage();
    return () => {
      cancelled = true;
    };
  }, [activeDoc, pageNumber, tenderId, zoom]);

  // Fetch plain text file body when viewing txt document
  React.useEffect(() => {
    if (!activeDoc || activeDoc.detected_type !== "txt") {
      setPlainTextBody(null);
      return;
    }
    let cancelled = false;
    fetch(axiomApi.getDocumentContentUrl(tenderId, activeDoc.id), { credentials: "include" })
      .then((res) => (res.ok ? res.text() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then((txt) => {
        if (!cancelled) setPlainTextBody(txt);
      })
      .catch(() => {
        if (!cancelled) setPlainTextBody(null);
      });
    return () => {
      cancelled = true;
    };
  }, [activeDoc, tenderId]);

  const evidenceForSelectedReq = React.useMemo(() => {
    const all = evidence.data?.items ?? [];
    if (!selectedReqId) return all.filter((e) => (selectedDocId ? e.document_id === selectedDocId : true));
    return all.filter((e) => e.requirement_id === selectedReqId);
  }, [evidence.data?.items, selectedDocId, selectedReqId]);

  const filteredReqs = React.useMemo(() => {
    const q = reqSearch.trim().toLowerCase();
    const list = requirements.data?.items ?? [];
    if (!q) return list;
    return list.filter(
      (r) =>
        r.parameter_label.toLowerCase().includes(q) ||
        r.original_value.toLowerCase().includes(q) ||
        r.original_wording.toLowerCase().includes(q)
    );
  }, [reqSearch, requirements.data?.items]);

  const rawBbox = (activeFrag?.bbox_json ?? null) as RawBbox | null;
  const hasRealBbox =
    rawBbox !== null &&
    typeof rawBbox.x0 === "number" &&
    typeof rawBbox.y0 === "number" &&
    typeof rawBbox.x1 === "number" &&
    typeof rawBbox.y1 === "number";

  if (documents.isLoading) return <PanelLoadingSkeleton rows={5} />;

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      {/* Left Split-Screen Source Viewer */}
      <Card className="lg:col-span-7">
        <CardHeader className="space-y-3 border-b border-[var(--axiom-border-subtle)] pb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <FileText className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Source Document Viewer
            </CardTitle>
            <div className="flex items-center gap-1">
              <Button
                size="sm"
                variant="outline"
                aria-label="Zoom out"
                onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.2).toFixed(2))))}
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </Button>
              <span className="tabular-nums-engineering px-1.5 text-xs">{Math.round(zoom * 100)}%</span>
              <Button
                size="sm"
                variant="outline"
                aria-label="Zoom in"
                onClick={() => setZoom((z) => Math.min(2.2, Number((z + 0.2).toFixed(2))))}
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Select source document"
              value={selectedDocId ?? ""}
              onChange={(e) => {
                setSelectedDocId(e.target.value);
                setSelectedFragId(null);
                setPageNumber(1);
                setSheetIdx(0);
              }}
              className="flex-1 min-w-[200px]"
            >
              {(documents.data?.items ?? []).map((doc) => (
                <option key={doc.id} value={doc.id}>
                  {doc.original_filename} ({doc.detected_type.toUpperCase()})
                </option>
              ))}
            </Select>

            {activeDoc?.detected_type === "pdf" ? (
              <div className="flex items-center gap-1">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={pageNumber <= 1}
                  onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
                  aria-label="Previous page"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                </Button>
                <span className="tabular-nums-engineering px-2 text-xs">
                  Page {pageNumber} / {Math.max(pdfNumPages, activeDoc.page_count || 1)}
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={pageNumber >= Math.max(pdfNumPages, activeDoc.page_count || 1)}
                  onClick={() => setPageNumber((p) => p + 1)}
                  aria-label="Next page"
                >
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            ) : null}
          </div>

          {activeFrag ? (
            <Alert variant={hasRealBbox ? "healthy" : "info"} title="Selected Evidence Coordinate Status">
              {hasRealBbox
                ? `Highlighting genuine bounding box on page ${activeFrag.page_number} (${activeFrag.clause_ref || "fragment"}).`
                : `Precise visual bounding box unavailable for ${activeFrag.clause_ref || activeFrag.cell_ref || `page ${activeFrag.page_number}`}; highlighting exact extracted text location instead (never fabricated).`}
            </Alert>
          ) : null}
        </CardHeader>

        <CardContent className="p-4">
          {!activeDoc ? (
            <p className="py-12 text-center text-xs text-[var(--axiom-text-muted)]">
              Upload tender documents to inspect source pages.
            </p>
          ) : activeDoc.detected_type === "pdf" ? (
            <div className="space-y-3">
              {pdfError ? (
                <Alert variant="warning" title="PDF Canvas Fallback to Extracted Fragments">
                  PDF binary preview ({pdfError}); displaying canonical fragments for page {pageNumber}.
                </Alert>
              ) : (
                <div className="relative max-h-[560px] overflow-auto rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-2">
                  <div className="relative inline-block">
                    <canvas ref={canvasRef} className="block" />
                    {hasRealBbox && rawBbox && pdfSize ? (
                      <div
                        className="pointer-events-none absolute border-2 border-[var(--axiom-accent-secondary)] bg-[var(--axiom-accent-secondary-tint)]"
                        style={{
                          left: `${((rawBbox.x0 ?? 0) / (rawBbox.page_width || 612)) * pdfSize.width}px`,
                          top: `${((rawBbox.y0 ?? 0) / (rawBbox.page_height || 792)) * pdfSize.height}px`,
                          width: `${(((rawBbox.x1 ?? 0) - (rawBbox.x0 ?? 0)) / (rawBbox.page_width || 612)) * pdfSize.width}px`,
                          height: `${(((rawBbox.y1 ?? 0) - (rawBbox.y0 ?? 0)) / (rawBbox.page_height || 792)) * pdfSize.height}px`,
                        }}
                      />
                    ) : null}
                  </div>
                </div>
              )}
              <div className="space-y-1.5 max-h-48 overflow-y-auto">
                {(fragments.data?.items ?? [])
                  .filter((f) => f.page_number === pageNumber)
                  .map((frag) => (
                    <button
                      key={frag.id}
                      type="button"
                      onClick={() => setSelectedFragId(frag.id)}
                      className={cn(
                        "block w-full rounded border px-3 py-2 text-left text-xs",
                        frag.id === selectedFragId
                          ? "border-[var(--axiom-accent-secondary)] bg-[var(--axiom-accent-secondary-tint)]"
                          : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)]"
                      )}
                    >
                      <span className="font-semibold">{frag.clause_ref || `P.${frag.page_number}`}:</span>{" "}
                      {frag.raw_text}
                    </button>
                  ))}
              </div>
            </div>
          ) : activeDoc.detected_type === "xlsx" ? (
            (() => {
              const sheets = spreadsheet.data?.sheets ?? [];
              const activeSheet = sheets[sheetIdx];
              const colCount = activeSheet?.rows?.[0]?.length ?? 0;
              return (
                <div className="space-y-3">
                  {spreadsheet.isLoading ? (
                    <PanelLoadingSkeleton rows={4} />
                  ) : sheets.length > 0 ? (
                    <>
                      <div className="flex flex-wrap gap-1.5">
                        {sheets.map((sh, i) => (
                          <Button
                            key={sh.sheet_name}
                            size="sm"
                            variant={sheetIdx === i ? "default" : "outline"}
                            onClick={() => setSheetIdx(i)}
                          >
                            <FileSpreadsheet className="h-3.5 w-3.5" />
                            {sh.sheet_name}
                          </Button>
                        ))}
                      </div>
                      <div className="max-h-[540px] overflow-auto rounded border border-[var(--axiom-border-subtle)]">
                        <table className="w-full border-collapse text-left text-[11px]">
                          <thead>
                            <tr className="bg-[var(--axiom-bg-elevated)]">
                              <th className="border border-[var(--axiom-border-subtle)] px-2 py-1 text-[var(--axiom-text-muted)]">
                                #
                              </th>
                              {Array.from({ length: colCount }).map((_, cIdx) => (
                                <th
                                  key={cIdx}
                                  className="tabular-nums-engineering border border-[var(--axiom-border-subtle)] px-2 py-1 text-[var(--axiom-text-muted)]"
                                >
                                  {columnLetters(cIdx)}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {(activeSheet?.rows ?? []).map((rvals, rIdx) => (
                              <tr key={rIdx}>
                                <td className="tabular-nums-engineering border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] px-2 py-1 text-[var(--axiom-text-muted)]">
                                  {rIdx + 1}
                                </td>
                                {rvals.map((val, cIdx) => {
                                  const cellRef = `${columnLetters(cIdx)}${rIdx + 1}`;
                                  const isHighlighted =
                                    Boolean(activeFrag?.cell_ref) &&
                                    activeFrag?.cell_ref?.toUpperCase().includes(cellRef);
                                  return (
                                    <td
                                      key={cIdx}
                                      className={cn(
                                        "border border-[var(--axiom-border-subtle)] px-2 py-1",
                                        isHighlighted
                                          ? "bg-[var(--axiom-accent-secondary-tint)] font-semibold ring-1 ring-[var(--axiom-accent-secondary)]"
                                          : ""
                                      )}
                                    >
                                      {val}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  ) : (
                    <p className="text-xs text-[var(--axiom-text-muted)]">No spreadsheet grid rows returned.</p>
                  )}
                </div>
              );
            })()
          ) : activeDoc.detected_type === "png" || activeDoc.detected_type === "jpg" ? (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-xs text-[var(--axiom-text-secondary)]">
                <ImageIcon className="h-3.5 w-3.5" />
                <span>Drawing / Scanned Sheet Inspection</span>
              </div>
              <div className="relative max-h-[560px] overflow-auto rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-2">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={axiomApi.getDocumentContentUrl(tenderId, activeDoc.id)}
                  crossOrigin="use-credentials"
                  alt={activeDoc.original_filename}
                  style={{ transform: `scale(${zoom})`, transformOrigin: "top left" }}
                  className="max-w-full"
                />
              </div>
            </div>
          ) : (
            <div className="max-h-[560px] space-y-2 overflow-y-auto rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-4 text-xs leading-relaxed">
              {(fragments.data?.items ?? []).length > 0 ? (
                (fragments.data?.items ?? []).map((frag) => (
                  <button
                    key={frag.id}
                    type="button"
                    onClick={() => setSelectedFragId(frag.id)}
                    className={cn(
                      "block w-full rounded border px-3 py-2 text-left transition-colors",
                      frag.id === selectedFragId
                        ? "border-[var(--axiom-accent-secondary)] bg-[var(--axiom-accent-secondary-tint)]"
                        : "border-transparent hover:bg-[var(--axiom-bg-elevated)]"
                    )}
                  >
                    <span className="mr-2 font-mono text-[10px] text-[var(--axiom-accent-secondary)]">
                      [{frag.clause_ref || `L.${frag.page_number}`}]
                    </span>
                    <span className="whitespace-pre-wrap">{frag.raw_text}</span>
                  </button>
                ))
              ) : (
                <pre className="whitespace-pre-wrap font-mono">{plainTextBody ?? "Loading document..."}</pre>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Right Split-Screen Requirements & Multi-Source Evidence Selector */}
      <div className="space-y-4 lg:col-span-5">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Requirements &amp; Clauses ({filteredReqs.length})</CardTitle>
            <CardDescription>Select a requirement to jump to every supporting evidence source.</CardDescription>
            <div className="relative pt-1">
              <Search className="pointer-events-none absolute left-2.5 top-3.5 h-3.5 w-3.5 text-[var(--axiom-text-muted)]" />
              <Input
                value={reqSearch}
                onChange={(e) => setReqSearch(e.target.value)}
                placeholder="Search requirement wording or values..."
                className="pl-8 text-xs"
              />
            </div>
          </CardHeader>
          <CardContent className="max-h-72 space-y-2 overflow-y-auto">
            {filteredReqs.length === 0 ? (
              <p className="text-xs text-[var(--axiom-text-muted)]">No matching requirements.</p>
            ) : (
              filteredReqs.slice(0, 60).map((req) => (
                <button
                  key={req.id}
                  type="button"
                  onClick={() => setSelectedReqId(req.id === selectedReqId ? null : req.id)}
                  className={cn(
                    "block w-full rounded-md border px-3 py-2 text-left text-xs transition-colors",
                    req.id === selectedReqId
                      ? "border-[var(--axiom-accent-primary)] bg-[var(--axiom-accent-primary-tint)]"
                      : "border-[var(--axiom-border-subtle)] hover:bg-[var(--axiom-bg-elevated)]"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{req.parameter_label}</span>
                    <Badge variant="default">{req.domain}</Badge>
                  </div>
                  <div className="mt-1 text-[11px] text-[var(--axiom-text-secondary)]">
                    {req.original_value} {req.original_unit ?? ""}
                  </div>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-sm">
              Supporting Evidence Sources ({evidenceForSelectedReq.length})
            </CardTitle>
            <CardDescription>
              Multiple evidence sources preserved independently with authority rank.
            </CardDescription>
          </CardHeader>
          <CardContent className="max-h-72 space-y-2 overflow-y-auto text-xs">
            {evidenceForSelectedReq.length === 0 ? (
              <p className="text-[var(--axiom-text-muted)]">
                Select a requirement above or inspect document fragments on the left.
              </p>
            ) : (
              evidenceForSelectedReq.map((ev) => (
                <button
                  key={ev.id}
                  type="button"
                  onClick={() => {
                    setSelectedDocId(ev.document_id);
                    setSelectedFragId(ev.fragment_id);
                  }}
                  className={cn(
                    "block w-full rounded-md border p-2.5 text-left transition-colors",
                    ev.fragment_id === selectedFragId
                      ? "border-[var(--axiom-accent-secondary)] bg-[var(--axiom-accent-secondary-tint)]"
                      : "border-[var(--axiom-border-subtle)] hover:bg-[var(--axiom-bg-elevated)]"
                  )}
                >
                  <div className="flex items-center justify-between text-[10px] text-[var(--axiom-text-muted)]">
                    <span className="font-semibold text-[var(--axiom-accent-secondary)]">{ev.link_role}</span>
                    <span>Authority Rank {ev.authority_rank}</span>
                  </div>
                  <p className="mt-1 text-[var(--axiom-text-secondary)]">&ldquo;{ev.quoted_excerpt}&rdquo;</p>
                </button>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
