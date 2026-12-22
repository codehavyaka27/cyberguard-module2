export function formatCurrency(value:number,currency='INR') { return new Intl.NumberFormat('en-IN',{style:'currency',currency,maximumFractionDigits:2}).format(value||0); }
export function formatDate(value?:string|null) { if(!value)return '—'; const d=new Date(value); return Number.isNaN(d.getTime())?'—':d.toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'}); }
export function formatDateShort(value?:string|null) { if(!value)return '—'; const d=new Date(value); return Number.isNaN(d.getTime())?'—':d.toLocaleDateString('en-IN',{day:'2-digit',month:'short',year:'numeric'}); }
export function titleCase(value?:string|null) { return (value||'—').replaceAll('_',' ').toLowerCase().replace(/\b\w/g,c=>c.toUpperCase()); }
export function formatBytes(bytes:number) { if(bytes<1024)return `${bytes} B`; if(bytes<1048576)return `${(bytes/1024).toFixed(1)} KB`; return `${(bytes/1048576).toFixed(1)} MB`; }
export function initials(value:string) { return value.split(/\s+/).filter(Boolean).slice(0,2).map(x=>x[0]?.toUpperCase()).join('')||'FS'; }
