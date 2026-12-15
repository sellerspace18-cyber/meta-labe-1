import { baseRequest } from "@/services/api";
import type { AppInfo } from "./types";

export const infoApi = {
  get: () => baseRequest<AppInfo>("/api/info"),
};
