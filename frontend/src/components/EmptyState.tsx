import { FileSearch } from 'lucide-react';
export default function EmptyState({title,description}:{title:string;description:string}){return <div className="empty-state"><FileSearch size={28}/><strong>{title}</strong><span>{description}</span></div>}
