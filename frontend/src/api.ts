import { supabase } from './supabase';

const API_BASE = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export type AnalysisResult = {
  title: string;
  transcript: string;
  summary: string;
  action_items: string;
  key_decisions: string;
  open_questions: string;
  word_count: number;
  character_count: number;
};

export type AnalysisJob = {
  id: string;
  status: "queued" | "processing" | "completed" | "failed";
  progress: number;
  stage: string;
  error?: string | null;
  result?: AnalysisResult;
  created_at?: string;
  updated_at?: string;
  source_type?: "youtube" | "upload";
  language?: string;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const { data } = await supabase?.auth.getSession() ?? { data: { session: null } };
  const headers = new Headers(init?.headers);
  if (data.session?.access_token) headers.set('Authorization', `Bearer ${data.session.access_token}`);
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      message = body.detail || message;
    } catch { /* use HTTP fallback */ }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

export function createYouTubeAnalysis(url: string, language: string) {
  return request<{id: string; status: string}>("/api/analysis", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({url, language: language.toLowerCase()}),
  });
}

export async function createFileAnalysis(file: File, language: string) {
  const form = new FormData();
  form.append("file", file);
  form.append("language", language.toLowerCase());
  return request<{id: string; status: string}>("/api/analysis/upload", {method: "POST", body: form});
}

export function listAnalyses() {
  return request<{items: AnalysisJob[]}>("/api/analysis");
}

export function getAnalysis(id: string) {
  return request<AnalysisJob>(`/api/analysis/${id}`);
}

export function askAura(id: string, question: string) {
  return request<{answer: string}>(`/api/analysis/${id}/chat`, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({question}),
  });
}

export async function downloadAnalysisPdf(id: string) {
  const { data } = await supabase?.auth.getSession() ?? { data: { session: null } };
  const headers = new Headers();
  if (data.session?.access_token) headers.set("Authorization", `Bearer ${data.session.access_token}`);
  const response = await fetch(`${API_BASE}/api/analysis/${id}/export?format=pdf`, { headers });
  if (!response.ok) {
    let message = `PDF export failed (${response.status})`;
    try { const body = await response.json(); message = body.detail || message; } catch { /* fallback */ }
    throw new Error(message);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `aura-${id}.pdf`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
