export interface ApiResponse<T> {
  ok: boolean;
  data?: T;
  error?: string;
  statusCode?: number;
  isDemo?: boolean;
}

export interface BackendHealthStatus {
  available: boolean;
  demoMode: boolean;
  message: string;
}
