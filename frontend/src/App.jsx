import React, { useEffect, useState } from 'react';
import { LayoutDashboard, Users, GraduationCap, MessageSquare, Wallet, CalendarCheck, BookOpen, Bell, Settings, Search, Plus, Send, Menu, Globe, School, Sparkles, CheckCircle2 } from 'lucide-react';

const API = import.meta.env.VITE_API_URL ?? '';
const nav = [
  ['Overview', LayoutDashboard], ['Students', GraduationCap], ['Teachers', Users],
  ['Attendance', CalendarCheck], ['Homework', BookOpen], ['Finance', Wallet], ['Chatboard', MessageSquare]
];

export default function App() {
  const [active, setActive] = useState('Overview');
  const [lang, setLang] = useState('EN');
  const [token, setToken] = useState(sessionStorage.getItem('us_token') || '');
  const [me, setMe] = useState(null);
  const [students, setStudents] = useState([]);
  const [chats, setChats] = useState([]);
  const [selectedChat, setSelectedChat] = useState(null);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState('');
  const [showLogin, setShowLogin] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  async function request(path, options={}) {
    const res = await fetch(`${API}${path}`, { ...options, headers: { 'Content-Type':'application/json', ...(token ? {Authorization:`Bearer ${token}`} : {}), ...(options.headers || {}) } });
    if (!res.ok) throw new Error((await res.json().catch(()=>({detail:'Request failed'}))).detail || 'Request failed');
    return res.json();
  }
  async function refresh() {
    if (!token) return;
    try {
      const profile = await request('/api/v1/auth/me');
      setMe(profile);
      setStudents(await request('/api/v1/students'));
      setChats(await request('/api/v1/chat/conversations'));
    }     catch { setToken(''); sessionStorage.removeItem('us_token'); }
  }
  useEffect(() => { refresh(); }, [token]);
  async function login(e) {
    e.preventDefault();
    const body = new URLSearchParams({username:email,password});
    const res = await fetch(`${API}/api/v1/auth/login`, {method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body});
    const data = await res.json();
    if (!res.ok) return alert(data.detail || 'Login failed');
    sessionStorage.setItem('us_token', data.access_token); setToken(data.access_token); setShowLogin(false);
  }
  async function loadMessages(chat) {
    setSelectedChat(chat);
    try { setMessages(await request(`/api/v1/chat/conversations/${chat.id}/messages`)); }
    catch(e) { alert(e.message); }
  }
  async function sendMessage(e) {
    e.preventDefault();
    if (!draft.trim() || !selectedChat) return;
    try {
      await request(`/api/v1/chat/conversations/${selectedChat.id}/messages`, {method:'POST',body:JSON.stringify({content:draft})});
      setDraft(''); await loadMessages(selectedChat);
    } catch(e) { alert(e.message); }
  }
  async function createChat() {
    const title = prompt('Conversation name?');
    if (!title) return;
    try { await request('/api/v1/chat/conversations',{method:'POST',body:JSON.stringify({title,kind:'group'})}); setChats(await request('/api/v1/chat/conversations')); }
    catch(e) { alert(e.message); }
  }
  const rtl = lang === 'UR';
  return <div className={rtl ? 'app rtl' : 'app'}>
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><School size={21}/></div><div><b>Unified School</b><small>Management platform</small></div></div>
      <div className="school-switch"><span className="school-avatar">DS</span><span><b>Demo School</b><small>School workspace</small></span><span className="chevron">⌄</span></div>
      <div className="nav-label">WORKSPACE</div>
      {nav.map(([name,Icon])=><button key={name} className={`nav-item ${active===name?'active':''}`} onClick={()=>setActive(name)}><Icon size={18}/><span>{name}</span>{name==='Chatboard'&&<i className="dot"/>}</button>)}
      <div className="nav-label lower">PREFERENCES</div>
      <button className="nav-item"><Settings size={18}/><span>Settings</span></button>
      <div className="sidebar-bottom"><div className="help-card"><Sparkles size={17}/><b>School assistant</b><p>Get insights and help with daily school operations.</p><button onClick={()=>setActive('Chatboard')}>Open assistant</button></div><div className="user-mini"><div className="avatar">SA</div><div><b>{me?.full_name || 'School Admin'}</b><small>{me?.role || 'Preview mode'}</small></div></div></div>
    </aside>
    <main className="main">
      <header className="topbar"><div className="crumb"><Menu size={18}/><span>Workspace</span><b>/</b><strong>{active}</strong></div><div className="top-actions"><button className="icon-btn" onClick={()=>setLang(lang==='EN'?'UR':'EN')}><Globe size={17}/>{lang}</button><button className="icon-btn"><Search size={17}/></button><button className="icon-btn notification"><Bell size={17}/><i/></button>      {token?<button className="login-btn" onClick={()=>{sessionStorage.removeItem('us_token');setToken('');setMe(null)}}>Sign out</button>:<button className="login-btn" onClick={()=>setShowLogin(true)}>Sign in</button>}</div></header>
      <div className="content">
        <div className="welcome-row"><div><div className="eyebrow">THURSDAY, SCHOOL WORKSPACE</div><h1>{active==='Overview'?'Good day, School Admin':active}</h1><p>Here’s what’s happening across your school today.</p></div><button className="primary" onClick={()=>active==='Chatboard'?createChat():setActive('Students')}><Plus size={17}/>{active==='Chatboard'?'New conversation':'Quick action'}</button></div>
        {active==='Overview'&&<><div className="stats">
          {[['Total students',students.length,'Registered learners',GraduationCap],['Teachers','—','Staff directory',Users],['Attendance today','—','Daily attendance',CalendarCheck],['Fee collection','—','Finance overview',Wallet]].map(([label,value,sub,Icon])=><div className="stat-card" key={label}><div className="stat-top"><span>{label}</span><span className="stat-icon"><Icon size={18}/></span></div><strong>{value}</strong><small>{sub}</small></div>)}
        </div><div className="grid-main"><section className="panel"><div className="panel-head"><div><h3>Recent students</h3><p>Latest student records in your workspace</p></div><button className="text-btn" onClick={()=>setActive('Students')}>View all</button></div>{students.length?students.slice(0,5).map(s=><div className="student-row" key={s.id}><div className="avatar student">{s.full_name.slice(0,1)}</div><div className="grow"><b>{s.full_name}</b><small>{s.admission_number} · {s.class_name||'Unassigned'}</small></div><span className="status">Active</span></div>):<div className="empty"><GraduationCap size={30}/><b>No student records yet</b><span>Connect your account and add students through the API.</span></div>}</section><section className="panel assistant-panel"><div className="assistant-icon"><Sparkles size={20}/></div><h3>School Assistant</h3><p>Your AI-powered school workspace is ready for future automation.</p><div className="suggestion">“Show me today's attendance summary”</div><div className="suggestion">“Draft an announcement for parents”</div><button className="outline-btn" onClick={()=>setActive('Chatboard')}>Explore chatboard <MessageSquare size={15}/></button></section></div></>}
        {active==='Students'&&<section className="panel"><div className="panel-head"><div><h3>Students</h3><p>Student records for your school</p></div><span className="count">{students.length} records</span></div>{students.map(s=><div className="student-row" key={s.id}><div className="avatar student">{s.full_name.slice(0,1)}</div><div className="grow"><b>{s.full_name}</b><small>{s.admission_number} · {s.class_name}</small></div><span className="status">Active</span></div>)}{!students.length&&<div className="empty">No students loaded. Sign in with an initialized school account.</div>}</section>}
        {active==='Chatboard'&&<div className="chat-layout"><section className="panel chat-list"><div className="panel-head"><div><h3>Chatboard</h3><p>School conversations</p></div><button className="round-add" onClick={createChat}><Plus size={17}/></button></div>{chats.map(c=><button className={`chat-choice ${selectedChat?.id===c.id?'chosen':''}`} onClick={()=>loadMessages(c)} key={c.id}><div className="chat-avatar">{c.title.slice(0,1)}</div><div><b>{c.title}</b><small>{c.kind} conversation</small></div></button>)}{!chats.length&&<div className="empty small">Sign in to create a conversation.</div>}</section><section className="panel chat-window">{selectedChat?<><div className="chat-head"><div className="chat-avatar">{selectedChat.title.slice(0,1)}</div><div><b>{selectedChat.title}</b><small>School workspace conversation</small></div></div><div className="messages">{messages.map(m=><div className="message" key={m.id}><p>{m.content}</p><small>{new Date(m.created_at).toLocaleString()}</small></div>)}{!messages.length&&<div className="empty">Start the conversation.</div>}</div><form className="composer" onSubmit={sendMessage}><input value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Write a message..." /><button className="primary"><Send size={17}/></button></form></>:<div className="empty"><MessageSquare size={30}/><b>Select a conversation</b><span>Or create a new school conversation.</span></div>}</section></div>}
        {!['Overview','Students','Chatboard'].includes(active)&&<section className="panel coming"><div className="assistant-icon"><CheckCircle2/></div><h3>{active} module foundation</h3><p>This module is included in the product architecture and will be implemented in the next development phase.</p></section>}
        <footer>© 2026 Unified School · School management, connected.</footer>
      </div>
    </main>
    {showLogin&&<div className="modal-backdrop"><form className="modal" onSubmit={login}><button type="button" className="modal-close" onClick={()=>setShowLogin(false)}>×</button><div className="brand-icon"><School/></div><h2>Welcome back</h2><p>Sign in to your school workspace.</p><label>Email</label><input type="email" required value={email} onChange={e=>setEmail(e.target.value)}/><label>Password</label><input type="password" required value={password} onChange={e=>setPassword(e.target.value)}/><button className="primary full">Sign in</button><small>First-time setup: register an administrator using the backend API documentation.</small></form></div>}
  </div>;
}
