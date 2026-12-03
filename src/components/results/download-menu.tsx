"use client";

import { useState } from "react";
import JSZip from "jszip";
import {
  Archive,
  ChevronDown,
  Download,
  FileSpreadsheet,
  FileText,
  Loader2,
  Terminal,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { ResearchDeliverables } from "@/types/research";

interface DownloadMenuProps {
  deliverables: ResearchDeliverables;
}

export function triggerTextDownload(
  filename: string,
  content: string,
  mimeType: string
) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export function DownloadMenu({ deliverables }: DownloadMenuProps) {
  const [zipping, setZipping] = useState(false);

  const hasCsv = Boolean(deliverables.resultsCsv);
  const hasMd = Boolean(deliverables.resultsMd);
  const hasLog = Boolean(deliverables.logMd);
  const hasAny = hasCsv || hasMd || hasLog;

  const handleDownloadAllZip = async () => {
    if (!hasAny || zipping) return;
    setZipping(true);
    try {
      const zip = new JSZip();
      if (deliverables.resultsCsv) {
        zip.file("results.csv", deliverables.resultsCsv);
      }
      if (deliverables.resultsMd) {
        zip.file("results.md", deliverables.resultsMd);
      }
      if (deliverables.logMd) {
        zip.file("log.md", deliverables.logMd);
      }

      const blob = await zip.generateAsync({ type: "blob" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `threadscout-${deliverables.runId}.zip`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
      toast.success("Downloaded deliverable archive (.zip)");
    } catch {
      toast.error("Failed to package deliverables into a ZIP archive.");
    } finally {
      setZipping(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        variant="outline"
        size="sm"
        disabled={!hasAny || zipping}
        onClick={handleDownloadAllZip}
      >
        {zipping ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <Archive className="h-3.5 w-3.5 text-primary" />
        )}
        Download all (.zip)
      </Button>

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" disabled={!hasAny}>
            <Download className="h-3.5 w-3.5" />
            Individual files
            <ChevronDown className="h-3.5 w-3.5 opacity-60" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          <DropdownMenuLabel>Original deliverables</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            disabled={!hasCsv}
            onClick={() =>
              deliverables.resultsCsv &&
              triggerTextDownload(
                "results.csv",
                deliverables.resultsCsv,
                "text/csv;charset=utf-8"
              )
            }
          >
            <FileSpreadsheet className="h-4 w-4 text-primary" />
            <span>Download CSV (results.csv)</span>
          </DropdownMenuItem>
          <DropdownMenuItem
            disabled={!hasMd}
            onClick={() =>
              deliverables.resultsMd &&
              triggerTextDownload(
                "results.md",
                deliverables.resultsMd,
                "text/markdown;charset=utf-8"
              )
            }
          >
            <FileText className="h-4 w-4 text-primary" />
            <span>Download research report</span>
          </DropdownMenuItem>
          <DropdownMenuItem
            disabled={!hasLog}
            onClick={() =>
              deliverables.logMd &&
              triggerTextDownload(
                "log.md",
                deliverables.logMd,
                "text/markdown;charset=utf-8"
              )
            }
          >
            <Terminal className="h-4 w-4 text-primary" />
            <span>Download execution log</span>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}
