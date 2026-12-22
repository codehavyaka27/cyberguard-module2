export type SourceType = 'VICTIM' | 'DATASET';
export interface Transaction {
  id: string; amount: number; currency: string; occurred_at: string; payment_method: string;
  payment_provider?: string | null; reference_type?: string | null; transaction_reference?: string | null;
  sender_identifier?: string | null; recipient_identifier?: string | null; recipient_name?: string | null; notes?: string | null;
}
export interface Evidence { id: string; original_filename: string; content_type: string; size_bytes: number; uploaded_by: string; created_at: string; }
export interface CaseListItem {
  id: string; case_reference: string; source_type: SourceType; title: string; summary: string;
  review_status: string; investigation_status: string; priority: string; risk_score?: number | null;
  created_at: string; updated_at: string; category?: string | null; match_status?: string | null;
  reported_amount?: number | null; transaction_count?: number | null; contact_name?: string | null;
}
export interface VictimComplaint {
  id: string; case_id: string; case_reference: string; title: string; contact_name: string;
  contact_email?: string | null; contact_phone?: string | null; category: string; incident_description: string;
  incident_at: string; status: string; match_status: string; created_at: string; updated_at: string;
  transactions: Transaction[]; status_history: Array<{id:string;status:string;note?:string|null;changed_by:string;changed_by_role:string;changed_at:string}>;
  evidence: Evidence[]; access_token?: string;
}
export interface GraphNode {
  id: string; account_id: string; label: string; dataset_is_fraud?: boolean | null; account_type?: string | null;
  country?: string | null; risk_score: number; risk_level: string; hop: number; is_core: boolean;
}
export interface GraphEdge {
  id: string; transaction_id: string; source: string; target: string; amount: number; currency: string;
  transaction_type: string; simulation_step: number; dataset_is_fraud?: boolean | null; is_core: boolean;
}
export interface MoneyFlowGraph { nodes: GraphNode[]; edges: GraphEdge[]; core_account_ids: string[]; max_hops: number; direction: string; contains_cycle?: boolean; note?: string; }
export interface AccountInfo {
  id: string; account_id: string; customer_reference?: string | null; country?: string | null; account_type?: string | null;
  initial_balance: number; dataset_is_fraud?: boolean | null; incoming_count: number; outgoing_count: number; total_received: number; total_sent: number;
  risk_score: number; risk_level: string; risk_indicators: Array<{type:string;observed_value:string;contribution:number;explanation:string}>;
  related_alert_ids: string[]; data_notice?: string;
  risk_history?: Array<{risk_score:number;risk_level:string;calculation_version:string;calculation_reason?:string|null;calculated_at:string|null}>;
}
export interface CaseDetail extends CaseListItem {
  complaint?: {contact_name:string;contact_email?:string|null;contact_phone?:string|null;category:string;description:string;incident_at:string;transactions:Transaction[]} | null;
  alert?: {external_alert_id:string;alert_type:string;dataset_is_fraud?:boolean|null;transaction_count:number;source:string} | null;
  reported_transactions: Transaction[]; matched_transactions: Array<{match_type:string;confidence:number;reason:string;transaction_id:string;sender_account_id:string;receiver_account_id:string;amount:number;simulation_step:number}>;
  dataset_transactions: Array<{id:string;transaction_id:string;sender_account_id:string;receiver_account_id:string;amount:number;currency:string;transaction_type:string;simulation_step:number;dataset_is_fraud?:boolean|null}>;
  notes: Array<{id:string;body:string;note_type:string;author_label:string;created_at:string}>;
  activities: Array<{id:string;event_type:string;description:string;actor_label:string;created_at:string}>;
  evidence: Evidence[];
}
