import type { AccountInfo, CaseDetail, CaseListItem, MoneyFlowGraph, VictimComplaint } from '../types';
const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
const STORAGE_KEY = 'fraudshield.victim.caseAccess.v1';
export interface CaseCredential { case_reference: string; access_token: string; complaint_id: string; }
export function getCredentials(): CaseCredential[] {
  try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]') as CaseCredential[]; } catch { return []; }
}
export function rememberCredential(value: CaseCredential) {
  const values = getCredentials().filter(x => x.case_reference !== value.case_reference);
  localStorage.setItem(STORAGE_KEY, JSON.stringify([value, ...values].slice(0, 50)));
}
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  let response: Response;
  try { response = await fetch(`${API_BASE}${path}`, { ...init, headers }); }
  catch { throw new Error(`Cannot reach FraudShield API at ${API_BASE}. Start the backend and retry.`); }
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try { const body = await response.json(); if (typeof body.detail === 'string') message = body.detail; } catch { /* keep fallback */ }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const upload = (path:string, file:File, headers?:Record<string,string>) => {
  const form = new FormData(); form.append('file', file);
  return request(path, {method:'POST', body:form, headers});
};
export const api = {
  health: () => request<{status:string;authentication:string}>('/api/v1/health'),
  createComplaint: (payload:unknown) => request<VictimComplaint & {access_notice:string}>('/api/v1/complaints',{method:'POST',body:JSON.stringify(payload)}),
  victimComplaints: (credentials:Array<Pick<CaseCredential,'case_reference'|'access_token'>>) => credentials.length ? request<VictimComplaint[]>('/api/v1/victim/complaints/lookup',{method:'POST',body:JSON.stringify({credentials})}) : Promise.resolve([] as VictimComplaint[]),
  victimComplaint: (id:string, token:string) => request<VictimComplaint>(`/api/v1/victim/complaints/${id}`,{headers:{'X-Complaint-Access-Token':token}}),
  uploadVictimEvidence: (id:string, token:string, file:File) => upload(`/api/v1/victim/complaints/${id}/evidence`,file,{'X-Complaint-Access-Token':token}),
  victimEvidenceUrl: (id:string, evidenceId:string) => `${API_BASE}/api/v1/victim/complaints/${id}/evidence/${evidenceId}`,
  overview: () => request<any>('/api/v1/investigator/overview'),
  cases: (filters:{source_type?:string;status_filter?:string;q?:string}={}) => {
    const params=new URLSearchParams(); Object.entries(filters).forEach(([k,v])=>{if(v)params.set(k,v)});
    return request<CaseListItem[]>(`/api/v1/investigator/cases${params.size?`?${params}`:''}`);
  },
  caseDetail: (id:string) => request<CaseDetail>(`/api/v1/investigator/cases/${id}`),
  review: (id:string, action:string, note:string) => request<CaseDetail>(`/api/v1/investigator/cases/${id}/review`,{method:'PATCH',body:JSON.stringify({action,note})}),
  updateStatus: (id:string,status:string,note:string) => request<CaseDetail>(`/api/v1/investigator/cases/${id}/status`,{method:'PATCH',body:JSON.stringify({status,note})}),
  addNote: (id:string,body:string) => request(`/api/v1/investigator/cases/${id}/notes`,{method:'POST',body:JSON.stringify({body,note_type:'INVESTIGATION'})}),
  uploadCaseEvidence: (id:string,file:File) => upload(`/api/v1/investigator/cases/${id}/evidence`,file),
  caseEvidenceUrl: (id:string,evidenceId:string) => `${API_BASE}/api/v1/investigator/cases/${id}/evidence/${evidenceId}`,
  graph: (id:string,direction='both',maxHops=3) => request<MoneyFlowGraph>(`/api/v1/investigator/cases/${id}/graph?direction=${direction}&max_hops=${maxHops}`),
  datasetSummary: () => request<any>('/api/v1/investigator/dataset/summary'),
  accounts: (q='') => request<AccountInfo[]>(`/api/v1/investigator/accounts${q?`?q=${encodeURIComponent(q)}`:''}`),
  account: (id:string) => request<AccountInfo & {incoming_transactions:any[];outgoing_transactions:any[]}>(`/api/v1/investigator/accounts/${encodeURIComponent(id)}`),
  recalculateRisk: () => request<any>('/api/v1/investigator/accounts/recalculate-risk',{method:'POST'}),
  askAssistant: (id:string,question:string) => request<{answer:string;mode:string;sources:Array<{source:string;excerpt:string}>;grounded:boolean}>(`/api/v1/investigator/cases/${id}/assistant`,{method:'POST',body:JSON.stringify({question})}),
};
export { API_BASE };
