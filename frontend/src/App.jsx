import React, { useEffect, useState } from 'react';
import { LayoutDashboard, Users, GraduationCap, MessageSquare, Wallet, CalendarCheck, BookOpen, Bell, Settings, Search, Plus, Send, Menu, Globe, School, Sparkles, CheckCircle2 } from 'lucide-react';

const API = import.meta.env.VITE_API_URL ?? '';
const attendanceStatuses = ['present', 'absent', 'late', 'excused'];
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
  const [schoolClasses, setSchoolClasses] = useState([]);
  const [attendanceClassesToken, setAttendanceClassesToken] = useState('');
  const [selectedClassId, setSelectedClassId] = useState('');
  const [attendanceDate, setAttendanceDate] = useState(() => {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  });
  const [attendanceRows, setAttendanceRows] = useState([]);
  const [myAttendance, setMyAttendance] = useState([]);
  const [attendanceBusy, setAttendanceBusy] = useState(false);
  const [attendanceError, setAttendanceError] = useState('');
  const [attendanceNotice, setAttendanceNotice] = useState('');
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
  useEffect(() => {
    if (!token || active !== 'Attendance' || !me?.role) return undefined;
    let cancelled = false;
    setAttendanceBusy(true);
    setAttendanceError('');
    setAttendanceNotice('');
    async function loadAttendance() {
      try {
        if (['school_admin', 'principal', 'teacher'].includes(me.role)) {
          let classes = schoolClasses;
          if (attendanceClassesToken !== token) {
            classes = await request('/api/v1/classes');
            if (cancelled) return;
            setSchoolClasses(classes);
            setAttendanceClassesToken(token);
          }
          const classId = classes.some(item => item.id === selectedClassId)
            ? selectedClassId
            : classes[0]?.id;
          if (!classId) {
            setAttendanceRows([]);
            return;
          }
          if (selectedClassId !== classId) setSelectedClassId(classId);
          const result = await request(
            `/api/v1/attendance/classes/${classId}?attendance_date=${encodeURIComponent(attendanceDate)}`
          );
          if (!cancelled) setAttendanceRows(result.students);
        } else {
          const result = await request(
            `/api/v1/attendance/my?month=${encodeURIComponent(attendanceDate.slice(0, 7))}`
          );
          if (!cancelled) setMyAttendance(result.students);
        }
      } catch (error) {
        if (!cancelled) setAttendanceError(error.message);
      } finally {
        if (!cancelled) setAttendanceBusy(false);
      }
    }
    loadAttendance();
    return () => { cancelled = true; };
  }, [token, active, me?.role, schoolClasses, attendanceClassesToken, selectedClassId, attendanceDate]);

  async function saveAttendance() {
    if (!selectedClassId || !attendanceRows.length) return;
    if (attendanceRows.some(row => !row.status)) {
      setAttendanceError(attendanceText.chooseStatus);
      return;
    }
    setAttendanceBusy(true);
    setAttendanceError('');
    setAttendanceNotice('');
    try {
      await request(`/api/v1/attendance/classes/${selectedClassId}`, {
        method: 'POST',
        body: JSON.stringify({
          attendance_date: attendanceDate,
          records: attendanceRows.map(({student_id, status, note}) => ({student_id, status, note: note || ''})),
        }),
      });
      setAttendanceNotice(attendanceText.saved);
      const result = await request(
        `/api/v1/attendance/classes/${selectedClassId}?attendance_date=${encodeURIComponent(attendanceDate)}`
      );
      setAttendanceRows(result.students);
    } catch (error) {
      setAttendanceError(error.message);
    } finally {
      setAttendanceBusy(false);
    }
  }

  const attendanceText = lang === 'UR' ? {
    title: 'حاضری',
    description: 'کلاس کے طلبہ کی روزانہ حاضری درج کریں۔',
    classLabel: 'کلاس',
    dateLabel: 'تاریخ',
    save: 'حاضری محفوظ کریں',
    saving: 'محفوظ ہو رہی ہے...',
    student: 'طالب علم',
    admission: 'داخلہ نمبر',
    status: 'حاضری',
    note: 'نوٹ',
    present: 'حاضر',
    absent: 'غیر حاضر',
    late: 'تاخیر سے',
    excused: 'معذور',
    choose: 'منتخب کریں',
    chooseStatus: 'ہر طالب علم کے لیے حاضری منتخب کریں۔',
    saved: 'حاضری محفوظ ہو گئی۔',
    noClasses: 'ابھی کوئی کلاس موجود نہیں۔',
    noStudents: 'اس کلاس میں طلبہ منسلک نہیں ہیں۔',
    signIn: 'حاضری دیکھنے کے لیے سائن اِن کریں۔',
    personal: 'ماہانہ حاضری',
    days: 'درج دن',
    rate: 'حاضری کی شرح',
    noRecords: 'اس مہینے کا کوئی ریکارڈ موجود نہیں۔',
    noPermission: 'آپ کو حاضری دیکھنے کی اجازت نہیں ہے۔',
  } : {
    title: 'Attendance',
    description: 'Record daily attendance for a class.',
    classLabel: 'Class',
    dateLabel: 'Date',
    save: 'Save attendance',
    saving: 'Saving...',
    student: 'Student',
    admission: 'Admission no.',
    status: 'Status',
    note: 'Note',
    present: 'Present',
    absent: 'Absent',
    late: 'Late',
    excused: 'Excused',
    choose: 'Choose status',
    chooseStatus: 'Choose an attendance status for every student.',
    saved: 'Attendance saved.',
    noClasses: 'No classes have been created yet.',
    noStudents: 'No students are assigned to this class.',
    signIn: 'Sign in to view attendance.',
    personal: 'Monthly attendance',
    days: 'Days marked',
    rate: 'Attendance rate',
    noRecords: 'No attendance records for this month.',
    noPermission: 'You do not have permission to view attendance.',
  };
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
  const attendanceStaff = ['school_admin', 'principal', 'teacher'].includes(me?.role);
  return <div className={rtl ? 'app rtl' : 'app'}>
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><School size={21}/></div><div><b>Unified School</b><small>Management platform</small></div></div>
      <div className="school-switch"><span className="school-avatar">DS</span><span><b>Demo School</b><small>School workspace</small></span><span className="chevron">⌄</span></div>
      <div className="nav-label">WORKSPACE</div>
      {nav.map(([name,Icon])=><button key={name} className={`nav-item ${active===name?'active':''}`} onClick={()=>setActive(name)}><Icon size={18}/><span>{name==='Attendance'&&rtl?'حاضری':name}</span>{name==='Chatboard'&&<i className="dot"/>}</button>)}
      <div className="nav-label lower">PREFERENCES</div>
      <button className="nav-item"><Settings size={18}/><span>Settings</span></button>
      <div className="sidebar-bottom"><div className="help-card"><Sparkles size={17}/><b>School assistant</b><p>Get insights and help with daily school operations.</p><button onClick={()=>setActive('Chatboard')}>Open assistant</button></div><div className="user-mini"><div className="avatar">SA</div><div><b>{me?.full_name || 'School Admin'}</b><small>{me?.role || 'Preview mode'}</small></div></div></div>
    </aside>
    <main className="main">
      <header className="topbar"><div className="crumb"><Menu size={18}/><span>Workspace</span><b>/</b><strong>{active}</strong></div><div className="top-actions"><button className="icon-btn" onClick={()=>setLang(lang==='EN'?'UR':'EN')}><Globe size={17}/>{lang}</button><button className="icon-btn"><Search size={17}/></button><button className="icon-btn notification"><Bell size={17}/><i/></button>      {token?<button className="login-btn" onClick={()=>{sessionStorage.removeItem('us_token');setToken('');setMe(null)}}>Sign out</button>:<button className="login-btn" onClick={()=>setShowLogin(true)}>Sign in</button>}</div></header>
      <div className="content">
        <div className="welcome-row"><div><div className="eyebrow">THURSDAY, SCHOOL WORKSPACE</div><h1>{active==='Overview'?'Good day, School Admin':active==='Attendance'?attendanceText.title:active}</h1><p>{active==='Attendance'?attendanceText.description:'Here’s what’s happening across your school today.'}</p></div>{active!=='Attendance'&&<button className="primary" onClick={()=>active==='Chatboard'?createChat():setActive('Students')}><Plus size={17}/>{active==='Chatboard'?'New conversation':'Quick action'}</button>}</div>
        {active==='Overview'&&<><div className="stats">
          {[['Total students',students.length,'Registered learners',GraduationCap],['Teachers','—','Staff directory',Users],['Attendance today','—','Daily attendance',CalendarCheck],['Fee collection','—','Finance overview',Wallet]].map(([label,value,sub,Icon])=><div className="stat-card" key={label}><div className="stat-top"><span>{label}</span><span className="stat-icon"><Icon size={18}/></span></div><strong>{value}</strong><small>{sub}</small></div>)}
        </div><div className="grid-main"><section className="panel"><div className="panel-head"><div><h3>Recent students</h3><p>Latest student records in your workspace</p></div><button className="text-btn" onClick={()=>setActive('Students')}>View all</button></div>{students.length?students.slice(0,5).map(s=><div className="student-row" key={s.id}><div className="avatar student">{s.full_name.slice(0,1)}</div><div className="grow"><b>{s.full_name}</b><small>{s.admission_number} · {s.class_name||'Unassigned'}</small></div><span className="status">Active</span></div>):<div className="empty"><GraduationCap size={30}/><b>No student records yet</b><span>Connect your account and add students through the API.</span></div>}</section><section className="panel assistant-panel"><div className="assistant-icon"><Sparkles size={20}/></div><h3>School Assistant</h3><p>Your AI-powered school workspace is ready for future automation.</p><div className="suggestion">“Show me today's attendance summary”</div><div className="suggestion">“Draft an announcement for parents”</div><button className="outline-btn" onClick={()=>setActive('Chatboard')}>Explore chatboard <MessageSquare size={15}/></button></section></div></>}
        {active==='Students'&&<section className="panel"><div className="panel-head"><div><h3>Students</h3><p>Student records for your school</p></div><span className="count">{students.length} records</span></div>{students.map(s=><div className="student-row" key={s.id}><div className="avatar student">{s.full_name.slice(0,1)}</div><div className="grow"><b>{s.full_name}</b><small>{s.admission_number} · {s.class_name}</small></div><span className="status">Active</span></div>)}{!students.length&&<div className="empty">No students loaded. Sign in with an initialized school account.</div>}</section>}
        {active==='Attendance'&&<section className="panel attendance-panel">
          {!token?<div className="empty"><CalendarCheck size={30}/><b>{attendanceText.signIn}</b><button className="primary" onClick={()=>setShowLogin(true)}>Sign in</button></div>:
            attendanceStaff?<><div className="attendance-controls">
              <label>{attendanceText.classLabel}<select value={selectedClassId} onChange={event=>setSelectedClassId(event.target.value)} disabled={!schoolClasses.length}><option value="">{attendanceText.classLabel}</option>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}</select></label>
              <label>{attendanceText.dateLabel}<input type="date" value={attendanceDate} onChange={event=>setAttendanceDate(event.target.value)}/></label>
            </div>
            {attendanceError&&<div className="attendance-alert error">{attendanceError}</div>}
            {attendanceNotice&&<div className="attendance-alert success">{attendanceNotice}</div>}
            {schoolClasses.length===0&&!attendanceBusy?<div className="empty">{attendanceText.noClasses}</div>:
              attendanceRows.length===0&&!attendanceBusy?<div className="empty">{attendanceText.noStudents}</div>:
                <><div className="attendance-table-wrap"><table className="attendance-table"><thead><tr><th>{attendanceText.student}</th><th>{attendanceText.admission}</th><th>{attendanceText.status}</th><th>{attendanceText.note}</th></tr></thead><tbody>
                  {attendanceRows.map(row=><tr key={row.student_id}><td>{row.full_name}</td><td>{row.admission_number}</td><td><select value={row.status||''} onChange={event=>setAttendanceRows(current=>current.map(item=>item.student_id===row.student_id?{...item,status:event.target.value}:item))}><option value="">{attendanceText.choose}</option>{attendanceStatuses.map(status=><option key={status} value={status}>{attendanceText[status]}</option>)}</select></td><td><input maxLength="500" value={row.note||''} aria-label={`${attendanceText.note}: ${row.full_name}`} onChange={event=>setAttendanceRows(current=>current.map(item=>item.student_id===row.student_id?{...item,note:event.target.value}:item))}/></td></tr>)}
                </tbody></table></div><div className="attendance-actions"><span>{attendanceBusy?'':`${attendanceRows.length} ${attendanceText.student.toLowerCase()}${attendanceRows.length===1?'':'s'}`}</span><button className="primary" onClick={saveAttendance} disabled={attendanceBusy||!attendanceRows.length}>{attendanceBusy?attendanceText.saving:attendanceText.save}</button></div></>}
            </>:['parent','student'].includes(me?.role)?<><div className="attendance-controls personal-controls"><label>{attendanceText.dateLabel}<input type="month" value={attendanceDate.slice(0,7)} onChange={event=>setAttendanceDate(`${event.target.value}-01`)}/></label></div>
              {attendanceError&&<div className="attendance-alert error">{attendanceError}</div>}
              {myAttendance.length===0&&!attendanceBusy?<div className="empty">{attendanceText.noRecords}</div>:<div className="family-attendance">{myAttendance.map(item=><article className="family-attendance-card" key={item.student_id}><div className="panel-head"><div><h3>{item.full_name}</h3><p>{attendanceText.personal} · {item.summary.month}</p></div><span className="attendance-rate">{item.summary.attendance_rate}%</span></div><div className="attendance-summary"><span>{attendanceText.days}: <b>{item.summary.total_days}</b></span><span>{attendanceText.rate}: <b>{item.summary.attendance_rate}%</b></span></div>{item.records.length?<div className="history-list">{item.records.map(record=><div className="history-row" key={record.id}><time>{record.attendance_date}</time><b className={`status-pill ${record.status}`}>{attendanceText[record.status]||record.status}</b>{record.note&&<span>{record.note}</span>}</div>)}</div>:<div className="empty small">{attendanceText.noRecords}</div>}</article>)}</div>}
            </>:<div className="empty">{attendanceText.noPermission}</div>}
        </section>}
        {active==='Chatboard'&&<div className="chat-layout"><section className="panel chat-list"><div className="panel-head"><div><h3>Chatboard</h3><p>School conversations</p></div><button className="round-add" onClick={createChat}><Plus size={17}/></button></div>{chats.map(c=><button className={`chat-choice ${selectedChat?.id===c.id?'chosen':''}`} onClick={()=>loadMessages(c)} key={c.id}><div className="chat-avatar">{c.title.slice(0,1)}</div><div><b>{c.title}</b><small>{c.kind} conversation</small></div></button>)}{!chats.length&&<div className="empty small">Sign in to create a conversation.</div>}</section><section className="panel chat-window">{selectedChat?<><div className="chat-head"><div className="chat-avatar">{selectedChat.title.slice(0,1)}</div><div><b>{selectedChat.title}</b><small>School workspace conversation</small></div></div><div className="messages">{messages.map(m=><div className="message" key={m.id}><p>{m.content}</p><small>{new Date(m.created_at).toLocaleString()}</small></div>)}{!messages.length&&<div className="empty">Start the conversation.</div>}</div><form className="composer" onSubmit={sendMessage}><input value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Write a message..." /><button className="primary"><Send size={17}/></button></form></>:<div className="empty"><MessageSquare size={30}/><b>Select a conversation</b><span>Or create a new school conversation.</span></div>}</section></div>}
        {!['Overview','Students','Chatboard','Attendance'].includes(active)&&<section className="panel coming"><div className="assistant-icon"><CheckCircle2/></div><h3>{active} module foundation</h3><p>This module is included in the product architecture and will be implemented in the next development phase.</p></section>}
        <footer>© 2026 Unified School · School management, connected.</footer>
      </div>
    </main>
    {showLogin&&<div className="modal-backdrop"><form className="modal" onSubmit={login}><button type="button" className="modal-close" onClick={()=>setShowLogin(false)}>×</button><div className="brand-icon"><School/></div><h2>Welcome back</h2><p>Sign in to your school workspace.</p><label>Email</label><input type="email" required value={email} onChange={e=>setEmail(e.target.value)}/><label>Password</label><input type="password" required value={password} onChange={e=>setPassword(e.target.value)}/><button className="primary full">Sign in</button><small>First-time setup: register an administrator using the backend API documentation.</small></form></div>}
  </div>;
}
