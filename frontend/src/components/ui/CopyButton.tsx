"use client";

import { useState } from "react";

import { Icon } from "./Icon";
import { useToast } from "./ToastProvider";

export interface CopyButtonProps {
  value: string;
  label?: string;
  className?: string;
  stopPropagation?: boolean;
}

async function copyText(value: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return;
    } catch {
      // Fall through to the browser selection-based fallback.
    }
  }

  const field = document.createElement("textarea");
  field.value = value;
  field.setAttribute("readonly", "");
  field.style.position = "fixed";
  field.style.opacity = "0";
  document.body.appendChild(field);
  field.select();
  const copied = document.execCommand("copy");
  field.remove();
  if (!copied) throw new Error("Clipboard access is unavailable.");
}

export function CopyButton({ value, label = "Copy", className = "", stopPropagation = false }: CopyButtonProps) {
  const [copied, setCopied] = useState(false);
  const { error } = useToast();

  async function handleCopy() {
    try {
      await copyText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch (copyError) {
      error(copyError instanceof Error ? copyError.message : "Copy failed.");
    }
  }

  return (
    <button
      className={`copy-button ${className}`.trim()}
      type="button"
      onClick={(event) => {
        if (stopPropagation) event.stopPropagation();
        void handleCopy();
      }}
      aria-label={label}
      title={label}
    >
      <Icon name={copied ? "check" : "copy"} type={copied ? "solid" : "regular"} className={copied ? "copy-button-success" : ""} />
    </button>
  );
}
