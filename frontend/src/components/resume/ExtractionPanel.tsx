"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { useEffect, useState } from "react";

export interface ExtractionData {
  resume_id: string;
  extraction_id: string | null;
  status: string;
  file_type: string | null;
  extraction_method: string | null;
  page_count: number;
  quality: number;
  parser_provider: string;
  warnings: string[];
  layout: Record<string, unknown>;
  extracted_text: string | null;
  created_at: string | null;
  error: string | null;
}

/** Extraction metadata + raw text evidence viewer. */
export function ExtractionPanel({
  extraction,
  onReparse,
  reparsing,
}: {
  extraction: ExtractionData | null;
  onReparse: () => void;
  reparsing: boolean;
}) {
  const [showText, setShowText] = useState(false);

  if (!extraction) {
    return (
      <Card>
        <CardHeader
          title="Extraction"
          description="How the document was read and converted to text"
        />
        <CardBody>
          <EmptyState
            icon="fileText"
            title="No extraction record"
            description="Upload or reparse the resume to populate extraction metadata."
          />
        </CardBody>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader
        title="Extraction"
        description={`Method: ${extraction.extraction_method ?? "unknown"} · ${extraction.page_count} page(s) · provider: ${extraction.parser_provider}`}
        action={
          <Button size="sm" variant="secondary" onClick={onReparse} loading={reparsing}>
            <Icon name="refresh" size={13} />
            Reparse
          </Button>
        }
      />
      <CardBody className="space-y-3" data-testid="extraction-panel">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={extraction.status === "completed" ? "success" : "warning"}>
            {extraction.status}
          </Badge>
          <Badge tone="neutral">{extraction.file_type?.toUpperCase() ?? "?"}</Badge>
          <Badge tone={extraction.quality >= 0.6 ? "success" : "warning"}>
            text quality {Math.round(extraction.quality * 100)}%
          </Badge>
          {extraction.warnings.length > 0 && (
            <Badge tone="warning" dot>
              {extraction.warnings.length} warning
              {extraction.warnings.length === 1 ? "" : "s"}
            </Badge>
          )}
        </div>

        {extraction.warnings.length > 0 && (
          <ul className="list-inside list-disc rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
            {extraction.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        )}

        {extraction.extracted_text ? (
          <>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setShowText((v) => !v)}
              aria-expanded={showText}
            >
              <Icon name={showText ? "chevronDown" : "chevronRight"} size={13} />
              {showText ? "Hide" : "Show"} extracted text
            </Button>
            {showText && (
              <pre
                className="max-h-96 overflow-auto whitespace-pre-wrap rounded-xl border border-ink-200 bg-ink-950 p-4 font-mono text-xs leading-relaxed text-ink-100 scrollbar-slim"
                data-testid="extracted-text"
              >
                {extraction.extracted_text}
              </pre>
            )}
          </>
        ) : (
          <p className="text-xs text-ink-500">
            Raw text not stored for this resume (uploaded before extraction persistence).
          </p>
        )}
      </CardBody>
    </Card>
  );
}

export default ExtractionPanel;
