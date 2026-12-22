import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, FilePlus2, FileText, ShieldCheck, Clock3 } from 'lucide-react';
import { api, getCredentials } from '../services/api';
import type { VictimComplaint } from '../types';
import StatusBadge from '../components/StatusBadge';
import EmptyState from '../components/EmptyState';
import { formatDate, formatDateShort } from '../utils';
export default function VictimDashboard(){
 const [items,setItems]=useState<VictimComplaint[]>([]);const [loading,setLoading]=useState(true);const [error,setError]=useState('');
 useEffect(()=>{api.victimComplaints(getCredentials()).then(setItems).catch(e=>setError(e.message)).finally(()=>setLoading(false))},[]);
 const active=items.filter(x=>!['CLOSED','REJECTED'].includes(x.status)).length;
 return <div className="stack"><section className="hero hero-victim"><div><div className="eyebrow">VICTIM SUPPORT CENTRE</div><h1>Report it. Track it. Stay informed.</h1><p>Submit suspected digital payment fraud and keep your complaint details, evidence and investigation updates together.</p><div className="hero-actions"><Link className="button button-primary" to="/victim/report"><FilePlus2 size={17}/>Report an incident</Link><Link className="text-link light" to="/victim/complaints">Track an existing complaint <ArrowRight size={15}/></Link></div></div><div className="hero-mark"><ShieldCheck size={94}/><span>SECURE CASE INTAKE</span></div></section>
 <section className="stat-grid"><div className="stat-card"><span>COMPLAINTS TRACKED</span><strong>{loading?'—':items.length}</strong><small>Cases saved in this browser</small></div><div className="stat-card"><span>ACTIVE CASES</span><strong>{loading?'—':active}</strong><small>Not yet closed</small></div><div className="stat-card"><span>NEED YOUR ATTENTION</span><strong>{loading?'—':items.filter(x=>x.status==='INFORMATION_REQUIRED').length}</strong><small>Additional information requested</small></div></section>
 <section className="section-head"><div><div className="eyebrow">RECENT ACTIVITY</div><h2>Your complaints</h2><p>Only complaints with access credentials saved in this browser are shown.</p></div><Link className="button button-secondary" to="/victim/complaints">View all <ArrowRight size={15}/></Link></section>
 {error&&<div className="notice notice-danger">{error}</div>}
 {loading?<div className="panel loading">Loading your complaint records…</div>:items.length===0?<EmptyState title="No complaints linked yet" description="Submit a new complaint or add the case access code you received when you submitted one."/>:<div className="case-list">{items.slice(0,5).map(item=><Link to={`/victim/complaints/${item.id}`} className="case-row" key={item.id}><div className="case-row-icon"><FileText size={19}/></div><div className="case-row-main"><strong>{item.title}</strong><span>{item.case_reference} · Submitted {formatDateShort(item.created_at)}</span><small>{item.category} · {item.transactions.length} reported transaction(s)</small></div><div className="case-row-end"><StatusBadge value={item.status}/><span>{formatDate(item.updated_at)}</span></div><ArrowRight className="row-arrow" size={17}/></Link>)}</div>}
 <div className="notice notice-info"><Clock3 size={18}/><div><strong>Keep your case access code safe</strong><span>Until victim login is introduced, the private access code is needed to reopen your complaint from another browser or device.</span></div></div>
 </div>
}
