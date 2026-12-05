import React, { useEffect, useRef, useState } from 'react';
import { LayoutDashboard, Users, GraduationCap, MessageSquare, Wallet, CalendarCheck, BookOpen, Bell, Settings, Search, Plus, Send, Menu, Globe, School, Sparkles, CheckCircle2, CalendarClock, History } from 'lucide-react';

const API = import.meta.env.VITE_API_URL ?? '';
const attendanceStatuses = ['present', 'absent', 'late', 'excused'];
const staffRoles = ['school_admin', 'principal', 'teacher'];
const reviewerRoles = ['school_admin', 'principal'];
const nav = [
  ['Overview', LayoutDashboard], ['Students', GraduationCap], ['Teachers', Users],
  ['Attendance', CalendarCheck], ['Meetings', CalendarClock], ['Timeline', History],
  ['Homework', BookOpen], ['Finance', Wallet], ['Chatboard', MessageSquare]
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
  const [notifications, setNotifications] = useState({ unread: 0, notifications: [] });
  const [showNotifications, setShowNotifications] = useState(false);
  const [notificationsBusy, setNotificationsBusy] = useState(false);
  const [meetingSlots, setMeetingSlots] = useState([]);
  const [meetingBookings, setMeetingBookings] = useState([]);
  const [linkedStudents, setLinkedStudents] = useState([]);
  const [meetingStudentId, setMeetingStudentId] = useState('');
  const [meetingNote, setMeetingNote] = useState('');
  const [slotStart, setSlotStart] = useState('');
  const [slotEnd, setSlotEnd] = useState('');
  const [meetingsBusy, setMeetingsBusy] = useState(false);
  const [meetingsError, setMeetingsError] = useState('');
  const [meetingsNotice, setMeetingsNotice] = useState('');
  const [timelineStudentId, setTimelineStudentId] = useState('');
  const [timelineEvents, setTimelineEvents] = useState([]);
  const [timelineBusy, setTimelineBusy] = useState(false);
  const [timelineError, setTimelineError] = useState('');
  const [timelineTitle, setTimelineTitle] = useState('');
  const [timelineDescription, setTimelineDescription] = useState('');
  const [timelineVisibility, setTimelineVisibility] = useState('parent_visible');
  const [corrections, setCorrections] = useState([]);
  const [correctionsError, setCorrectionsError] = useState('');
  const [correctionTarget, setCorrectionTarget] = useState(null);
  const [correctionStatus, setCorrectionStatus] = useState('present');
  const [correctionReason, setCorrectionReason] = useState('');
  const [correctionBusy, setCorrectionBusy] = useState(false);
  const loginEmailRef = useRef(null);

  useEffect(() => {
    const isRtl = lang === 'UR';
    document.documentElement.lang = isRtl ? 'ur' : 'en';
    document.documentElement.dir = isRtl ? 'rtl' : 'ltr';
  }, [lang]);

  useEffect(() => {
    if (!showLogin) return undefined;
    loginEmailRef.current?.focus();
    function closeOnEscape(event) {
      if (event.key === 'Escape') setShowLogin(false);
    }
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [showLogin]);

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

  useEffect(() => {
    if (!token || active !== 'Meetings' || !me?.role) return;
    loadMeetings();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Timeline' || !me?.role) return;
    loadTimelineStudents();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Attendance' || !me?.role) return;
    loadCorrections();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token) {
      setNotifications({unread: 0, notifications: []});
      return;
    }
    loadNotifications();
  }, [token]);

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

  async function loadNotifications() {
    if (!token) return;
    setNotificationsBusy(true);
    try { setNotifications(await request('/api/v1/notifications?limit=20')); }
    catch { /* notification refresh is best effort */ }
    finally { setNotificationsBusy(false); }
  }
  function toggleNotifications() {
    const next = !showNotifications;
    setShowNotifications(next);
    if (next) loadNotifications();
  }
  async function markNotificationRead(id) {
    try {
      await request(`/api/v1/notifications/${id}/read`, {method: 'POST'});
      await loadNotifications();
    } catch (error) { alert(error.message); }
  }
  async function markAllNotificationsRead() {
    try {
      await request('/api/v1/notifications/read-all', {method: 'POST'});
      await loadNotifications();
    } catch (error) { alert(error.message); }
  }

  async function loadMeetings() {
    if (!token) return;
    setMeetingsBusy(true);
    setMeetingsError('');
    try {
      setMeetingSlots(await request('/api/v1/meeting-slots'));
      if (me?.role === 'parent') {
        const links = await request('/api/v1/parent-links');
        const verified = links.filter(link => link.verification_status === 'verified');
        setLinkedStudents(verified);
        setMeetingStudentId(current => current || verified[0]?.student_id || '');
      }
      if (['school_admin', 'principal', 'teacher', 'parent'].includes(me?.role)) {
        setMeetingBookings(await request('/api/v1/meeting-bookings'));
      }
    } catch (error) {
      setMeetingsError(error.message);
    } finally {
      setMeetingsBusy(false);
    }
  }
  async function createSlot(event) {
    event.preventDefault();
    if (!slotStart || !slotEnd) return;
    setMeetingsBusy(true);
    setMeetingsError('');
    setMeetingsNotice('');
    try {
      await request('/api/v1/meeting-slots', {
        method: 'POST',
        body: JSON.stringify({
          starts_at: new Date(slotStart).toISOString(),
          ends_at: new Date(slotEnd).toISOString(),
        }),
      });
      setSlotStart('');
      setSlotEnd('');
      setMeetingsNotice('Meeting slot created.');
      await loadMeetings();
    } catch (error) {
      setMeetingsError(error.message);
    } finally {
      setMeetingsBusy(false);
    }
  }
  async function bookSlot(slot) {
    const studentId = meetingStudentId || linkedStudents[0]?.student_id;
    if (!studentId) {
      setMeetingsError('No linked student found for this parent.');
      return;
    }
    setMeetingsBusy(true);
    setMeetingsError('');
    setMeetingsNotice('');
    try {
      await request('/api/v1/meeting-bookings', {
        method: 'POST',
        body: JSON.stringify({slot_id: slot.id, student_id: studentId, parent_note: meetingNote}),
      });
      setMeetingNote('');
      setMeetingsNotice('Meeting requested.');
      await loadMeetings();
    } catch (error) {
      setMeetingsError(error.message);
    } finally {
      setMeetingsBusy(false);
    }
  }
  async function updateBooking(booking, status) {
    setMeetingsBusy(true);
    setMeetingsError('');
    setMeetingsNotice('');
    try {
      await request(`/api/v1/meeting-bookings/${booking.id}/status`, {
        method: 'POST',
        body: JSON.stringify({status}),
      });
      setMeetingsNotice(`Meeting ${status}.`);
      await loadMeetings();
    } catch (error) {
      setMeetingsError(error.message);
    } finally {
      setMeetingsBusy(false);
    }
  }
  async function cancelSlot(slot) {
    if (!confirm('Cancel this meeting slot?')) return;
    setMeetingsBusy(true);
    setMeetingsError('');
    setMeetingsNotice('');
    try {
      await request(`/api/v1/meeting-slots/${slot.id}/cancel`, {method: 'POST'});
      setMeetingsNotice('Meeting slot cancelled.');
      await loadMeetings();
    } catch (error) {
      setMeetingsError(error.message);
    } finally {
      setMeetingsBusy(false);
    }
  }

  async function loadTimeline(studentId) {
    const id = studentId || timelineStudentId;
    if (!id) {
      setTimelineEvents([]);
      return;
    }
    setTimelineBusy(true);
    setTimelineError('');
    try {
      setTimelineEvents(await request(`/api/v1/students/${id}/timeline`));
    } catch (error) {
      setTimelineError(error.message);
    } finally {
      setTimelineBusy(false);
    }
  }
  async function loadTimelineStudents() {
    if (!token || !me?.role) return;
    setTimelineError('');
    try {
      if (staffRoles.includes(me.role)) {
        const list = students.length ? students : await request('/api/v1/students');
        if (!students.length) setStudents(list);
        const id = timelineStudentId || list[0]?.id || '';
        setTimelineStudentId(id);
        if (id) await loadTimeline(id);
      } else if (me.role === 'parent') {
        const links = await request('/api/v1/parent-links');
        const verified = links.filter(link => link.verification_status === 'verified');
        setLinkedStudents(verified);
        const id = timelineStudentId || verified[0]?.student_id || '';
        setTimelineStudentId(id);
        if (id) await loadTimeline(id);
      } else {
        const data = await request('/api/v1/attendance/my');
        const own = data.students || [];
        setLinkedStudents(own.map(item => ({student_id: item.student_id, student_name: item.full_name})));
        const id = timelineStudentId || own[0]?.student_id || '';
        setTimelineStudentId(id);
        if (id) await loadTimeline(id);
      }
    } catch (error) {
      setTimelineError(error.message);
    }
  }
  async function addTimelineEvent(event) {
    event.preventDefault();
    if (!timelineStudentId || !timelineTitle.trim()) return;
    setTimelineBusy(true);
    setTimelineError('');
    try {
      await request(`/api/v1/students/${timelineStudentId}/timeline`, {
        method: 'POST',
        body: JSON.stringify({
          event_type: 'note',
          title: timelineTitle,
          description: timelineDescription,
          visibility: timelineVisibility,
        }),
      });
      setTimelineTitle('');
      setTimelineDescription('');
      await loadTimeline(timelineStudentId);
    } catch (error) {
      setTimelineError(error.message);
    } finally {
      setTimelineBusy(false);
    }
  }

  async function loadCorrections() {
    if (!token || !me?.role) return;
    try { setCorrections(await request('/api/v1/attendance/corrections')); }
    catch (error) { setCorrectionsError(error.message); }
  }
  async function submitCorrection() {
    if (!correctionTarget) return;
    if (!correctionReason.trim()) {
      setCorrectionsError('Please provide a reason for the correction.');
      return;
    }
    setCorrectionBusy(true);
    setCorrectionsError('');
    try {
      await request('/api/v1/attendance/corrections', {
        method: 'POST',
        body: JSON.stringify({
          attendance_record_id: correctionTarget.id,
          requested_status: correctionStatus,
          reason: correctionReason,
        }),
      });
      setCorrectionTarget(null);
      setCorrectionReason('');
      await loadCorrections();
    } catch (error) {
      setCorrectionsError(error.message);
    } finally {
      setCorrectionBusy(false);
    }
  }
  async function reviewCorrection(id, decision) {
    const reviewNote = prompt('Review note (optional)') || '';
    setCorrectionsError('');
    try {
      await request(`/api/v1/attendance/corrections/${id}/review`, {
        method: 'POST',
        body: JSON.stringify({decision, review_note: reviewNote}),
      });
      await loadCorrections();
      if (selectedClassId) {
        const result = await request(
          `/api/v1/attendance/classes/${selectedClassId}?attendance_date=${encodeURIComponent(attendanceDate)}`
        );
        setAttendanceRows(result.students);
      }
    } catch (error) {
      setCorrectionsError(error.message);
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
    <a className="skip-link" href="#main-content">Skip to main content</a>
    <aside className="sidebar" aria-label="Primary navigation">
      <div className="brand"><div className="brand-icon"><School size={21}/></div><div><b>Unified School</b><small>Management platform</small></div></div>
      <div className="school-switch"><span className="school-avatar">DS</span><span><b>Demo School</b><small>School workspace</small></span><span className="chevron">⌄</span></div>
      <div className="nav-label">WORKSPACE</div>
      {nav.map(([name,Icon])=><button key={name} type="button" aria-current={active===name?'page':undefined} className={`nav-item ${active===name?'active':''}`} onClick={()=>setActive(name)}><Icon size={18} aria-hidden="true"/><span>{name==='Attendance'&&rtl?'حاضری':name}</span>{name==='Chatboard'&&<i className="dot"/>}</button>)}
      <div className="nav-label lower">PREFERENCES</div>
      <button type="button" className="nav-item"><Settings size={18} aria-hidden="true"/><span>Settings</span></button>
      <div className="sidebar-bottom"><div className="help-card"><Sparkles size={17}/><b>School assistant</b><p>Get insights and help with daily school operations.</p><button onClick={()=>setActive('Chatboard')}>Open assistant</button></div><div className="user-mini"><div className="avatar">SA</div><div><b>{me?.full_name || 'School Admin'}</b><small>{me?.role || 'Preview mode'}</small></div></div></div>
    </aside>
    <main className="main" id="main-content" tabIndex={-1}>
      <header className="topbar" aria-label="Workspace header"><div className="crumb"><Menu size={18} aria-hidden="true"/><span>Workspace</span><b>/</b><strong>{active}</strong></div><div className="top-actions"><button type="button" className="icon-btn" aria-label={lang==='EN'?'Switch language to Urdu':'Switch language to English'} onClick={()=>setLang(lang==='EN'?'UR':'EN')}><Globe size={17} aria-hidden="true"/>{lang}</button><button type="button" className="icon-btn" aria-label="Search"><Search size={17} aria-hidden="true"/></button><div className="notification-wrap"><button type="button" className="icon-btn notification" aria-label={`Notifications${notifications.unread?`, ${notifications.unread} unread`:''}`} aria-expanded={showNotifications} aria-controls="notification-panel" onClick={toggleNotifications}><Bell size={17} aria-hidden="true"/>{notifications.unread>0&&<i/>}</button>{showNotifications&&<div className="notification-panel" id="notification-panel" role="region" aria-label="Notifications"><div className="notification-head"><b>Notifications</b><button type="button" className="text-btn" onClick={markAllNotificationsRead}>Mark all read</button></div>{notificationsBusy?<div className="empty small">Loading…</div>:notifications.notifications.length?notifications.notifications.map(note=><button type="button" key={note.id} className={`notification-row ${note.read?'read':''}`} onClick={()=>markNotificationRead(note.id)}><b>{note.title}</b><small>{note.body}</small><time>{new Date(note.created_at).toLocaleString()}</time></button>):<div className="empty small">No notifications.</div>}</div>}</div>      {token?<button type="button" className="login-btn" onClick={()=>{sessionStorage.removeItem('us_token');setToken('');setMe(null)}}>Sign out</button>:<button type="button" className="login-btn" onClick={()=>setShowLogin(true)}>Sign in</button>}</div></header>
      <div className="content">
        <div className="welcome-row"><div><div className="eyebrow">THURSDAY, SCHOOL WORKSPACE</div><h1>{active==='Overview'?'Good day, School Admin':active==='Attendance'?attendanceText.title:active}</h1><p>{active==='Attendance'?attendanceText.description:'Here’s what’s happening across your school today.'}</p></div>{active!=='Attendance'&&<button type="button" className="primary" onClick={()=>active==='Chatboard'?createChat():setActive('Students')}><Plus size={17}/>{active==='Chatboard'?'New conversation':'Quick action'}</button>}</div>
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
            {attendanceError&&<div className="attendance-alert error" role="alert">{attendanceError}</div>}
            {attendanceNotice&&<div className="attendance-alert success" role="status">{attendanceNotice}</div>}
            {schoolClasses.length===0&&!attendanceBusy?<div className="empty">{attendanceText.noClasses}</div>:
              attendanceRows.length===0&&!attendanceBusy?<div className="empty">{attendanceText.noStudents}</div>:
                <><div className="attendance-table-wrap"><table className="attendance-table" aria-label={attendanceText.title}><thead><tr><th>{attendanceText.student}</th><th>{attendanceText.admission}</th><th>{attendanceText.status}</th><th>{attendanceText.note}</th></tr></thead><tbody>
                  {attendanceRows.map(row=><tr key={row.student_id}><td>{row.full_name}</td><td>{row.admission_number}</td><td><select value={row.status||''} onChange={event=>setAttendanceRows(current=>current.map(item=>item.student_id===row.student_id?{...item,status:event.target.value}:item))}><option value="">{attendanceText.choose}</option>{attendanceStatuses.map(status=><option key={status} value={status}>{attendanceText[status]}</option>)}</select></td><td><input maxLength="500" value={row.note||''} aria-label={`${attendanceText.note}: ${row.full_name}`} onChange={event=>setAttendanceRows(current=>current.map(item=>item.student_id===row.student_id?{...item,note:event.target.value}:item))}/></td></tr>)}
                </tbody></table></div><div className="attendance-actions"><span>{attendanceBusy?'':`${attendanceRows.length} ${attendanceText.student.toLowerCase()}${attendanceRows.length===1?'':'s'}`}</span><button className="primary" onClick={saveAttendance} disabled={attendanceBusy||!attendanceRows.length}>{attendanceBusy?attendanceText.saving:attendanceText.save}</button></div></>}
            </>:['parent','student'].includes(me?.role)?<><div className="attendance-controls personal-controls"><label>{attendanceText.dateLabel}<input type="month" value={attendanceDate.slice(0,7)} onChange={event=>setAttendanceDate(`${event.target.value}-01`)}/></label></div>
              {attendanceError&&<div className="attendance-alert error" role="alert">{attendanceError}</div>}
              {myAttendance.length===0&&!attendanceBusy?<div className="empty">{attendanceText.noRecords}</div>:<div className="family-attendance">{myAttendance.map(item=><article className="family-attendance-card" key={item.student_id}><div className="panel-head"><div><h3>{item.full_name}</h3><p>{attendanceText.personal} · {item.summary.month}</p></div><span className="attendance-rate">{item.summary.attendance_rate}%</span></div><div className="attendance-summary"><span>{attendanceText.days}: <b>{item.summary.total_days}</b></span><span>{attendanceText.rate}: <b>{item.summary.attendance_rate}%</b></span></div>{item.records.length?<div className="history-list">{item.records.map(record=><div className="history-row" key={record.id}><time>{record.attendance_date}</time><b className={`status-pill ${record.status}`}>{attendanceText[record.status]||record.status}</b>{record.note&&<span>{record.note}</span>}<button className="text-btn" onClick={()=>{setCorrectionTarget(record);setCorrectionStatus(record.status==='present'?'absent':'present');setCorrectionReason('');setCorrectionsError('');}}>Request correction</button></div>)}</div>:<div className="empty small">{attendanceText.noRecords}</div>}</article>)}</div>}
              {correctionTarget&&<div className="correction-form"><div className="panel-head"><div><h3>Request attendance correction</h3><p>{correctionTarget.attendance_date} · {attendanceText[correctionTarget.status]||correctionTarget.status}</p></div><button className="text-btn" onClick={()=>setCorrectionTarget(null)}>Close</button></div>{correctionsError&&<div className="attendance-alert error" role="alert">{correctionsError}</div>}<div className="correction-fields"><label>{attendanceText.status}<select value={correctionStatus} onChange={event=>setCorrectionStatus(event.target.value)}>{attendanceStatuses.map(status=><option key={status} value={status}>{attendanceText[status]}</option>)}</select></label><label>{attendanceText.note}<input maxLength="500" value={correctionReason} onChange={event=>setCorrectionReason(event.target.value)} placeholder="Reason for correction"/></label><button className="primary" onClick={submitCorrection} disabled={correctionBusy}>{correctionBusy?'Submitting...':'Submit request'}</button></div></div>}
            </>:<div className="empty">{attendanceText.noPermission}</div>}
          {token&&<div className="corrections-panel"><div className="panel-head"><div><h3>{reviewerRoles.includes(me?.role)?'Attendance correction requests':'My correction requests'}</h3><p>{reviewerRoles.includes(me?.role)?'Approve or reject pending corrections':'Track the status of your correction requests'}</p></div><span className="count">{corrections.length}</span></div>{correctionsError&&!correctionTarget&&<div className="attendance-alert error" role="alert">{correctionsError}</div>}{corrections.length?<div className="correction-list">{corrections.map(row=><article className="correction-row" key={row.id}><div className="grow"><b>{row.student_name} · {row.attendance_date}</b><small>{row.current_status} → {row.requested_status} · {row.status}{row.reason?` · ${row.reason}`:''}{row.review_note?` · ${row.review_note}`:''}</small></div>{reviewerRoles.includes(me?.role)&&row.status==='pending'&&<div className="correction-actions"><button className="text-btn" onClick={()=>reviewCorrection(row.id,'approved')}>Approve</button><button className="text-btn danger" onClick={()=>reviewCorrection(row.id,'rejected')}>Reject</button></div>}</article>)}</div>:<div className="empty small">No correction requests yet.</div>}</div>}
        </section>}
        {active==='Meetings'&&<section className="panel meetings-panel">
          {!token?<div className="empty"><CalendarClock size={30}/><b>Sign in to manage parent-teacher meetings.</b><button className="primary" onClick={()=>setShowLogin(true)}>Sign in</button></div>:<>
            {meetingsError&&<div className="attendance-alert error" role="alert">{meetingsError}</div>}
            {meetingsNotice&&<div className="attendance-alert success" role="status">{meetingsNotice}</div>}
            {staffRoles.includes(me?.role)&&<form className="meeting-form" onSubmit={createSlot}><label>Start<input type="datetime-local" value={slotStart} onChange={event=>setSlotStart(event.target.value)} required/></label><label>End<input type="datetime-local" value={slotEnd} onChange={event=>setSlotEnd(event.target.value)} required/></label><button className="primary" disabled={meetingsBusy}>Create slot</button></form>}
            <div className="panel-head"><div><h3>Available slots</h3><p>Upcoming parent-teacher meeting slots</p></div><span className="count">{meetingSlots.length} slots</span></div>
            <div className="meeting-grid">{meetingSlots.map(slot=><article className="meeting-card" key={slot.id}><div><b>{new Date(slot.starts_at).toLocaleString()}</b><small>{slot.teacher_name} · {slot.status}</small></div>{me?.role==='parent'?<button className="primary" onClick={()=>bookSlot(slot)} disabled={meetingsBusy||slot.status!=='available'}>Book</button>:<button className="outline-btn" onClick={()=>cancelSlot(slot)} disabled={meetingsBusy||slot.status!=='available'}>Cancel slot</button>}</article>)}{!meetingSlots.length&&<div className="empty small">No meeting slots available.</div>}</div>
            {me?.role==='parent'&&<div className="meeting-booking-form"><label>Student<select value={meetingStudentId} onChange={event=>setMeetingStudentId(event.target.value)}>{linkedStudents.map(link=><option key={link.student_id} value={link.student_id}>{link.student_name}</option>)}</select></label><label>Note<input value={meetingNote} onChange={event=>setMeetingNote(event.target.value)} placeholder="Optional note for the teacher"/></label></div>}
            {['school_admin','principal','teacher','parent'].includes(me?.role)&&<><div className="panel-head"><div><h3>Meeting bookings</h3><p>Requested, confirmed and completed meetings</p></div><span className="count">{meetingBookings.length}</span></div><div className="booking-list">{meetingBookings.map(booking=><article className="booking-row" key={booking.id}><div className="grow"><b>{booking.student_name} · {booking.teacher_name}</b><small>{new Date(booking.starts_at).toLocaleString()} · {booking.status}{booking.parent_note?` · ${booking.parent_note}`:''}</small></div><div className="booking-actions">{staffRoles.includes(me?.role)&&booking.status==='requested'&&<button className="text-btn" onClick={()=>updateBooking(booking,'confirmed')}>Confirm</button>}{staffRoles.includes(me?.role)&&booking.status==='confirmed'&&<button className="text-btn" onClick={()=>updateBooking(booking,'completed')}>Complete</button>}{staffRoles.includes(me?.role)&&booking.status==='confirmed'&&<button className="text-btn" onClick={()=>updateBooking(booking,'no_show')}>No show</button>}{staffRoles.includes(me?.role)&&['requested','confirmed'].includes(booking.status)&&<button className="text-btn" onClick={()=>updateBooking(booking,'rescheduled')}>Reschedule</button>}{['requested','confirmed'].includes(booking.status)&&<button className="text-btn danger" onClick={()=>updateBooking(booking,'cancelled')}>Cancel</button>}</div></article>)}{!meetingBookings.length&&<div className="empty small">No meeting bookings yet.</div>}</div></>}
          </>}
        </section>}
        {active==='Timeline'&&<section className="panel timeline-panel">
          {!token?<div className="empty"><History size={30}/><b>Sign in to view student timelines.</b><button className="primary" onClick={()=>setShowLogin(true)}>Sign in</button></div>:<>
            {timelineError&&<div className="attendance-alert error" role="alert">{timelineError}</div>}
            <div className="timeline-controls">
              {staffRoles.includes(me?.role)?<label>Student<select value={timelineStudentId} onChange={event=>{setTimelineStudentId(event.target.value);loadTimeline(event.target.value);}}>{students.map(student=><option key={student.id} value={student.id}>{student.full_name}</option>)}</select></label>:<label>Student<select value={timelineStudentId} onChange={event=>{setTimelineStudentId(event.target.value);loadTimeline(event.target.value);}}>{linkedStudents.map(link=><option key={link.student_id} value={link.student_id}>{link.student_name}</option>)}{!linkedStudents.length&&<option value="">No linked students</option>}</select></label>}
              <button className="outline-btn" onClick={()=>loadTimeline(timelineStudentId)} disabled={timelineBusy||!timelineStudentId}>Refresh</button>
            </div>
            {staffRoles.includes(me?.role)&&<form className="timeline-form" onSubmit={addTimelineEvent}><label>Title<input value={timelineTitle} onChange={event=>setTimelineTitle(event.target.value)} required/></label><label>Description<input value={timelineDescription} onChange={event=>setTimelineDescription(event.target.value)}/></label><label>Visibility<select value={timelineVisibility} onChange={event=>setTimelineVisibility(event.target.value)}><option value="parent_visible">Parent visible</option><option value="staff_only">Staff only</option></select></label><button className="primary" disabled={timelineBusy||!timelineStudentId}>Add event</button></form>}
            {timelineBusy?<div className="empty small">Loading timeline…</div>:<div className="timeline-list">{timelineEvents.map(event=><article className={`timeline-item ${event.visibility}`} key={event.id}><span className="timeline-dot"/><div><b>{event.title}</b><small>{new Date(event.created_at).toLocaleString()} · {event.event_type} · {event.visibility}</small>{event.description&&<p>{event.description}</p>}</div></article>)}{!timelineEvents.length&&<div className="empty small">No timeline events yet.</div>}</div>}
          </>}
        </section>}
        {active==='Chatboard'&&<div className="chat-layout"><section className="panel chat-list"><div className="panel-head"><div><h3>Chatboard</h3><p>School conversations</p></div><button type="button" className="round-add" aria-label="New conversation" onClick={createChat}><Plus size={17} aria-hidden="true"/></button></div>{chats.map(c=><button className={`chat-choice ${selectedChat?.id===c.id?'chosen':''}`} onClick={()=>loadMessages(c)} key={c.id}><div className="chat-avatar">{c.title.slice(0,1)}</div><div><b>{c.title}</b><small>{c.kind} conversation</small></div></button>)}{!chats.length&&<div className="empty small">Sign in to create a conversation.</div>}</section><section className="panel chat-window">{selectedChat?<><div className="chat-head"><div className="chat-avatar">{selectedChat.title.slice(0,1)}</div><div><b>{selectedChat.title}</b><small>School workspace conversation</small></div></div><div className="messages">{messages.map(m=><div className="message" key={m.id}><p>{m.content}</p><small>{new Date(m.created_at).toLocaleString()}</small></div>)}{!messages.length&&<div className="empty">Start the conversation.</div>}</div><form className="composer" onSubmit={sendMessage}><input value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Write a message..." aria-label="Message"/><button className="primary" type="submit" aria-label="Send message"><Send size={17} aria-hidden="true"/></button></form></>:<div className="empty"><MessageSquare size={30}/><b>Select a conversation</b><span>Or create a new school conversation.</span></div>}</section></div>}
        {!['Overview','Students','Chatboard','Attendance','Meetings','Timeline'].includes(active)&&<section className="panel coming"><div className="assistant-icon"><CheckCircle2/></div><h3>{active} module foundation</h3><p>This module is included in the product architecture and will be implemented in the next development phase.</p></section>}
        <footer>© 2026 Unified School · School management, connected.</footer>
      </div>
    </main>
    {showLogin&&<div className="modal-backdrop" role="presentation" onMouseDown={event=>{if(event.target===event.currentTarget)setShowLogin(false)}}><form className="modal" role="dialog" aria-modal="true" aria-labelledby="login-title" onSubmit={login}><button type="button" className="modal-close" aria-label="Close sign in dialog" onClick={()=>setShowLogin(false)}>×</button><div className="brand-icon" aria-hidden="true"><School/></div><h2 id="login-title">Welcome back</h2><p>Sign in to your school workspace.</p><label htmlFor="login-email">Email</label><input id="login-email" ref={loginEmailRef} type="email" autoComplete="email" required value={email} onChange={e=>setEmail(e.target.value)}/><label htmlFor="login-password">Password</label><input id="login-password" type="password" autoComplete="current-password" required value={password} onChange={e=>setPassword(e.target.value)}/><button className="primary full" type="submit">Sign in</button><small>First-time setup: register an administrator using the backend API documentation.</small></form></div>}
  </div>;
}
