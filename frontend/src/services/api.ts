"use client";

import { useEffect } from "react";

export interface ApiErrorBody {
  error_code?: string;
  message?: string;
  layer?: string;
  endpoint?: string;
  timestamp?: string;
}

export interface TraceRecord {
  status: "success" | "error";
  error_code: string;
  message: string;
  layer: string;
  endpoint: string;
  timestamp: string;
  http_status?: number;
}

export interface RequestTraceOptions {
  successMessage?: string;
}

export class ApiError extends Error {
  error_code: string;
  layer: string;
  endpoint: string;
  timestamp: string;
  http_status?: number;

  constructor(body: ApiErrorBody, endpoint: string, httpStatus?: number) {
    super(body.message || "The request failed.");
    this.name = "ApiError";
    this.error_code = body.error_code || "INTERNAL_ERR";
    this.layer = body.layer || "frontend";
    this.endpoint = body.endpoint || endpoint;
    this.timestamp = body.timestamp || new Date().toISOString();
    this.http_status = httpStatus;
  }
}

export const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8001").replace(/\/$/, "");
const traceListeners = new Set<(trace: TraceRecord) => void>();

export function emitTrace(trace: TraceRecord) {
  traceListeners.forEach((listener) => listener(trace));
}

export function useTraceEmitter(listener: (trace: TraceRecord) => void) {
  useEffect(() => {
    traceListeners.add(listener);
    return () => {
      traceListeners.delete(listener);
    };
  }, [listener]);
}

export async function baseRequest<T>(
  path: string,
  init?: RequestInit,
  traceOptions: RequestTraceOptions = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        ...(typeof FormData !== "undefined" && init?.body instanceof FormData
          ? {}
          : { "Content-Type": "application/json" }),
        ...init?.headers,
      },
    });
  } catch {
    const trace: TraceRecord = {
      status: "error",
      error_code: "INTERNAL_ERR",
      message: "The API could not be reached.",
      layer: "frontend",
      endpoint: path,
      timestamp: new Date().toISOString(),
    };
    emitTrace(trace);
    throw new ApiError(trace, path);
  }

  const body = await response.json().catch(() => ({})) as Partial<ApiErrorBody>;
  if (!response.ok) {
    if (
      response.status === 401 &&
      typeof window !== "undefined" &&
      window.location.pathname !== "/login"
    ) {
      window.location.replace("/login");
    }
    const error = new ApiError(body, path, response.status);
    emitTrace({
      status: "error",
      error_code: error.error_code,
      message: error.message,
      layer: error.layer,
      endpoint: error.endpoint,
      timestamp: error.timestamp,
      http_status: response.status,
    });
    throw error;
  }

  if (traceOptions.successMessage) {
    emitTrace({
      status: "success",
      error_code: "OK",
      message: traceOptions.successMessage,
      layer: "backend",
      endpoint: path,
      timestamp: new Date().toISOString(),
      http_status: response.status,
    });
  }
  return body as T;
}
