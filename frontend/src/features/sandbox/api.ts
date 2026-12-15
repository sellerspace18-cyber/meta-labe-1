import { baseRequest } from "@/services/api";
import type { SafetyStatus, SandboxAdResult, SandboxStatus } from "./types";

export const sandboxApi = {
  status: () => baseRequest<SandboxStatus>("/api/sandbox/status"),
  safetyStatus: () => baseRequest<SafetyStatus>("/api/status"),
  createAd: () => baseRequest<SandboxAdResult>("/api/sandbox/ads", { method: "POST" }, {
    successMessage: "Paused Sandbox test ad created.",
  }),
};
