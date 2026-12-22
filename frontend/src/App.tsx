import { Navigate, Route, Routes } from 'react-router-dom';
import AppLayout from './components/AppLayout';
import VictimDashboard from './pages/VictimDashboard';
import ComplaintForm from './pages/ComplaintForm';
import MyComplaints from './pages/MyComplaints';
import VictimCaseDetail from './pages/VictimCaseDetail';
import InvestigatorDashboard from './pages/InvestigatorDashboard';
import InvestigatorCaseWorkspace from './pages/InvestigatorCaseWorkspace';
import AccountsPage from './pages/AccountsPage';
import AccountDetailPage from './pages/AccountDetailPage';
export default function App(){return <Routes><Route element={<AppLayout/>}>
<Route index element={<Navigate to="/victim" replace/>}/>
<Route path="victim" element={<VictimDashboard/>}/><Route path="victim/report" element={<ComplaintForm/>}/><Route path="victim/complaints" element={<MyComplaints/>}/><Route path="victim/complaints/:id" element={<VictimCaseDetail/>}/>
<Route path="investigator" element={<InvestigatorDashboard/>}/><Route path="investigator/cases/:id" element={<InvestigatorCaseWorkspace/>}/><Route path="investigator/accounts" element={<AccountsPage/>}/><Route path="investigator/accounts/:accountId" element={<AccountDetailPage/>}/>
<Route path="*" element={<Navigate to="/victim" replace/>}/></Route></Routes>}
