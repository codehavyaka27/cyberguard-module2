import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { FolderOpen, KeyRound, Search } from 'lucide-react';
import { api, getCredentials, rememberCredential } from '../services/api';
import type { VictimComplaint } from '../types';
import StatusBadge from '../components/StatusBadge';
import EmptyState from '../components/EmptyState';
import { formatDateShort } from '../utils';

export default function MyComplaints() {
  const navigate = useNavigate();
  const [items, setItems] = useState<VictimComplaint[]>([]);
  const [q, setQ] = useState('');
  const [caseReference, setCaseReference] = useState('');
  const [accessCode, setAccessCode] = useState('');
  const [loading, setLoading] = useState(true);
  const [lookingUp, setLookingUp] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api.victimComplaints(getCredentials())
      .then(setItems)
      .catch((e) => setError(e instanceof Error ? e.message : 'Unable to load complaints.'))
      .finally(() => setLoading(false));
  }, []);

  const filtered = items.filter((x) => `${x.title} ${x.case_reference} ${x.status}`.toLowerCase().includes(q.toLowerCase()));

  const recoverCase = async (event: FormEvent) => {
    event.preventDefault();
    setError('');
    if (!caseReference.trim() || !accessCode.trim()) {
      setError('Enter both the case reference and private access code.');
      return;
    }
    setLookingUp(true);
    try {
      const matches = await api.victimComplaints([{ case_reference: caseReference.trim(), access_token: accessCode.trim() }]);
      if (!matches.length) {
        setError('We could not verify that case reference and access code. Check both values and try again.');
        return;
      }
      const item = matches[0];
      rememberCredential({ case_reference: item.case_reference, access_token: accessCode.trim(), complaint_id: item.id });
      setItems((current) => [item, ...current.filter((x) => x.id !== item.id)]);
      navigate(`/victim/complaints/${item.id}`, { state: { accessToken: accessCode.trim() } });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to retrieve this complaint.');
    } finally {
      setLookingUp(false);
    }
  };

  return <div className="stack">
    <div className="page-heading">
      <div className="eyebrow">VICTIM SERVICES / CASE TRACKING</div>
      <h1>My complaints</h1>
      <p>Review your submitted complaints, check investigation updates or retrieve a case from another device.</p>
    </div>
    <section className="panel panel-pad">
      <div className="section-title"><div><h2>Retrieve an existing complaint</h2><p>Use the case reference and private access code provided after submission.</p></div><KeyRound size={19}/></div>
      <form className="field-grid two" onSubmit={recoverCase}>
        <label>Case reference<input value={caseReference} onChange={(e) => setCaseReference(e.target.value)} placeholder="e.g. FS-2026-AB12CD3" autoComplete="off"/></label>
        <label>Private access code<input value={accessCode} onChange={(e) => setAccessCode(e.target.value)} placeholder="Enter your case access code" autoComplete="off"/></label>
        <div className="submit-row"><span className="privacy-note">Your access code is checked privately and is not stored in readable form on the server.</span><button className="button button-primary" type="submit" disabled={lookingUp}>{lookingUp ? 'Retrieving…' : 'Retrieve complaint'}</button></div>
      </form>
    </section>
    <div className="toolbar">
      <div className="search-input"><Search size={17}/><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by title or case reference"/></div>
      <span className="result-count">{filtered.length} case(s)</span>
    </div>
    {error && <div className="notice notice-danger">{error}</div>}
    {loading ? <div className="panel loading">Loading complaints…</div> : filtered.length === 0 ? <EmptyState title="No complaints linked yet" description="Submit a complaint or retrieve an existing one with its case reference and private access code."/> :
      <div className="case-list">{filtered.map((item) => <Link className="case-row" key={item.id} to={`/victim/complaints/${item.id}`}>
        <div className="case-row-icon"><FolderOpen size={19}/></div>
        <div className="case-row-main"><strong>{item.title}</strong><span>{item.case_reference} · {formatDateShort(item.created_at)}</span><small>{item.transactions.length} transaction(s) · Match: {item.match_status.replaceAll('_', ' ')}</small></div>
        <div className="case-row-end"><StatusBadge value={item.status}/><span>Updated {formatDateShort(item.updated_at)}</span></div>
      </Link>)}</div>}
  </div>;
}
