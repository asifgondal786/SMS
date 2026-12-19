import React, { useEffect, useRef, useState } from 'react';
import { LayoutDashboard, Users, GraduationCap, MessageSquare, Wallet, CalendarCheck, BookOpen, Bell, Settings, Search, Plus, Send, Menu, Globe, School, Sparkles, CheckCircle2, CalendarClock, History, ClipboardList, Megaphone, Building2, UserCheck, UserCog, AlertTriangle, Lightbulb, ScrollText, KeyRound, ShieldCheck, Star, Bot, CreditCard, Landmark, BarChart3 } from 'lucide-react';
import { STORAGE_KEY, localeOf, translate } from './i18n';
import QrCode from './QrCode';

const API = import.meta.env.VITE_API_URL ?? '';
// Realtime chat is opt-in: Vercel's serverless functions cannot host a
// long-lived WebSocket, so deployments without a dedicated realtime origin keep
// using REST polling. Set VITE_WS_URL to the self-hosted API origin to enable it.
const WS = import.meta.env.VITE_WS_URL ?? '';
const attendanceStatuses = ['present', 'absent', 'late', 'excused'];
const staffRoles = ['school_admin', 'principal', 'teacher'];
const reviewerRoles = ['school_admin', 'principal'];
const financeRoles = ['school_admin', 'principal', 'accountant'];
const structureAdminRoles = ['school_admin', 'principal'];
const structureViewRoles = ['school_admin', 'principal', 'teacher'];
const complaintTransitions = {
  submitted: ['under_review', 'assigned', 'rejected'],
  under_review: ['assigned', 'action_taken', 'resolved', 'rejected'],
  assigned: ['under_review', 'action_taken', 'resolved'],
  action_taken: ['resolved', 'reopened'],
  resolved: ['reopened'],
  reopened: ['under_review', 'assigned', 'resolved'],
  rejected: [],
};
const suggestionStatuses = ['under_review', 'planned', 'in_progress', 'implemented', 'declined'];
const manageableRoles = ['teacher', 'parent', 'student', 'accountant', 'receptionist'];
const ssoErrorMessages = {
  provider_error: 'The identity provider cancelled or rejected the sign-in.',
  invalid_request: 'The single sign-on response was incomplete.',
  invalid_state: 'The single sign-on request expired or was already used. Please try again.',
  school_unavailable: 'This school is not available.',
  sso_disabled: 'Single sign-on is not enabled for this school.',
  domain_not_allowed: 'This email domain is not allowed for school single sign-on.',
  not_provisioned: 'No account exists for this email. Contact your school administrator.',
  membership_inactive: 'Your school membership is not active.',
  user_inactive: 'Your account is inactive.',
  email_unverified: 'The identity provider has not verified this email address.',
  missing_email: 'The identity provider did not share an email address.',
  invalid_nonce: 'The sign-in response could not be verified. Please try again.',
  invalid_id_token: 'The sign-in response could not be verified.',
  discovery_failed: 'The identity provider could not be reached.',
  token_exchange_failed: 'The identity provider could not complete the sign-in.',
  sso_error: 'Single sign-on failed. Please try again or contact your school administrator.',
};
const ACCESS_BLOCKED_MESSAGE = 'Your access has been suspended or blocked. Contact your school administrator.';
function blockedAccessMessage(detail) {
  if (!detail || detail === 'No active school membership') return ACCESS_BLOCKED_MESSAGE;
  return detail;
}
const nav = [
  ['Overview', LayoutDashboard], ['Students', GraduationCap], ['Academics', Building2],
  ['Guardians', UserCheck], ['Teachers', Users], ['Users', UserCog],
  ['Audit Log', ScrollText], ['Delegations', KeyRound], ['Roles', ShieldCheck], ['Attendance', CalendarCheck],
  ['Meetings', CalendarClock], ['Timeline', History], ['AI Reports', Sparkles],
  ['Homework', BookOpen], ['Exams', ClipboardList], ['Announcements', Megaphone],
  ['Complaints', AlertTriangle], ['Suggestions', Lightbulb],
  ['Feedback', Star],
  ['Assistant', Bot],
  ['Billing', CreditCard], ['Analytics', BarChart3], ['Platform', Landmark],
  ['Finance', Wallet], ['Chatboard', MessageSquare]
];
const allRoles = ['school_admin', 'principal', 'teacher', 'parent', 'student', 'accountant', 'receptionist'];
const navRoles = {
  Overview: allRoles,
  Students: allRoles,
  Academics: ['school_admin', 'principal', 'teacher'],
  Guardians: ['school_admin', 'principal'],
  Teachers: ['school_admin', 'principal'],
  Users: ['school_admin'],
  'Audit Log': ['school_admin'],
  Delegations: ['school_admin'],
  Roles: ['school_admin'],
  Attendance: ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  Meetings: ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  Timeline: ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  'AI Reports': ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  Homework: ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  Exams: ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  Announcements: allRoles,
  Complaints: ['school_admin', 'principal', 'teacher', 'parent'],
  Suggestions: ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  Feedback: ['school_admin', 'principal', 'teacher', 'parent', 'student'],
  Assistant: ['school_admin', 'principal', 'teacher'],
  Billing: ['school_admin', 'principal', 'accountant'],
  Analytics: ['school_admin', 'principal', 'accountant'],
  Platform: allRoles,
  Finance: ['school_admin', 'principal', 'accountant'],
  Chatboard: allRoles
};
const dashboardCardMeta = {
  students_total: { label: 'Students', hint: 'Active student records', Icon: GraduationCap, link: 'Students' },
  teachers_total: { label: 'Teachers', hint: 'Active teacher accounts', Icon: Users, link: 'Teachers' },
  attendance_rate: { label: 'Attendance today', hint: 'Attendance marked today', Icon: CalendarCheck, link: 'Attendance', percent: true },
  fees_collected: { label: 'Fees collected', hint: 'Collected against invoiced fees', Icon: Wallet, link: 'Finance', money: true },
  fees_outstanding: { label: 'Outstanding fees', hint: 'Unpaid and partial invoices', Icon: Wallet, link: 'Finance', money: true },
  open_complaints: { label: 'Open complaints', hint: 'Complaints awaiting resolution', Icon: AlertTriangle, link: 'Complaints' },
  unread_notifications: { label: 'Unread notifications', hint: 'Notifications waiting for you', Icon: Bell },
  assigned_classes: { label: 'My classes', hint: 'Classes assigned to you', Icon: Building2, link: 'Academics' },
  homework_total: { label: 'Homework', hint: 'Homework assigned in your classes', Icon: BookOpen, link: 'Homework' },
  pending_corrections: { label: 'Pending corrections', hint: 'Attendance corrections awaiting review', Icon: CalendarCheck, link: 'Attendance' },
  children_total: { label: 'My children', hint: 'Verified linked children', Icon: UserCheck, link: 'Students' },
  homework_due: { label: 'Homework due', hint: 'Homework still to submit', Icon: BookOpen, link: 'Homework' },
  upcoming_exams: { label: 'Upcoming exams', hint: 'Scheduled exams for your class', Icon: ClipboardList, link: 'Exams' },
  invoices_total: { label: 'Total invoices', hint: 'Active invoices in the school', Icon: Wallet, link: 'Finance' },
  overdue_invoices: { label: 'Overdue invoices', hint: 'Invoices past their due date', Icon: AlertTriangle, link: 'Finance' },
  available_slots: { label: 'Available slots', hint: 'Open meeting slots', Icon: CalendarClock, link: 'Meetings' }
};
const dashboardPanelMeta = {
  students: { title: 'Recent students', link: 'Students' },
  children: { title: 'My children', link: 'Students' },
  classes: { title: 'My classes', link: 'Academics' },
  complaints: { title: 'Open complaints', link: 'Complaints' },
  meetings: { title: 'Upcoming meetings', link: 'Meetings' },
  announcements: { title: 'Latest announcements', link: 'Announcements' },
  invoices: { title: 'Overdue invoices', link: 'Finance' },
  homework: { title: 'Homework due', link: 'Homework' },
  exams: { title: 'Upcoming exams', link: 'Exams' }
};
const quickActionFor = role => {
  if (role === 'teacher') return 'Attendance';
  if (role === 'parent' || role === 'student') return 'Meetings';
  if (role === 'accountant') return 'Finance';
  if (role === 'receptionist') return 'Meetings';
  return 'Students';
};
const splitLines = value => value.split('\n').map(item => item.trim()).filter(Boolean);
const formatBytes = value => !value ? '0 B' : value < 1024 ? `${value} B` : value < 1048576 ? `${(value/1024).toFixed(1)} KB` : `${(value/1048576).toFixed(1)} MB`;
const isoToday = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
};

export default function App() {
  const [active, setActive] = useState('Overview');
  const [lang, setLang] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === 'UR' ? 'UR' : 'EN';
    } catch {
      return 'EN';
    }
  });
  const t = (text, vars) => translate(lang, text, vars);
  const locale = localeOf(lang);
  const tokenRef = useRef(sessionStorage.getItem('us_token') || '');
  const [token, setToken] = useState(tokenRef.current);
  const [me, setMe] = useState(null);
  const [students, setStudents] = useState([]);
  const [dashboard, setDashboard] = useState(null);
  const [dashboardBusy, setDashboardBusy] = useState(false);
  const [dashboardError, setDashboardError] = useState('');
  const [dashboardReload, setDashboardReload] = useState(0);
  const [assistantInfo, setAssistantInfo] = useState(null);
  const [assistantProposals, setAssistantProposals] = useState([]);
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [assistantError, setAssistantError] = useState('');
  const [assistantNotice, setAssistantNotice] = useState('');
  const [assistantAction, setAssistantAction] = useState('announcement_draft');
  const [assistantInstruction, setAssistantInstruction] = useState('');
  const [assistantParams, setAssistantParams] = useState({});
  const [billingSummary, setBillingSummary] = useState(null);
  const [billingPlans, setBillingPlans] = useState([]);
  const [billingInvoices, setBillingInvoices] = useState([]);
  const [billingBusy, setBillingBusy] = useState(false);
  const [billingError, setBillingError] = useState('');
  const [billingNotice, setBillingNotice] = useState('');
  const [analyticsOverview, setAnalyticsOverview] = useState(null);
  const [analyticsBusy, setAnalyticsBusy] = useState(false);
  const [analyticsError, setAnalyticsError] = useState('');
  const [analyticsDays, setAnalyticsDays] = useState(30);
  const [platformTenants, setPlatformTenants] = useState([]);
  const [platformPlans, setPlatformPlans] = useState([]);
  const [platformInvoices, setPlatformInvoices] = useState([]);
  const [platformBusy, setPlatformBusy] = useState(false);
  const [platformError, setPlatformError] = useState('');
  const [platformNotice, setPlatformNotice] = useState('');
  const [platformForm, setPlatformForm] = useState({ tenant_id: '', plan_code: '', status: 'active', note: '' });
  const [platformInvoiceForm, setPlatformInvoiceForm] = useState({ tenant_id: '', amount: '' });
  const [chats, setChats] = useState([]);
  const [selectedChat, setSelectedChat] = useState(null);
  const [chatMembers, setChatMembers] = useState([]);
  const [chatMemberBusy, setChatMemberBusy] = useState(false);
  const [chatMemberError, setChatMemberError] = useState('');
  const [chatMemberChoice, setChatMemberChoice] = useState('');
  const [chatLive, setChatLive] = useState(false);
  const chatSocketRef = useRef(null);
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
  const [authMode, setAuthMode] = useState('login');
  const [authTokenInput, setAuthTokenInput] = useState('');
  const [authNewPassword, setAuthNewPassword] = useState('');
  const [authBusy, setAuthBusy] = useState(false);
  const [authMessage, setAuthMessage] = useState('');
  const [authError, setAuthError] = useState('');
  const [accessBlocked, setAccessBlocked] = useState('');
  const [authDevToken, setAuthDevToken] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [mfaChallenge, setMfaChallenge] = useState('');
  const [mfaCode, setMfaCode] = useState('');
  const [mfaError, setMfaError] = useState('');
  const [mfaAuthSetup, setMfaAuthSetup] = useState(null);
  const [mfaAuthCodes, setMfaAuthCodes] = useState([]);
  const [mfaAuthToken, setMfaAuthToken] = useState('');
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
  const [aiStatus, setAiStatus] = useState({ available: false, provider: 'disabled', model: '', prompt_version: '' });
  const [aiStudents, setAiStudents] = useState([]);
  const [aiStudentId, setAiStudentId] = useState('');
  const [aiReports, setAiReports] = useState([]);
  const [aiBusy, setAiBusy] = useState(false);
  const [aiError, setAiError] = useState('');
  const [aiNotice, setAiNotice] = useState('');
  const [aiEditing, setAiEditing] = useState(null);
  const [aiDraft, setAiDraft] = useState({ summary: '', strengths: '', areas_to_review: '', attendance_trend: '', subject_trends: '', suggested_learning_support: '', evidence_references: '', review_note: '' });
  const [homeworkClassId, setHomeworkClassId] = useState('');
  const [homeworkSubjects, setHomeworkSubjects] = useState([]);
  const [homeworkSubjectId, setHomeworkSubjectId] = useState('');
  const [homeworkTitle, setHomeworkTitle] = useState('');
  const [homeworkDescription, setHomeworkDescription] = useState('');
  const [homeworkDueDate, setHomeworkDueDate] = useState(isoToday);
  const [homeworkList, setHomeworkList] = useState([]);
  const [homeworkBusy, setHomeworkBusy] = useState(false);
  const [homeworkError, setHomeworkError] = useState('');
  const [homeworkNotice, setHomeworkNotice] = useState('');
  const [homeworkStudentId, setHomeworkStudentId] = useState('');
  const [homeworkStudentOptions, setHomeworkStudentOptions] = useState([]);
  const [homeworkSelectedId, setHomeworkSelectedId] = useState('');
  const [homeworkSubmissions, setHomeworkSubmissions] = useState([]);
  const [homeworkSubmitTarget, setHomeworkSubmitTarget] = useState(null);
  const [homeworkSubmitContent, setHomeworkSubmitContent] = useState('');
  const [homeworkGradeTarget, setHomeworkGradeTarget] = useState(null);
  const [homeworkGradeValue, setHomeworkGradeValue] = useState('');
  const [homeworkGradeFeedback, setHomeworkGradeFeedback] = useState('');
  const [examClassId, setExamClassId] = useState('');
  const [examSubjects, setExamSubjects] = useState([]);
  const [examSubjectId, setExamSubjectId] = useState('');
  const [examTitle, setExamTitle] = useState('');
  const [examDate, setExamDate] = useState(isoToday);
  const [examTotalMarks, setExamTotalMarks] = useState(100);
  const [examList, setExamList] = useState([]);
  const [examBusy, setExamBusy] = useState(false);
  const [examError, setExamError] = useState('');
  const [examNotice, setExamNotice] = useState('');
  const [examStudentId, setExamStudentId] = useState('');
  const [examStudentOptions, setExamStudentOptions] = useState([]);
  const [examSelectedId, setExamSelectedId] = useState('');
  const [examRoster, setExamRoster] = useState([]);
  const [examStudentResults, setExamStudentResults] = useState([]);
  const [announcements, setAnnouncements] = useState([]);
  const [announcementTitle, setAnnouncementTitle] = useState('');
  const [announcementBody, setAnnouncementBody] = useState('');
  const [announcementAudience, setAnnouncementAudience] = useState('school');
  const [announcementClassId, setAnnouncementClassId] = useState('');
  const [announcementPriority, setAnnouncementPriority] = useState('normal');
  const [announcementExpires, setAnnouncementExpires] = useState('');
  const [announcementPublishNow, setAnnouncementPublishNow] = useState(true);
  const [announcementBusy, setAnnouncementBusy] = useState(false);
  const [announcementError, setAnnouncementError] = useState('');
  const [announcementNotice, setAnnouncementNotice] = useState('');
  const [deliveryStatus, setDeliveryStatus] = useState(null);
  const [deliveryBusy, setDeliveryBusy] = useState(false);
  const [financeSummary, setFinanceSummary] = useState(null);
  const [financeStructures, setFinanceStructures] = useState([]);
  const [financeClassId, setFinanceClassId] = useState('');
  const [financeStructureTitle, setFinanceStructureTitle] = useState('');
  const [financeStructureAmount, setFinanceStructureAmount] = useState('');
  const [financeStructureFrequency, setFinanceStructureFrequency] = useState('monthly');
  const [financeStructureId, setFinanceStructureId] = useState('');
  const [financePeriod, setFinancePeriod] = useState(() => isoToday().slice(0, 7));
  const [financeDueDate, setFinanceDueDate] = useState(isoToday);
  const [financeInvoices, setFinanceInvoices] = useState([]);
  const [financeStatusFilter, setFinanceStatusFilter] = useState('');
  const [financeBusy, setFinanceBusy] = useState(false);
  const [financeError, setFinanceError] = useState('');
  const [financeNotice, setFinanceNotice] = useState('');
  const [financeStudentId, setFinanceStudentId] = useState('');
  const [financeStudentOptions, setFinanceStudentOptions] = useState([]);
  const [financeMyData, setFinanceMyData] = useState(null);
  const [financePayTarget, setFinancePayTarget] = useState(null);
  const [financePayAmount, setFinancePayAmount] = useState('');
  const [financePayMethod, setFinancePayMethod] = useState('cash');
  const [financePayReference, setFinancePayReference] = useState('');
  const [structureBusy, setStructureBusy] = useState(false);
  const [structureError, setStructureError] = useState('');
  const [structureNotice, setStructureNotice] = useState('');
  const [campuses, setCampuses] = useState([]);
  const [academicSessions, setAcademicSessions] = useState([]);
  const [campusName, setCampusName] = useState('');
  const [campusCode, setCampusCode] = useState('');
  const [campusAddress, setCampusAddress] = useState('');
  const [sessionName, setSessionName] = useState('');
  const [sessionStart, setSessionStart] = useState(() => isoToday().slice(0, 4) + '-04-01');
  const [sessionEnd, setSessionEnd] = useState(() => (Number(isoToday().slice(0, 4)) + 1) + '-03-31');
  const [structureClassName, setStructureClassName] = useState('');
  const [structureClassSection, setStructureClassSection] = useState('A');
  const [structureCampusId, setStructureCampusId] = useState('');
  const [structureSessionId, setStructureSessionId] = useState('');
  const [enrollmentSessionId, setEnrollmentSessionId] = useState('');
  const [enrollmentClassId, setEnrollmentClassId] = useState('');
  const [enrollmentStudentIds, setEnrollmentStudentIds] = useState([]);
  const [enrollments, setEnrollments] = useState([]);
  const [enrollmentFilterSession, setEnrollmentFilterSession] = useState('');
  const [enrollmentFilterClass, setEnrollmentFilterClass] = useState('');
  const [structureMyEnrollments, setStructureMyEnrollments] = useState(null);
  const [structureStudentOptions, setStructureStudentOptions] = useState([]);
  const [structureStudentId, setStructureStudentId] = useState('');
  const [guardianLinks, setGuardianLinks] = useState([]);
  const [guardianParents, setGuardianParents] = useState([]);
  const [guardianParentId, setGuardianParentId] = useState('');
  const [guardianStudentId, setGuardianStudentId] = useState('');
  const [guardianRelationship, setGuardianRelationship] = useState('guardian');
  const [guardianStatusFilter, setGuardianStatusFilter] = useState('');
  const [guardianBusy, setGuardianBusy] = useState(false);
  const [guardianError, setGuardianError] = useState('');
  const [guardianNotice, setGuardianNotice] = useState('');
  const [teacherAssignments, setTeacherAssignments] = useState([]);
  const [teacherUsers, setTeacherUsers] = useState([]);
  const [teacherUserId, setTeacherUserId] = useState('');
  const [teacherClassId, setTeacherClassId] = useState('');
  const [teacherSubjectId, setTeacherSubjectId] = useState('');
  const [teacherSubjectOptions, setTeacherSubjectOptions] = useState([]);
  const [teacherWorkspace, setTeacherWorkspace] = useState(null);
  const [teacherWorkspaceId, setTeacherWorkspaceId] = useState('');
  const [teacherIncludeArchived, setTeacherIncludeArchived] = useState(false);
  const [teacherBusy, setTeacherBusy] = useState(false);
  const [teacherError, setTeacherError] = useState('');
  const [teacherNotice, setTeacherNotice] = useState('');
  const [complaintList, setComplaintList] = useState([]);
  const [complaintFilterStatus, setComplaintFilterStatus] = useState('');
  const [complaintCategory, setComplaintCategory] = useState('transport');
  const [complaintTitle, setComplaintTitle] = useState('');
  const [complaintDescription, setComplaintDescription] = useState('');
  const [complaintPriority, setComplaintPriority] = useState('normal');
  const [complaintConfidential, setComplaintConfidential] = useState(true);
  const [complaintSelected, setComplaintSelected] = useState(null);
  const [complaintAttachments, setComplaintAttachments] = useState([]);
  const [complaintAttachmentLimits, setComplaintAttachmentLimits] = useState(null);
  const [complaintAttachmentFile, setComplaintAttachmentFile] = useState(null);
  const [complaintAttachmentBusy, setComplaintAttachmentBusy] = useState(false);
  const [complaintAttachmentError, setComplaintAttachmentError] = useState('');
  const [attachmentScanInfo, setAttachmentScanInfo] = useState(null);
  const [attachmentScanBusy, setAttachmentScanBusy] = useState('');
  const [complaintNote, setComplaintNote] = useState('');
  const [complaintNoteVisibility, setComplaintNoteVisibility] = useState('internal');
  const [complaintStaff, setComplaintStaff] = useState([]);
  const [complaintAssignee, setComplaintAssignee] = useState('');
  const [complaintReopenReason, setComplaintReopenReason] = useState('');
  const [complaintBusy, setComplaintBusy] = useState(false);
  const [complaintError, setComplaintError] = useState('');
  const [complaintNotice, setComplaintNotice] = useState('');
  const [suggestionList, setSuggestionList] = useState([]);
  const [suggestionCategory, setSuggestionCategory] = useState('facilities');
  const [suggestionTitle, setSuggestionTitle] = useState('');
  const [suggestionDescription, setSuggestionDescription] = useState('');
  const [suggestionAnonymous, setSuggestionAnonymous] = useState(false);
  const [suggestionIncludeUnpublished, setSuggestionIncludeUnpublished] = useState(false);
  const [suggestionModeration, setSuggestionModeration] = useState(null);
  const [suggestionStatus, setSuggestionStatus] = useState('under_review');
  const [suggestionResponse, setSuggestionResponse] = useState('');
  const [suggestionPublished, setSuggestionPublished] = useState(true);
  const [suggestionBusy, setSuggestionBusy] = useState(false);
  const [suggestionError, setSuggestionError] = useState('');
  const [suggestionNotice, setSuggestionNotice] = useState('');
  const [feedbackSurveys, setFeedbackSurveys] = useState([]);
  const [feedbackTitle, setFeedbackTitle] = useState('');
  const [feedbackDescription, setFeedbackDescription] = useState('');
  const [feedbackAnonymous, setFeedbackAnonymous] = useState(true);
  const [feedbackStatus, setFeedbackStatus] = useState('draft');
  const [feedbackSelected, setFeedbackSelected] = useState(null);
  const [feedbackResults, setFeedbackResults] = useState(null);
  const [feedbackRating, setFeedbackRating] = useState('5');
  const [feedbackComment, setFeedbackComment] = useState('');
  const [feedbackBusy, setFeedbackBusy] = useState(false);
  const [feedbackError, setFeedbackError] = useState('');
  const [feedbackNotice, setFeedbackNotice] = useState('');
  const [userList, setUserList] = useState([]);
  const [userFilterRole, setUserFilterRole] = useState('');
  const [userFilterStatus, setUserFilterStatus] = useState('');
  const [userIncludeInactive, setUserIncludeInactive] = useState(true);
  const [userEmail, setUserEmail] = useState('');
  const [userFullName, setUserFullName] = useState('');
  const [userRole, setUserRole] = useState('teacher');
  const [userPassword, setUserPassword] = useState('');
  const [userEdit, setUserEdit] = useState(null);
  const [userImportText, setUserImportText] = useState('');
  const [userImportResults, setUserImportResults] = useState(null);
  const [userBusy, setUserBusy] = useState(false);
  const [userError, setUserError] = useState('');
  const [userNotice, setUserNotice] = useState('');
  const [userMfaResetting, setUserMfaResetting] = useState('');
  const [auditItems, setAuditItems] = useState([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [auditOffset, setAuditOffset] = useState(0);
  const [auditFilterAction, setAuditFilterAction] = useState('');
  const [auditFilterResource, setAuditFilterResource] = useState('');
  const [auditFilterQuery, setAuditFilterQuery] = useState('');
  const [auditFilterFrom, setAuditFilterFrom] = useState('');
  const [auditFilterTo, setAuditFilterTo] = useState('');
  const [auditBusy, setAuditBusy] = useState(false);
  const [auditExporting, setAuditExporting] = useState(false);
  const [auditError, setAuditError] = useState('');
  const [auditNotice, setAuditNotice] = useState('');
  const [delegations, setDelegations] = useState([]);
  const [delegationPermissions, setDelegationPermissions] = useState([]);
  const [delegationUsers, setDelegationUsers] = useState([]);
  const [delegationMine, setDelegationMine] = useState({permissions: [], items: []});
  const [delegationGrantee, setDelegationGrantee] = useState('');
  const [delegationPermission, setDelegationPermission] = useState('parents.create');
  const [delegationExpiry, setDelegationExpiry] = useState('');
  const [delegationReason, setDelegationReason] = useState('');
  const [delegationBusy, setDelegationBusy] = useState(false);
  const [delegationError, setDelegationError] = useState('');
  const [delegationNotice, setDelegationNotice] = useState('');
  const [schoolSettings, setSchoolSettings] = useState(null);
  const [settingsDraft, setSettingsDraft] = useState({
    timezone: 'UTC',
    default_language: 'en',
    attendance_allow_future: false,
    complaint_sla_hours: 48,
    complaint_rejection_enabled: true,
  });
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [settingsError, setSettingsError] = useState('');
  const [settingsNotice, setSettingsNotice] = useState('');
  const [ipPolicy, setIpPolicy] = useState(null);
  const [ipDraft, setIpDraft] = useState({enabled: false, entries: ''});
  const [ipBusy, setIpBusy] = useState(false);
  const [ipError, setIpError] = useState('');
  const [ipNotice, setIpNotice] = useState('');
  const [ssoPolicy, setSsoPolicy] = useState(null);
  const [ssoDraft, setSsoDraft] = useState({enabled: false, provider_label: '', issuer: '', client_id: '', client_secret: '', scopes: 'openid email profile', allowed_domains: '', default_role: 'student', jit_provisioning: false, clear_secret: false});
  const [ssoBusy, setSsoBusy] = useState(false);
  const [ssoError, setSsoError] = useState('');
  const [ssoNotice, setSsoNotice] = useState('');
  const [scimPolicy, setScimPolicy] = useState(null);
  const [scimToken, setScimToken] = useState('');
  const [scimBusy, setScimBusy] = useState(false);
  const [scimError, setScimError] = useState('');
  const [scimNotice, setScimNotice] = useState('');
  const [securityMfaStatus, setSecurityMfaStatus] = useState(null);
  const [securityMfaPolicy, setSecurityMfaPolicy] = useState(null);
  const [securityMfaDraft, setSecurityMfaDraft] = useState({policy: 'optional', trust_idp_mfa: false});
  const [securityMfaPolicyBusy, setSecurityMfaPolicyBusy] = useState(false);
  const [securityMfaPolicyError, setSecurityMfaPolicyError] = useState('');
  const [securityMfaPolicyNotice, setSecurityMfaPolicyNotice] = useState('');
  const [securityMfaBusy, setSecurityMfaBusy] = useState(false);
  const [securityMfaError, setSecurityMfaError] = useState('');
  const [securityMfaNotice, setSecurityMfaNotice] = useState('');
  const [securityMfaSetup, setSecurityMfaSetup] = useState(null);
  const [securityMfaSetupPassword, setSecurityMfaSetupPassword] = useState('');
  const [securityMfaSetupCode, setSecurityMfaSetupCode] = useState('');
  const [securityMfaManagePassword, setSecurityMfaManagePassword] = useState('');
  const [securityMfaManageCode, setSecurityMfaManageCode] = useState('');
  const [securityMfaCodes, setSecurityMfaCodes] = useState([]);
  const [ssoSlug, setSsoSlug] = useState('');
  const [ssoLoginError, setSsoLoginError] = useState('');
  const [roles, setRoles] = useState([]);
  const [rolePermissionCodes, setRolePermissionCodes] = useState([]);
  const [roleEdits, setRoleEdits] = useState({});
  const [roleName, setRoleName] = useState('');
  const [roleCreatePermissions, setRoleCreatePermissions] = useState([]);
  const [roleUserOptions, setRoleUserOptions] = useState([]);
  const [roleAssignmentUser, setRoleAssignmentUser] = useState('');
  const [roleAssignments, setRoleAssignments] = useState([]);
  const [roleAssignRole, setRoleAssignRole] = useState('');
  const [roleBusy, setRoleBusy] = useState(false);
  const [roleError, setRoleError] = useState('');
  const [roleNotice, setRoleNotice] = useState('');
  const loginEmailRef = useRef(null);
  const ssoHandledRef = useRef(false);

  useEffect(() => {
    const isRtl = lang === 'UR';
    document.documentElement.lang = isRtl ? 'ur' : 'en';
    document.documentElement.dir = isRtl ? 'rtl' : 'ltr';
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      // Private-mode storage failures must not break rendering.
    }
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

  function applyToken(nextToken) {
    const value = nextToken || '';
    tokenRef.current = value;
    if (value) sessionStorage.setItem('us_token', value);
    else sessionStorage.removeItem('us_token');
    setToken(value);
  }
  async function request(path, options={}, requestToken=token) {
    const headers = options.body instanceof FormData ? {} : { 'Content-Type':'application/json' };
    const res = await fetch(`${API}${path}`, { ...options, headers: { ...headers, ...(requestToken ? {Authorization:`Bearer ${requestToken}`} : {}), ...(options.headers || {}) } });
    if (!res.ok) {
      const data = await res.json().catch(()=>({detail:'Request failed'}));
      let detail = data.detail || 'Request failed';
      if (typeof detail !== 'string') {
        const flags = detail.safety_flags || data.safety_flags;
        detail = detail.message || JSON.stringify(detail);
        if (flags?.length) detail += ` (${flags.join(', ')})`;
      }
      const error = new Error(detail);
      error.status = res.status;
      error.path = path;
      throw error;
    }
    return res.json();
  }
  async function refresh(activeToken=token) {
    if (!activeToken) return;
    let profile;
    try {
      profile = await request('/api/v1/auth/me', {}, activeToken);
    } catch (error) {
      // Stale responses from an older token must never change session state.
      if (tokenRef.current !== activeToken) return;
      // Only an explicit 401 for the still-current token ends an expired or
      // revoked session. Network/5xx failures leave it intact.
      if (error?.status === 401) {
        applyToken('');
        setMe(null);
        return;
      }
      // An explicit 403 on /auth/me means a suspended/inactive membership or a
      // blocked network. Clear the unusable token and show a clear message
      // instead of leaving a signed-in shell that cannot load data.
      if (error?.status === 403 && error?.path === '/api/v1/auth/me') {
        const message = blockedAccessMessage(error.message);
        applyToken('');
        setMe(null);
        setStudents([]);
        setChats([]);
        setAccessBlocked(message);
        setAuthMode('login');
        setAuthMessage('');
        setSsoLoginError('');
        setAuthError(message);
        setShowLogin(true);
      }
      return;
    }
    if (tokenRef.current !== activeToken) return;
    if (profile.mfa_enrollment_required) {
      // Required-role policy: the existing session cannot call other APIs
      // until MFA is enrolled. Return to sign-in so the fresh login issues a
      // single-use enrolment challenge (never a permanent lockout).
      applyToken('');
      setMe(null);
      setStudents([]);
      setChats([]);
      setAccessBlocked('');
      setMfaError('');
      setAuthMode('login');
      setAuthMessage('');
      setSsoLoginError('');
      setAuthError('Multi-factor authentication enrolment is required by your school. Sign in again to set it up.');
      setShowLogin(true);
      return;
    }
    setMe(profile);
    try {
      const [studentRows, conversationRows] = await Promise.all([
        request('/api/v1/students', {}, activeToken),
        request('/api/v1/chat/conversations', {}, activeToken),
      ]);
      if (tokenRef.current !== activeToken) return;
      setStudents(studentRows);
      setChats(conversationRows);
    } catch {
      // Auxiliary data can fail independently (offline, 5xx, permissions);
      // keep the authenticated session so modules can retry.
    }
  }
  useEffect(() => { tokenRef.current = token; }, [token]);
  useEffect(() => { refresh(token); }, [token]);
  useEffect(() => {
    if (ssoHandledRef.current) return;
    const params = new URLSearchParams(window.location.search);
    const ssoCode = params.get('sso_code');
    const ssoError = params.get('sso_error');
    if (!ssoCode && !ssoError) return;
    // The exchange code is single use, so consume it exactly once even when
    // React StrictMode double-invokes effects in development.
    ssoHandledRef.current = true;
    params.delete('sso_code');
    params.delete('sso_error');
    const rest = params.toString();
    window.history.replaceState({}, '', `${window.location.pathname}${rest ? `?${rest}` : ''}${window.location.hash}`);
    if (ssoError) {
      setSsoLoginError(ssoErrorMessages[ssoError] || ssoErrorMessages.sso_error);
      setAuthMode('login');
      setShowLogin(true);
      return;
    }
    (async () => {
      setAuthBusy(true);
      try {
        const res = await fetch(`${API}/api/v1/auth/sso/exchange`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({code: ssoCode})});
        const data = await res.json().catch(() => ({detail: 'Request failed'}));
        if (!res.ok) throw new Error(data.detail || 'Single sign-on failed');
        if (data.mfa_required) {
          setMfaChallenge(data.mfa_challenge);
          setMfaCode('');
          setMfaError('');
          setAuthMode('mfa');
          setShowLogin(true);
        } else if (data.mfa_enrollment_required) {
          await beginMfaEnrollment(data.mfa_challenge);
        } else {
          applyToken(data.access_token);
          setAccessBlocked('');
          setShowLogin(false);
        }
      } catch (error) {
        setSsoLoginError(error.message);
        setAuthMode('login');
        setShowLogin(true);
      } finally {
        setAuthBusy(false);
      }
    })();
  }, []);
  useEffect(() => {
    if (!token || !me?.role) return;
    if (active !== 'Settings') {
      const allowed = nav
        .filter(([name]) => navRoles[name]?.includes(me.role))
        .filter(([name]) => name !== 'Platform' || me?.is_platform_admin)
        .map(([name]) => name);
      if (!allowed.includes(active)) setActive('Overview');
    }
  }, [me?.role, active]);
  useEffect(() => {
    if (!token || !me?.role || active !== 'Overview') return undefined;
    let cancelled = false;
    setDashboardBusy(true);
    setDashboardError('');
    request('/api/v1/dashboard')
      .then(data => { if (!cancelled) { setDashboard(data); setDashboardBusy(false); } })
      .catch(error => { if (!cancelled) { setDashboard(null); setDashboardError(error.message); setDashboardBusy(false); } });
    return () => { cancelled = true; };
  }, [token, me?.role, active, dashboardReload]);
  useEffect(() => {
    if (!token || !me?.role || active !== 'Assistant') return;
    loadAssistant();
  }, [token, me?.role, active]);
  useEffect(() => {
    if (!token || !me?.role || active !== 'Billing') return;
    loadBilling();
  }, [token, me?.role, active]);
  useEffect(() => {
    if (!token || !me?.role || active !== 'Analytics') return;
    loadAnalytics();
  }, [token, me?.role, active, analyticsDays]);
  useEffect(() => {
    if (!token || !me?.role || active !== 'Platform' || !me.is_platform_admin) return;
    loadPlatform();
  }, [token, me?.role, active, me?.is_platform_admin]);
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
    if (!token || active !== 'AI Reports' || !me?.role) return;
    loadAiStudents();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Homework' || !me?.role) return;
    loadHomework();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Exams' || !me?.role) return;
    loadExams();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Announcements' || !me?.role) return;
    loadAnnouncements();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Finance' || !me?.role) return;
    loadFinance();
  }, [token, active, me?.role, financeStatusFilter]);

  useEffect(() => {
    if (!token || active !== 'Academics' || !me?.role) return;
    loadAcademics();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Guardians' || !me?.role) return;
    loadGuardians();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Teachers' || !me?.role) return;
    loadTeachers();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Complaints' || !me?.role) return;
    loadComplaints();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Suggestions' || !me?.role) return;
    loadSuggestions();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Feedback' || !me?.role) return;
    loadFeedback();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Users' || !me?.role) return;
    loadUsers();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Chatboard' || !me?.role) return;
    loadUsers();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!WS || !token || !selectedChat || !me?.tenant_id) { setChatLive(false); return undefined; }
    let disposed = false;
    let retryTimer = null;
    let socket = null;
    const base = WS.replace(/\/+$/, '');
    const url = `${base}/api/v1/chat/conversations/${encodeURIComponent(selectedChat.id)}/ws?token=${encodeURIComponent(token)}&tenant_id=${encodeURIComponent(me.tenant_id)}`;
    function connect() {
      socket = new WebSocket(url);
      chatSocketRef.current = socket;
      socket.onopen = () => { if (!disposed) setChatLive(true); };
      socket.onmessage = event => {
        if (disposed) return;
        try {
          const payload = JSON.parse(event.data);
          if (payload.type === 'message' && payload.message) {
            setMessages(prev => prev.some(m => m.id === payload.message.id) ? prev : [...prev, payload.message]);
          } else if (payload.type === 'error') {
            setChatMemberError(payload.detail || 'Realtime message failed.');
          }
        } catch { /* ignore malformed frames */ }
      };
      socket.onclose = event => {
        chatSocketRef.current = null;
        if (disposed) return;
        setChatLive(false);
        if (event.code === 4403) setChatMemberError('You no longer have access to this conversation.');
        if (![4401, 4403, 4404, 1000].includes(event.code)) retryTimer = setTimeout(connect, 3000);
      };
      socket.onerror = () => {};
    }
    connect();
    return () => {
      disposed = true;
      if (retryTimer) clearTimeout(retryTimer);
      try { socket?.close(); } catch { /* ignore */ }
      chatSocketRef.current = null;
      setChatLive(false);
    };
  }, [selectedChat?.id, token, me?.tenant_id]);

  useEffect(() => {
    if (!token || active !== 'Chatboard' || !selectedChat) return undefined;
    if (WS && chatLive) return undefined;
    let cancelled = false;
    const tick = async () => {
      try {
        const rows = await request(`/api/v1/chat/conversations/${selectedChat.id}/messages`);
        if (!cancelled) setMessages(rows);
      } catch { /* polling errors stay silent; the next tick retries */ }
    };
    const timer = setInterval(tick, 5000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [token, active, selectedChat?.id, chatLive]);

  useEffect(() => {
    if (!token || active !== 'Audit Log' || !me?.role) return;
    loadAuditLogs();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Delegations' || !me?.role) return;
    loadDelegations();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Settings' || !me?.role) return;
    loadSettings();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Roles' || !me?.role) return;
    loadRoles();
  }, [token, active, me?.role]);

  useEffect(() => {
    if (!token || active !== 'Roles' || me?.role !== 'school_admin' || !roleAssignmentUser) return;
    loadRoleAssignments(roleAssignmentUser);
  }, [token, active, me?.role, roleAssignmentUser]);

  useEffect(() => {
    if (!token || !me?.id) return;
    let alive = true;
    request('/api/v1/settings').then(data => {
      if (!alive) return;
      setSchoolSettings(data);
      try {
        if (!localStorage.getItem(STORAGE_KEY)) {
          setLang(data.default_language === 'ur' ? 'UR' : 'EN');
        }
      } catch {
        setLang(data.default_language === 'ur' ? 'UR' : 'EN');
      }
    }).catch(() => {});
    return () => { alive = false; };
  }, [token, me?.id]);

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

  async function loadAiReports(studentId) {
    const id = studentId || aiStudentId;
    if (!id) {
      setAiReports([]);
      return;
    }
    setAiBusy(true);
    setAiError('');
    try {
      const [status, reports] = await Promise.all([
        request('/api/v1/ai/status'),
        request(`/api/v1/students/${id}/ai-progress-reports`),
      ]);
      setAiStatus(status);
      setAiReports(reports);
    } catch (error) {
      setAiError(error.message);
    } finally {
      setAiBusy(false);
    }
  }
  async function loadAiStudents() {
    if (!token || !me?.role) return;
    setAiError('');
    try {
      let options = [];
      if (staffRoles.includes(me.role)) {
        const list = students.length ? students : await request('/api/v1/students');
        if (!students.length) setStudents(list);
        options = list.map(student => ({id: student.id, name: student.full_name}));
      } else if (me.role === 'parent') {
        const links = await request('/api/v1/parent-links');
        const verified = links.filter(link => link.verification_status === 'verified');
        setLinkedStudents(verified);
        options = verified.map(link => ({id: link.student_id, name: link.student_name}));
      } else {
        const data = await request('/api/v1/attendance/my');
        options = (data.students || []).map(item => ({id: item.student_id, name: item.full_name}));
      }
      setAiStudents(options);
      const id = options.some(item => item.id === aiStudentId) ? aiStudentId : (options[0]?.id || '');
      setAiStudentId(id);
      if (id) await loadAiReports(id);
      else setAiReports([]);
    } catch (error) {
      setAiError(error.message);
    }
  }
  async function generateAiReport() {
    if (!aiStudentId) return;
    setAiBusy(true);
    setAiError('');
    setAiNotice('');
    try {
      await request(`/api/v1/students/${aiStudentId}/ai-progress-reports`, {method: 'POST'});
      setAiNotice('Draft report generated. Review it before publishing to parents.');
      await loadAiReports(aiStudentId);
    } catch (error) {
      setAiError(error.message);
    } finally {
      setAiBusy(false);
    }
  }
  function openAiReview(report) {
    setAiEditing(report.id);
    setAiError('');
    setAiNotice('');
    setAiDraft({
      summary: report.summary || '',
      strengths: (report.strengths || []).join('\n'),
      areas_to_review: (report.areas_to_review || []).join('\n'),
      attendance_trend: report.attendance_trend || '',
      subject_trends: (report.subject_trends || []).join('\n'),
      suggested_learning_support: (report.suggested_learning_support || []).join('\n'),
      evidence_references: (report.evidence_references || []).join('\n'),
      review_note: '',
    });
  }
  async function submitAiReview(decision) {
    if (!aiEditing) return;
    setAiBusy(true);
    setAiError('');
    setAiNotice('');
    const body = {decision, review_note: aiDraft.review_note};
    if (decision === 'approved') {
      body.content = {
        summary: aiDraft.summary,
        strengths: splitLines(aiDraft.strengths),
        areas_to_review: splitLines(aiDraft.areas_to_review),
        attendance_trend: aiDraft.attendance_trend,
        subject_trends: splitLines(aiDraft.subject_trends),
        suggested_learning_support: splitLines(aiDraft.suggested_learning_support),
        evidence_references: splitLines(aiDraft.evidence_references),
      };
    }
    try {
      await request(`/api/v1/ai-progress-reports/${aiEditing}/review`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      setAiNotice(decision === 'approved'
        ? 'Report approved and published to parents.'
        : 'Report rejected and remains hidden from parents.');
      setAiEditing(null);
      await loadAiReports(aiStudentId);
    } catch (error) {
      setAiError(error.message);
    } finally {
      setAiBusy(false);
    }
  }

  async function loadAcademicStudentOptions() {
    if (staffRoles.includes(me?.role)) {
      const list = students.length ? students : await request('/api/v1/students');
      if (!students.length) setStudents(list);
      return list.map(student => ({id: student.id, name: student.full_name, class_id: student.class_id || ''}));
    }
    if (me?.role === 'parent') {
      const links = await request('/api/v1/parent-links');
      const verified = links.filter(link => link.verification_status === 'verified');
      setLinkedStudents(verified);
      return verified.map(link => ({id: link.student_id, name: link.student_name, class_id: ''}));
    }
    const data = await request('/api/v1/attendance/my');
    return (data.students || []).map(item => ({id: item.student_id, name: item.full_name, class_id: ''}));
  }
  async function loadHomework(studentIdOverride) {
    if (!token || !me?.role) return;
    setHomeworkBusy(true);
    setHomeworkError('');
    try {
      const options = await loadAcademicStudentOptions();
      setHomeworkStudentOptions(options);
      if (staffRoles.includes(me.role)) {
        let classes = schoolClasses;
        if (!classes.length) {
          classes = await request('/api/v1/classes');
          setSchoolClasses(classes);
        }
        const classId = classes.some(item => item.id === homeworkClassId) ? homeworkClassId : (classes[0]?.id || '');
        setHomeworkClassId(classId);
        if (!classId) {
          setHomeworkSubjects([]);
          setHomeworkList([]);
          return;
        }
        const [subjects, list] = await Promise.all([
          request(`/api/v1/subjects?class_id=${encodeURIComponent(classId)}`),
          request(`/api/v1/homework?class_id=${encodeURIComponent(classId)}`),
        ]);
        setHomeworkSubjects(subjects);
        setHomeworkSubjectId(current => subjects.some(item => item.id === current) ? current : '');
        setHomeworkList(list);
      } else {
        const id = options.some(item => item.id === (studentIdOverride || homeworkStudentId)) ? (studentIdOverride || homeworkStudentId) : (options[0]?.id || '');
        setHomeworkStudentId(id);
        setHomeworkList(id ? await request(`/api/v1/students/${id}/homework`) : []);
      }
    } catch (error) {
      setHomeworkError(error.message);
    } finally {
      setHomeworkBusy(false);
    }
  }
  async function changeHomeworkClass(classId) {
    setHomeworkClassId(classId);
    setHomeworkSelectedId('');
    setHomeworkSubmissions([]);
    setHomeworkBusy(true);
    setHomeworkError('');
    try {
      const [subjects, list] = await Promise.all([
        request(`/api/v1/subjects?class_id=${encodeURIComponent(classId)}`),
        request(`/api/v1/homework?class_id=${encodeURIComponent(classId)}`),
      ]);
      setHomeworkSubjects(subjects);
      setHomeworkSubjectId('');
      setHomeworkList(list);
    } catch (error) {
      setHomeworkError(error.message);
    } finally {
      setHomeworkBusy(false);
    }
  }
  async function assignHomework(event) {
    event.preventDefault();
    if (!homeworkClassId || !homeworkTitle.trim()) return;
    setHomeworkBusy(true);
    setHomeworkError('');
    setHomeworkNotice('');
    try {
      await request('/api/v1/homework', {method: 'POST', body: JSON.stringify({
        class_id: homeworkClassId,
        subject_id: homeworkSubjectId || null,
        title: homeworkTitle,
        description: homeworkDescription,
        due_date: homeworkDueDate,
      })});
      setHomeworkTitle('');
      setHomeworkDescription('');
      setHomeworkNotice('Homework assigned and parents notified.');
      await changeHomeworkClass(homeworkClassId);
    } catch (error) {
      setHomeworkError(error.message);
    } finally {
      setHomeworkBusy(false);
    }
  }
  async function addSubject() {
    if (!homeworkClassId) return;
    const name = prompt('Subject name?');
    if (!name) return;
    setHomeworkBusy(true);
    setHomeworkError('');
    setHomeworkNotice('');
    try {
      await request('/api/v1/subjects', {method: 'POST', body: JSON.stringify({class_id: homeworkClassId, name, code: ''})});
      setHomeworkNotice('Subject added.');
      await changeHomeworkClass(homeworkClassId);
    } catch (error) {
      setHomeworkError(error.message);
    } finally {
      setHomeworkBusy(false);
    }
  }
  async function selectHomework(homework) {
    setHomeworkSelectedId(homework.id);
    setHomeworkSubmissions([]);
    setHomeworkGradeTarget(null);
    setHomeworkBusy(true);
    setHomeworkError('');
    try {
      setHomeworkSubmissions(await request(`/api/v1/homework/${homework.id}/submissions`));
    } catch (error) {
      setHomeworkError(error.message);
    } finally {
      setHomeworkBusy(false);
    }
  }
  async function gradeHomeworkSubmission(submission) {
    setHomeworkBusy(true);
    setHomeworkError('');
    setHomeworkNotice('');
    try {
      await request(`/api/v1/homework-submissions/${submission.id}/grade`, {method: 'POST', body: JSON.stringify({
        grade: homeworkGradeValue,
        feedback: homeworkGradeFeedback,
      })});
      setHomeworkGradeTarget(null);
      setHomeworkGradeValue('');
      setHomeworkGradeFeedback('');
      setHomeworkNotice('Submission graded.');
      await selectHomework({id: homeworkSelectedId});
    } catch (error) {
      setHomeworkError(error.message);
    } finally {
      setHomeworkBusy(false);
    }
  }
  async function submitHomework(event) {
    event.preventDefault();
    if (!homeworkSubmitTarget || !homeworkStudentId) return;
    setHomeworkBusy(true);
    setHomeworkError('');
    setHomeworkNotice('');
    try {
      await request(`/api/v1/homework/${homeworkSubmitTarget.id}/submissions`, {method: 'POST', body: JSON.stringify({
        student_id: homeworkStudentId,
        content: homeworkSubmitContent,
      })});
      setHomeworkSubmitTarget(null);
      setHomeworkSubmitContent('');
      setHomeworkNotice('Homework submitted.');
      await loadHomework();
    } catch (error) {
      setHomeworkError(error.message);
    } finally {
      setHomeworkBusy(false);
    }
  }
  async function loadExams(studentIdOverride) {
    if (!token || !me?.role) return;
    setExamBusy(true);
    setExamError('');
    try {
      const options = await loadAcademicStudentOptions();
      setExamStudentOptions(options);
      if (staffRoles.includes(me.role)) {
        let classes = schoolClasses;
        if (!classes.length) {
          classes = await request('/api/v1/classes');
          setSchoolClasses(classes);
        }
        const classId = classes.some(item => item.id === examClassId) ? examClassId : (classes[0]?.id || '');
        setExamClassId(classId);
        if (!classId) {
          setExamSubjects([]);
          setExamList([]);
          return;
        }
        const [subjects, list] = await Promise.all([
          request(`/api/v1/subjects?class_id=${encodeURIComponent(classId)}`),
          request(`/api/v1/exams?class_id=${encodeURIComponent(classId)}`),
        ]);
        setExamSubjects(subjects);
        setExamSubjectId(current => subjects.some(item => item.id === current) ? current : '');
        setExamList(list);
      } else {
        const id = options.some(item => item.id === (studentIdOverride || examStudentId)) ? (studentIdOverride || examStudentId) : (options[0]?.id || '');
        setExamStudentId(id);
        setExamStudentResults(id ? await request(`/api/v1/students/${id}/exams`) : []);
      }
    } catch (error) {
      setExamError(error.message);
    } finally {
      setExamBusy(false);
    }
  }
  async function changeExamClass(classId) {
    setExamClassId(classId);
    setExamSelectedId('');
    setExamRoster([]);
    setExamBusy(true);
    setExamError('');
    try {
      const [subjects, list] = await Promise.all([
        request(`/api/v1/subjects?class_id=${encodeURIComponent(classId)}`),
        request(`/api/v1/exams?class_id=${encodeURIComponent(classId)}`),
      ]);
      setExamSubjects(subjects);
      setExamSubjectId('');
      setExamList(list);
    } catch (error) {
      setExamError(error.message);
    } finally {
      setExamBusy(false);
    }
  }
  async function createExam(event) {
    event.preventDefault();
    if (!examClassId || !examTitle.trim()) return;
    setExamBusy(true);
    setExamError('');
    setExamNotice('');
    try {
      await request('/api/v1/exams', {method: 'POST', body: JSON.stringify({
        class_id: examClassId,
        subject_id: examSubjectId || null,
        title: examTitle,
        exam_date: examDate,
        total_marks: Number(examTotalMarks) || 100,
      })});
      setExamTitle('');
      setExamNotice('Exam created.');
      await changeExamClass(examClassId);
    } catch (error) {
      setExamError(error.message);
    } finally {
      setExamBusy(false);
    }
  }
  async function selectExam(exam) {
    setExamSelectedId(exam.id);
    setExamRoster([]);
    setExamBusy(true);
    setExamError('');
    try {
      const results = await request(`/api/v1/exams/${exam.id}/results`);
      let rosterSource = students;
      if (!rosterSource.length) {
        rosterSource = await request('/api/v1/students');
        setStudents(rosterSource);
      }
      const roster = rosterSource
        .filter(student => student.class_id === exam.class_id)
        .map(student => {
          const existing = results.find(row => row.student_id === student.id);
          return {
            student_id: student.id,
            name: student.full_name,
            marks_obtained: existing ? String(existing.marks_obtained) : '',
            grade: existing ? existing.grade : '',
            remarks: existing ? existing.remarks : '',
          };
        });
      setExamRoster(roster);
    } catch (error) {
      setExamError(error.message);
    } finally {
      setExamBusy(false);
    }
  }
  async function saveExamResults() {
    if (!examSelectedId) return;
    const records = examRoster
      .filter(row => row.marks_obtained !== '')
      .map(row => ({
        student_id: row.student_id,
        marks_obtained: Number(row.marks_obtained),
        grade: row.grade,
        remarks: row.remarks,
      }));
    if (!records.length) {
      setExamError('Enter marks for at least one student.');
      return;
    }
    setExamBusy(true);
    setExamError('');
    setExamNotice('');
    try {
      await request(`/api/v1/exams/${examSelectedId}/results`, {method: 'POST', body: JSON.stringify({records})});
      setExamNotice('Exam results saved.');
      const selected = examList.find(item => item.id === examSelectedId);
      if (selected) await selectExam(selected);
    } catch (error) {
      setExamError(error.message);
    } finally {
      setExamBusy(false);
    }
  }
  async function publishExam() {
    if (!examSelectedId) return;
    setExamBusy(true);
    setExamError('');
    setExamNotice('');
    try {
      await request(`/api/v1/exams/${examSelectedId}/publish`, {method: 'POST'});
      setExamNotice('Exam results published and parents notified.');
      await loadExams();
    } catch (error) {
      setExamError(error.message);
    } finally {
      setExamBusy(false);
    }
  }
  async function loadAnnouncements() {
    if (!token || !me?.role) return;
    setAnnouncementBusy(true);
    setAnnouncementError('');
    try {
      if (staffRoles.includes(me.role)) {
        let classes = schoolClasses;
        if (!classes.length) {
          classes = await request('/api/v1/classes');
          setSchoolClasses(classes);
        }
        if (classes.length) {
          setAnnouncementClassId(current => classes.some(item => item.id === current) ? current : classes[0].id);
        }
        if (!reviewerRoles.includes(me.role)) setAnnouncementAudience('class');
      }
      setAnnouncements(await request('/api/v1/announcements'));
      if (reviewerRoles.includes(me.role)) {
        try { setDeliveryStatus(await request('/api/v1/notifications/delivery/status')); }
        catch { setDeliveryStatus(null); }
      } else {
        setDeliveryStatus(null);
      }
    } catch (error) {
      setAnnouncementError(error.message);
    } finally {
      setAnnouncementBusy(false);
    }
  }
  async function createAnnouncement(event) {
    event.preventDefault();
    if (!announcementTitle.trim() || !announcementBody.trim()) return;
    const audience = reviewerRoles.includes(me?.role) ? announcementAudience : 'class';
    if (audience === 'class' && !announcementClassId) {
      setAnnouncementError('Choose a class for a class announcement.');
      return;
    }
    setAnnouncementBusy(true);
    setAnnouncementError('');
    setAnnouncementNotice('');
    try {
      await request('/api/v1/announcements', {method: 'POST', body: JSON.stringify({
        title: announcementTitle,
        body: announcementBody,
        audience,
        class_id: audience === 'class' ? announcementClassId : null,
        priority: announcementPriority,
        expires_on: announcementExpires || null,
        publish: announcementPublishNow,
      })});
      setAnnouncementTitle('');
      setAnnouncementBody('');
      setAnnouncementExpires('');
      setAnnouncementPriority('normal');
      setAnnouncementNotice(announcementPublishNow ? 'Announcement published and notifications sent.' : 'Draft saved.');
      await loadAnnouncements();
    } catch (error) {
      setAnnouncementError(error.message);
    } finally {
      setAnnouncementBusy(false);
    }
  }
  async function publishAnnouncement(item) {
    setAnnouncementBusy(true);
    setAnnouncementError('');
    setAnnouncementNotice('');
    try {
      await request(`/api/v1/announcements/${item.id}/publish`, {method: 'POST'});
      setAnnouncementNotice('Announcement published and notifications sent.');
      await loadAnnouncements();
    } catch (error) {
      setAnnouncementError(error.message);
    } finally {
      setAnnouncementBusy(false);
    }
  }
  async function archiveAnnouncement(item) {
    setAnnouncementBusy(true);
    setAnnouncementError('');
    setAnnouncementNotice('');
    try {
      await request(`/api/v1/announcements/${item.id}/archive`, {method: 'POST'});
      setAnnouncementNotice('Announcement archived.');
      await loadAnnouncements();
    } catch (error) {
      setAnnouncementError(error.message);
    } finally {
      setAnnouncementBusy(false);
    }
  }
  async function readAnnouncement(item) {
    setAnnouncementError('');
    try {
      await request(`/api/v1/announcements/${item.id}/read`, {method: 'POST'});
      await loadAnnouncements();
      await loadNotifications();
    } catch (error) {
      setAnnouncementError(error.message);
    }
  }
  async function dispatchDeliveries() {
    if (!token) return;
    setDeliveryBusy(true);
    setAnnouncementError('');
    setAnnouncementNotice('');
    try {
      const result = await request('/api/v1/notifications/deliveries/dispatch', {method: 'POST'});
      setAnnouncementNotice(`Delivery run: ${result.sent} sent, ${result.failed} failed.`);
      try { setDeliveryStatus(await request('/api/v1/notifications/delivery/status')); }
      catch { /* status refresh is best effort */ }
    } catch (error) {
      setAnnouncementError(error.message);
    } finally {
      setDeliveryBusy(false);
    }
  }
  function formatMoney(value, currency='PKR') {
    return `${currency} ${Number(value || 0).toLocaleString(locale)}`;
  }
  async function loadFinance(classOverride) {
    if (!token || !me?.role) return;
    setFinanceBusy(true);
    setFinanceError('');
    try {
      if (financeRoles.includes(me.role)) {
        let classes = schoolClasses;
        if (!classes.length) {
          classes = await request('/api/v1/classes');
          setSchoolClasses(classes);
        }
        const classId = classes.some(item => item.id === (classOverride ?? financeClassId))
          ? (classOverride ?? financeClassId)
          : (classes[0]?.id || '');
        if (classId !== financeClassId) setFinanceClassId(classId);
        const params = new URLSearchParams();
        if (classId) params.set('class_id', classId);
        if (financeStatusFilter) params.set('status', financeStatusFilter);
        const [summary, structures, invoices] = await Promise.all([
          request(`/api/v1/finance/summary${classId ? `?class_id=${encodeURIComponent(classId)}` : ''}`),
          request(`/api/v1/fee-structures${classId ? `?class_id=${encodeURIComponent(classId)}` : ''}`),
          request(`/api/v1/invoices${params.toString() ? `?${params.toString()}` : ''}`),
        ]);
        setFinanceSummary(summary);
        setFinanceStructures(structures);
        setFinanceStructureId(current => structures.some(item => item.id === current) ? current : (structures[0]?.id || ''));
        setFinanceInvoices(invoices);
      } else {
        const options = await loadAcademicStudentOptions();
        setFinanceStudentOptions(options);
        const id = options.some(item => item.id === financeStudentId)
          ? financeStudentId
          : (options[0]?.id || '');
        setFinanceStudentId(id);
        setFinanceMyData(id ? await request(`/api/v1/students/${id}/invoices`) : null);
      }
    } catch (error) {
      setFinanceError(error.message);
    } finally {
      setFinanceBusy(false);
    }
  }
  async function changeFinanceClass(classId) {
    setFinanceClassId(classId);
    await loadFinance(classId);
  }
  async function changeFinanceStudent(studentId) {
    setFinanceStudentId(studentId);
    setFinanceBusy(true);
    setFinanceError('');
    try {
      setFinanceMyData(studentId ? await request(`/api/v1/students/${studentId}/invoices`) : null);
    } catch (error) {
      setFinanceError(error.message);
    } finally {
      setFinanceBusy(false);
    }
  }
  async function createFeeStructure(event) {
    event.preventDefault();
    if (!financeClassId || !financeStructureTitle.trim() || !Number(financeStructureAmount)) return;
    setFinanceBusy(true);
    setFinanceError('');
    setFinanceNotice('');
    try {
      await request('/api/v1/fee-structures', {method: 'POST', body: JSON.stringify({
        title: financeStructureTitle,
        amount: Number(financeStructureAmount),
        class_id: financeClassId,
        currency: 'PKR',
        frequency: financeStructureFrequency,
      })});
      setFinanceStructureTitle('');
      setFinanceStructureAmount('');
      setFinanceNotice('Fee structure created.');
      await loadFinance();
    } catch (error) {
      setFinanceError(error.message);
    } finally {
      setFinanceBusy(false);
    }
  }
  async function generateInvoices(event) {
    event.preventDefault();
    if (!financeStructureId || !financePeriod) return;
    setFinanceBusy(true);
    setFinanceError('');
    setFinanceNotice('');
    try {
      const result = await request(`/api/v1/fee-structures/${financeStructureId}/invoices`, {method: 'POST', body: JSON.stringify({
        period_label: financePeriod,
        due_date: financeDueDate,
      })});
      setFinanceNotice(`${result.created} invoice(s) created, ${result.skipped} skipped (already present).`);
      await loadFinance();
      await loadNotifications();
    } catch (error) {
      setFinanceError(error.message);
    } finally {
      setFinanceBusy(false);
    }
  }
  function openFinancePayment(item) {
    setFinancePayTarget(item);
    setFinancePayAmount(String(item.balance));
    setFinancePayMethod('cash');
    setFinancePayReference('');
    setFinanceError('');
    setFinanceNotice('');
  }
  async function recordFinancePayment(event) {
    event.preventDefault();
    if (!financePayTarget || !Number(financePayAmount)) return;
    setFinanceBusy(true);
    setFinanceError('');
    setFinanceNotice('');
    try {
      await request(`/api/v1/invoices/${financePayTarget.id}/payments`, {method: 'POST', body: JSON.stringify({
        amount: Number(financePayAmount),
        method: financePayMethod,
        reference: financePayReference,
      })});
      setFinancePayTarget(null);
      setFinancePayAmount('');
      setFinancePayReference('');
      setFinanceNotice('Payment recorded.');
      await loadFinance();
      await loadNotifications();
    } catch (error) {
      setFinanceError(error.message);
    } finally {
      setFinanceBusy(false);
    }
  }
  async function voidFinanceInvoice(item) {
    if (!window.confirm(`Void invoice "${item.title}"? This cannot be undone.`)) return;
    setFinanceBusy(true);
    setFinanceError('');
    setFinanceNotice('');
    try {
      await request(`/api/v1/invoices/${item.id}/void`, {method: 'POST'});
      setFinanceNotice('Invoice voided.');
      await loadFinance();
    } catch (error) {
      setFinanceError(error.message);
    } finally {
      setFinanceBusy(false);
    }
  }
  async function loadAcademics() {
    if (!token || !me?.role) return;
    setStructureBusy(true);
    setStructureError('');
    try {
      if (structureViewRoles.includes(me.role)) {
        const [campusRows, sessionRows, classRows, enrollmentRows] = await Promise.all([
          request('/api/v1/campuses'),
          request('/api/v1/academic-sessions'),
          request('/api/v1/classes'),
          request('/api/v1/enrollments'),
        ]);
        setCampuses(campusRows);
        setAcademicSessions(sessionRows);
        setSchoolClasses(classRows);
        setEnrollments(enrollmentRows);
        if (structureAdminRoles.includes(me.role) && !students.length) {
          setStudents(await request('/api/v1/students'));
        }
        setStructureCampusId(current => campusRows.some(item => item.id === current) ? current : (campusRows[0]?.id || ''));
        setStructureSessionId(current => sessionRows.some(item => item.id === current) ? current : (sessionRows[0]?.id || ''));
        setEnrollmentSessionId(current => sessionRows.some(item => item.id === current) ? current : (sessionRows[0]?.id || ''));
        setEnrollmentClassId(current => classRows.some(item => item.id === current) ? current : (classRows[0]?.id || ''));
      } else {
        const options = await loadAcademicStudentOptions();
        setStructureStudentOptions(options);
        const id = options.some(item => item.id === structureStudentId) ? structureStudentId : (options[0]?.id || '');
        setStructureStudentId(id);
        setStructureMyEnrollments(id ? await request(`/api/v1/students/${id}/enrollments`) : []);
      }
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function changeStructureStudent(studentId) {
    setStructureStudentId(studentId);
    setStructureBusy(true);
    setStructureError('');
    try {
      setStructureMyEnrollments(studentId ? await request(`/api/v1/students/${studentId}/enrollments`) : []);
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function createCampus(event) {
    event.preventDefault();
    if (!campusName.trim()) return;
    setStructureBusy(true);
    setStructureError('');
    setStructureNotice('');
    try {
      await request('/api/v1/campuses', {method: 'POST', body: JSON.stringify({
        name: campusName, code: campusCode, address: campusAddress,
      })});
      setCampusName(''); setCampusCode(''); setCampusAddress('');
      setStructureNotice('Campus created.');
      await loadAcademics();
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function archiveCampus(item) {
    if (!window.confirm(`Archive campus "${item.name}"?`)) return;
    setStructureBusy(true);
    setStructureError('');
    setStructureNotice('');
    try {
      await request(`/api/v1/campuses/${item.id}/archive`, {method: 'POST'});
      setStructureNotice('Campus archived.');
      await loadAcademics();
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function createAcademicSession(event) {
    event.preventDefault();
    if (!sessionName.trim()) return;
    setStructureBusy(true);
    setStructureError('');
    setStructureNotice('');
    try {
      await request('/api/v1/academic-sessions', {method: 'POST', body: JSON.stringify({
        name: sessionName, start_date: sessionStart, end_date: sessionEnd,
      })});
      setSessionName('');
      setStructureNotice('Academic session created.');
      await loadAcademics();
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function archiveAcademicSession(item) {
    if (!window.confirm(`Archive academic session "${item.name}"?`)) return;
    setStructureBusy(true);
    setStructureError('');
    setStructureNotice('');
    try {
      await request(`/api/v1/academic-sessions/${item.id}/archive`, {method: 'POST'});
      setStructureNotice('Academic session archived.');
      await loadAcademics();
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function createStructureClass(event) {
    event.preventDefault();
    if (!structureClassName.trim()) return;
    setStructureBusy(true);
    setStructureError('');
    setStructureNotice('');
    try {
      await request('/api/v1/classes', {method: 'POST', body: JSON.stringify({
        name: structureClassName,
        section: structureClassSection,
        campus_id: structureCampusId || null,
        academic_session_id: structureSessionId || null,
      })});
      setStructureClassName('');
      setStructureNotice('Class created.');
      await loadAcademics();
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  function toggleEnrollmentStudent(studentId) {
    setEnrollmentStudentIds(current => current.includes(studentId)
      ? current.filter(item => item !== studentId)
      : [...current, studentId]);
  }
  async function submitEnrollments(event) {
    event.preventDefault();
    if (!enrollmentSessionId || !enrollmentClassId || !enrollmentStudentIds.length) return;
    setStructureBusy(true);
    setStructureError('');
    setStructureNotice('');
    try {
      const result = await request('/api/v1/enrollments/bulk', {method: 'POST', body: JSON.stringify({
        class_id: enrollmentClassId,
        academic_session_id: enrollmentSessionId,
        student_ids: enrollmentStudentIds,
      })});
      setEnrollmentStudentIds([]);
      setStructureNotice(`${result.created} student(s) enrolled, ${result.skipped} skipped.`);
      await loadAcademics();
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function withdrawEnrollment(item) {
    if (!window.confirm(`Withdraw ${item.student_name} from ${item.class_label}?`)) return;
    setStructureBusy(true);
    setStructureError('');
    setStructureNotice('');
    try {
      await request(`/api/v1/enrollments/${item.id}/withdraw`, {method: 'POST'});
      setStructureNotice('Enrollment withdrawn.');
      await loadAcademics();
    } catch (error) {
      setStructureError(error.message);
    } finally {
      setStructureBusy(false);
    }
  }
  async function loadGuardians() {
    if (!token || !me?.role) return;
    setGuardianBusy(true);
    setGuardianError('');
    try {
      const links = await request('/api/v1/parent-links');
      setGuardianLinks(links);
      if (me.role === 'school_admin') {
        const studentRows = students.length ? students : await request('/api/v1/students');
        const parents = await request('/api/v1/users?role=parent');
        if (!students.length) setStudents(studentRows);
        setGuardianParents(parents);
        setGuardianParentId(current => parents.some(item => item.id === current) ? current : (parents[0]?.id || ''));
        setGuardianStudentId(current => studentRows.some(item => item.id === current) ? current : (studentRows[0]?.id || ''));
      }
    } catch (error) {
      setGuardianError(error.message);
    } finally {
      setGuardianBusy(false);
    }
  }
  async function createGuardianLink(event) {
    event.preventDefault();
    if (!guardianParentId || !guardianStudentId) return;
    setGuardianBusy(true);
    setGuardianError('');
    setGuardianNotice('');
    try {
      await request('/api/v1/parent-links', {method: 'POST', body: JSON.stringify({
        parent_user_id: guardianParentId,
        student_id: guardianStudentId,
        relationship_label: guardianRelationship || 'guardian',
      })});
      setGuardianRelationship('guardian');
      setGuardianNotice('Guardian link created and awaiting approval.');
      await loadGuardians();
    } catch (error) {
      setGuardianError(error.message);
    } finally {
      setGuardianBusy(false);
    }
  }
  async function reviewGuardianLink(item, action) {
    if (action === 'revoke' && !window.confirm(`Revoke ${item.parent_name}'s access to ${item.student_name}?`)) return;
    setGuardianBusy(true);
    setGuardianError('');
    setGuardianNotice('');
    try {
      await request(`/api/v1/parent-links/${item.id}/${action}`, {method: 'POST'});
      setGuardianNotice(action === 'approve' ? 'Guardian link verified.' : action === 'reject' ? 'Guardian link rejected.' : 'Guardian link revoked.');
      await loadGuardians();
    } catch (error) {
      setGuardianError(error.message);
    } finally {
      setGuardianBusy(false);
    }
  }

  async function loadTeachers(includeArchivedOverride) {
    if (!token || !me?.role) return;
    setTeacherBusy(true);
    setTeacherError('');
    try {
      if (!structureViewRoles.includes(me.role)) {
        setTeacherAssignments([]);
        setTeacherUsers([]);
        setTeacherWorkspace(null);
        return;
      }
      const includeArchived = includeArchivedOverride ?? teacherIncludeArchived;
      const [assignmentRows, classRows] = await Promise.all([
        request(`/api/v1/teacher-assignments${includeArchived ? '?include_archived=true' : ''}`),
        request('/api/v1/classes'),
      ]);
      setTeacherAssignments(assignmentRows);
      setSchoolClasses(classRows);
      const nextClass = classRows.some(item => item.id === teacherClassId) ? teacherClassId : (classRows[0]?.id || '');
      setTeacherClassId(nextClass);
      setTeacherSubjectOptions(nextClass ? await request(`/api/v1/subjects?class_id=${nextClass}`) : []);
      let choices = [];
      if (me.role === 'school_admin') {
        choices = await request('/api/v1/users?role=teacher');
        setTeacherUsers(choices);
        setTeacherUserId(current => choices.some(item => item.id === current) ? current : (choices[0]?.id || ''));
      } else {
        choices = Object.values(assignmentRows.reduce((acc, item) => {
          if (!acc[item.teacher_user_id]) acc[item.teacher_user_id] = {id: item.teacher_user_id, full_name: item.teacher_name, email: item.teacher_email};
          return acc;
        }, {}));
      }
      if (me.role === 'teacher') {
        setTeacherWorkspace(await request('/api/v1/teacher-workspace'));
        setTeacherWorkspaceId(me.id || '');
      } else {
        const nextTeacher = choices.some(item => item.id === teacherWorkspaceId) ? teacherWorkspaceId : (choices[0]?.id || '');
        setTeacherWorkspaceId(nextTeacher);
        setTeacherWorkspace(nextTeacher ? await request(`/api/v1/teacher-workspace?teacher_user_id=${nextTeacher}`) : null);
      }
    } catch (error) {
      setTeacherError(error.message);
    } finally {
      setTeacherBusy(false);
    }
  }
  async function changeTeacherClass(classId) {
    setTeacherClassId(classId);
    setTeacherSubjectId('');
    try {
      setTeacherSubjectOptions(classId ? await request(`/api/v1/subjects?class_id=${classId}`) : []);
    } catch (error) {
      setTeacherError(error.message);
      setTeacherSubjectOptions([]);
    }
  }
  async function createTeacherAssignment(event) {
    event.preventDefault();
    if (!teacherUserId || !teacherClassId) return;
    setTeacherBusy(true);
    setTeacherError('');
    setTeacherNotice('');
    try {
      await request('/api/v1/teacher-assignments', {method: 'POST', body: JSON.stringify({
        teacher_user_id: teacherUserId,
        class_id: teacherClassId,
        subject_id: teacherSubjectId || null,
      })});
      setTeacherSubjectId('');
      setTeacherNotice('Teacher assigned to the class.');
      await loadTeachers();
    } catch (error) {
      setTeacherError(error.message);
    } finally {
      setTeacherBusy(false);
    }
  }
  async function archiveTeacherAssignment(item) {
    if (!window.confirm(`Archive ${item.teacher_name}'s assignment to ${item.class_label}?`)) return;
    setTeacherBusy(true);
    setTeacherError('');
    setTeacherNotice('');
    try {
      await request(`/api/v1/teacher-assignments/${item.id}/archive`, {method: 'POST'});
      setTeacherNotice('Teacher assignment archived.');
      await loadTeachers();
    } catch (error) {
      setTeacherError(error.message);
    } finally {
      setTeacherBusy(false);
    }
  }
  async function viewTeacherWorkspace(teacherId) {
    if (!teacherId) {
      setTeacherWorkspaceId('');
      setTeacherWorkspace(null);
      return;
    }
    setTeacherWorkspaceId(teacherId);
    setTeacherBusy(true);
    setTeacherError('');
    try {
      setTeacherWorkspace(await request(`/api/v1/teacher-workspace?teacher_user_id=${teacherId}`));
    } catch (error) {
      setTeacherError(error.message);
      setTeacherWorkspace(null);
    } finally {
      setTeacherBusy(false);
    }
  }
  async function loadComplaints(statusOverride) {
    if (!token || !me?.role) return;
    setComplaintBusy(true);
    setComplaintError('');
    try {
      const status = statusOverride ?? complaintFilterStatus;
      const rows = await request(`/api/v1/complaints${status ? `?status=${status}` : ''}`);
      setComplaintList(rows);
      if (reviewerRoles.includes(me.role) && !complaintStaff.length) {
        try {
          const staff = await request('/api/v1/users');
          setComplaintStaff(staff.filter(item => staffRoles.includes(item.role)));
        } catch {
          setComplaintStaff([]);
        }
      }
    } catch (error) {
      setComplaintError(error.message);
    } finally {
      setComplaintBusy(false);
    }
  }
  async function submitComplaintForm(event) {
    event.preventDefault();
    if (!complaintTitle.trim() || !complaintDescription.trim()) return;
    setComplaintBusy(true);
    setComplaintError('');
    setComplaintNotice('');
    try {
      const created = await request('/api/v1/complaints', {method: 'POST', body: JSON.stringify({
        category: complaintCategory,
        title: complaintTitle.trim(),
        description: complaintDescription.trim(),
        priority: complaintPriority,
        confidential: complaintConfidential,
      })});
      setComplaintNotice(`Complaint submitted. Tracking code ${created.tracking_code}.`);
      setComplaintTitle('');
      setComplaintDescription('');
      await loadComplaints();
    } catch (error) {
      setComplaintError(error.message);
    } finally {
      setComplaintBusy(false);
    }
  }
  async function selectComplaint(item) {
    if (!item) {
      setComplaintSelected(null);
      setComplaintAttachments([]);
      setComplaintAttachmentLimits(null);
      setComplaintAttachmentFile(null);
      setComplaintAttachmentError('');
      return;
    }
    setComplaintBusy(true);
    setComplaintError('');
    setComplaintAttachmentError('');
    try {
      const detail = await request(`/api/v1/complaints/${item.id}`);
      setComplaintSelected(detail);
      setComplaintAssignee(detail.assigned_to || '');
      await loadComplaintAttachments(item.id);
    } catch (error) {
      setComplaintError(error.message);
      setComplaintSelected(null);
    } finally {
      setComplaintBusy(false);
    }
  }
  async function loadComplaintAttachments(complaintId) {
    if (!complaintId) return;
    setComplaintAttachmentError('');
    try {
      const data = await request(`/api/v1/complaints/${complaintId}/attachments`);
      setComplaintAttachments(data.items || []);
      setComplaintAttachmentLimits(data);
      try {
        setAttachmentScanInfo(await request('/api/v1/attachments/scanning-status'));
      } catch {
        setAttachmentScanInfo(null);
      }
    } catch (error) {
      setComplaintAttachmentError(error.message);
      setComplaintAttachments([]);
    }
  }
  async function rescanComplaintAttachment(item) {
    if (!complaintSelected) return;
    setAttachmentScanBusy(item.id);
    setComplaintAttachmentError('');
    setComplaintNotice('');
    try {
      await request(`/api/v1/complaints/${complaintSelected.id}/attachments/${item.id}/scan`, {method: 'POST'});
      setComplaintNotice('Attachment scanned.');
      await loadComplaintAttachments(complaintSelected.id);
    } catch (error) {
      setComplaintAttachmentError(error.message);
    } finally {
      setAttachmentScanBusy('');
    }
  }
  async function uploadComplaintAttachment(event) {
    event.preventDefault();
    if (!complaintSelected || !complaintAttachmentFile) return;
    const formElement = event.currentTarget;
    setComplaintAttachmentBusy(true);
    setComplaintAttachmentError('');
    setComplaintNotice('');
    try {
      const form = new FormData();
      form.append('file', complaintAttachmentFile);
      await request(`/api/v1/complaints/${complaintSelected.id}/attachments`, {method: 'POST', body: form});
      setComplaintNotice('Attachment uploaded.');
      setComplaintAttachmentFile(null);
      formElement.reset();
      await loadComplaintAttachments(complaintSelected.id);
    } catch (error) {
      setComplaintAttachmentError(error.message);
    } finally {
      setComplaintAttachmentBusy(false);
    }
  }
  async function downloadComplaintAttachment(item) {
    setComplaintAttachmentError('');
    try {
      const res = await fetch(`${API}${item.download_url}`, {headers: token ? {Authorization:`Bearer ${token}`} : {}});
      if (!res.ok) {
        const data = await res.json().catch(()=>({detail:'Download failed'}));
        throw new Error(data.detail || 'Download failed');
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = item.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(()=>URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setComplaintAttachmentError(error.message);
    }
  }
  async function changeComplaintStatus(target) {
    if (!complaintSelected) return;
    setComplaintBusy(true);
    setComplaintError('');
    setComplaintNotice('');
    try {
      await request(`/api/v1/complaints/${complaintSelected.id}/status`, {method: 'POST', body: JSON.stringify({status: target})});
      setComplaintNotice(`Complaint moved to ${target.replace('_', ' ')}.`);
      const detail = await request(`/api/v1/complaints/${complaintSelected.id}`);
      setComplaintSelected(detail);
      await loadComplaints();
    } catch (error) {
      setComplaintError(error.message);
    } finally {
      setComplaintBusy(false);
    }
  }
  async function assignComplaint(event) {
    event.preventDefault();
    if (!complaintSelected || !complaintAssignee) return;
    setComplaintBusy(true);
    setComplaintError('');
    setComplaintNotice('');
    try {
      await request(`/api/v1/complaints/${complaintSelected.id}/assign`, {method: 'POST', body: JSON.stringify({assigned_to: complaintAssignee})});
      setComplaintNotice('Complaint assigned.');
      const detail = await request(`/api/v1/complaints/${complaintSelected.id}`);
      setComplaintSelected(detail);
      await loadComplaints();
    } catch (error) {
      setComplaintError(error.message);
    } finally {
      setComplaintBusy(false);
    }
  }
  async function addComplaintNote(event) {
    event.preventDefault();
    if (!complaintSelected || !complaintNote.trim()) return;
    setComplaintBusy(true);
    setComplaintError('');
    setComplaintNotice('');
    try {
      await request(`/api/v1/complaints/${complaintSelected.id}/notes`, {method: 'POST', body: JSON.stringify({note: complaintNote.trim(), visibility: complaintNoteVisibility})});
      setComplaintNote('');
      setComplaintNotice(complaintNoteVisibility === 'internal' ? 'Internal note saved.' : 'Reply sent to the submitter.');
      const detail = await request(`/api/v1/complaints/${complaintSelected.id}`);
      setComplaintSelected(detail);
    } catch (error) {
      setComplaintError(error.message);
    } finally {
      setComplaintBusy(false);
    }
  }
  async function reopenComplaint(event) {
    event.preventDefault();
    if (!complaintSelected || !complaintReopenReason.trim()) return;
    setComplaintBusy(true);
    setComplaintError('');
    setComplaintNotice('');
    try {
      await request(`/api/v1/complaints/${complaintSelected.id}/reopen`, {method: 'POST', body: JSON.stringify({reason: complaintReopenReason.trim()})});
      setComplaintReopenReason('');
      setComplaintNotice('Complaint reopened.');
      const detail = await request(`/api/v1/complaints/${complaintSelected.id}`);
      setComplaintSelected(detail);
      await loadComplaints();
    } catch (error) {
      setComplaintError(error.message);
    } finally {
      setComplaintBusy(false);
    }
  }
  async function loadSuggestions(includeUnpublishedOverride) {
    if (!token || !me?.role) return;
    setSuggestionBusy(true);
    setSuggestionError('');
    try {
      const includeUnpublished = includeUnpublishedOverride ?? suggestionIncludeUnpublished;
      const query = includeUnpublished && reviewerRoles.includes(me.role) ? '?include_unpublished=true' : '';
      setSuggestionList(await request(`/api/v1/suggestions${query}`));
    } catch (error) {
      setSuggestionError(error.message);
    } finally {
      setSuggestionBusy(false);
    }
  }
  async function submitSuggestion(event) {
    event.preventDefault();
    if (!suggestionTitle.trim() || !suggestionDescription.trim()) return;
    setSuggestionBusy(true);
    setSuggestionError('');
    setSuggestionNotice('');
    try {
      await request('/api/v1/suggestions', {method: 'POST', body: JSON.stringify({
        category: suggestionCategory,
        title: suggestionTitle.trim(),
        description: suggestionDescription.trim(),
        anonymous: suggestionAnonymous,
      })});
      setSuggestionNotice('Suggestion submitted for moderation.');
      setSuggestionTitle('');
      setSuggestionDescription('');
      await loadSuggestions();
    } catch (error) {
      setSuggestionError(error.message);
    } finally {
      setSuggestionBusy(false);
    }
  }
  async function voteSuggestion(item) {
    setSuggestionBusy(true);
    setSuggestionError('');
    setSuggestionNotice('');
    try {
      await request(`/api/v1/suggestions/${item.id}/vote`, {method: 'POST'});
      setSuggestionNotice('Vote recorded.');
      await loadSuggestions();
    } catch (error) {
      setSuggestionError(error.message);
    } finally {
      setSuggestionBusy(false);
    }
  }
  function startSuggestionModeration(item) {
    setSuggestionModeration(item);
    setSuggestionStatus(item.status);
    setSuggestionResponse(item.response || '');
    setSuggestionPublished(item.published);
  }
  async function moderateSuggestion(event) {
    event.preventDefault();
    if (!suggestionModeration) return;
    setSuggestionBusy(true);
    setSuggestionError('');
    setSuggestionNotice('');
    try {
      await request(`/api/v1/suggestions/${suggestionModeration.id}/moderate`, {method: 'POST', body: JSON.stringify({
        status: suggestionStatus,
        published: suggestionPublished,
        response: suggestionResponse,
      })});
      setSuggestionNotice('Suggestion updated.');
      setSuggestionModeration(null);
      await loadSuggestions();
    } catch (error) {
      setSuggestionError(error.message);
    } finally {
      setSuggestionBusy(false);
    }
  }
  async function loadFeedback() {
    if (!token || !me?.role) return;
    setFeedbackBusy(true);
    setFeedbackError('');
    try {
      const data = await request('/api/v1/feedback/surveys');
      setFeedbackSurveys(data.items || []);
    } catch (error) {
      setFeedbackError(error.message);
    } finally {
      setFeedbackBusy(false);
    }
  }
  async function createFeedbackSurvey(event) {
    event.preventDefault();
    if (!feedbackTitle.trim()) return;
    setFeedbackBusy(true);
    setFeedbackError('');
    setFeedbackNotice('');
    try {
      await request('/api/v1/feedback/surveys', {method: 'POST', body: JSON.stringify({
        title: feedbackTitle.trim(),
        description: feedbackDescription.trim(),
        anonymous: feedbackAnonymous,
        status: feedbackStatus,
      })});
      setFeedbackNotice('Feedback survey created.');
      setFeedbackTitle('');
      setFeedbackDescription('');
      setFeedbackStatus('draft');
      setFeedbackAnonymous(true);
      await loadFeedback();
    } catch (error) {
      setFeedbackError(error.message);
    } finally {
      setFeedbackBusy(false);
    }
  }
  async function updateFeedbackSurvey(item, changes) {
    setFeedbackBusy(true);
    setFeedbackError('');
    setFeedbackNotice('');
    try {
      await request(`/api/v1/feedback/surveys/${item.id}`, {method: 'PATCH', body: JSON.stringify(changes)});
      setFeedbackNotice('Survey updated.');
      if (feedbackSelected?.id === item.id) {
        await loadFeedbackResults(item);
      }
      await loadFeedback();
    } catch (error) {
      setFeedbackError(error.message);
    } finally {
      setFeedbackBusy(false);
    }
  }
  async function deleteFeedbackSurvey(item) {
    if (!window.confirm(`Delete the feedback survey "${item.title}"?`)) return;
    setFeedbackBusy(true);
    setFeedbackError('');
    setFeedbackNotice('');
    try {
      await request(`/api/v1/feedback/surveys/${item.id}`, {method: 'DELETE'});
      if (feedbackSelected?.id === item.id) {
        setFeedbackSelected(null);
        setFeedbackResults(null);
      }
      setFeedbackNotice('Survey deleted.');
      await loadFeedback();
    } catch (error) {
      setFeedbackError(error.message);
    } finally {
      setFeedbackBusy(false);
    }
  }
  async function loadFeedbackResults(item) {
    setFeedbackBusy(true);
    setFeedbackError('');
    try {
      const data = await request(`/api/v1/feedback/surveys/${item.id}/results`);
      setFeedbackSelected(item);
      setFeedbackResults(data);
    } catch (error) {
      setFeedbackError(error.message);
    } finally {
      setFeedbackBusy(false);
    }
  }
  async function submitFeedbackResponse(event, item) {
    event.preventDefault();
    setFeedbackBusy(true);
    setFeedbackError('');
    setFeedbackNotice('');
    try {
      await request(`/api/v1/feedback/surveys/${item.id}/responses`, {method: 'POST', body: JSON.stringify({
        rating: Number(feedbackRating),
        comment: feedbackComment.trim(),
      })});
      setFeedbackNotice('Thank you, your feedback was recorded.');
      setFeedbackComment('');
      setFeedbackRating('5');
      await loadFeedback();
    } catch (error) {
      setFeedbackError(error.message);
    } finally {
      setFeedbackBusy(false);
    }
  }
  async function loadUsers(overrides) {
    if (!token || !me?.role) return;
    setUserBusy(true);
    setUserError('');
    try {
      if (me.role !== 'school_admin') {
        setUserList([]);
        return;
      }
      const role = overrides?.role ?? userFilterRole;
      const status = overrides?.status ?? userFilterStatus;
      const includeInactive = overrides?.includeInactive ?? userIncludeInactive;
      const params = new URLSearchParams();
      if (role) params.set('role', role);
      if (status) params.set('status', status);
      if (includeInactive && !status) params.set('include_inactive', 'true');
      const query = params.toString();
      setUserList(await request(`/api/v1/users${query ? `?${query}` : ''}`));
    } catch (error) {
      setUserError(error.message);
    } finally {
      setUserBusy(false);
    }
  }
  async function createUserForm(event) {
    event.preventDefault();
    setUserBusy(true);
    setUserError('');
    setUserNotice('');
    try {
      await request('/api/v1/users', {method: 'POST', body: JSON.stringify({
        email: userEmail.trim(),
        full_name: userFullName.trim(),
        role: userRole,
        password: userPassword,
      })});
      setUserNotice('User account created.');
      setUserEmail('');
      setUserFullName('');
      setUserPassword('');
      await loadUsers();
    } catch (error) {
      setUserError(error.message);
    } finally {
      setUserBusy(false);
    }
  }
  function startUserEdit(item) {
    setUserEdit({
      id: item.id,
      full_name: item.full_name,
      role: manageableRoles.includes(item.role) ? item.role : item.role,
      status: item.status,
      editableRole: manageableRoles.includes(item.role),
      self: item.id === me?.id,
    });
  }
  async function saveUserEdit(event) {
    event.preventDefault();
    if (!userEdit) return;
    setUserBusy(true);
    setUserError('');
    setUserNotice('');
    try {
      const body = {full_name: userEdit.full_name};
      if (userEdit.editableRole) body.role = userEdit.role;
      if (!userEdit.self) body.status = userEdit.status;
      await request(`/api/v1/users/${userEdit.id}`, {method: 'PATCH', body: JSON.stringify(body)});
      setUserNotice('User updated.');
      setUserEdit(null);
      await loadUsers();
    } catch (error) {
      setUserError(error.message);
    } finally {
      setUserBusy(false);
    }
  }
  async function changeUserStatus(item, status) {
    if (!window.confirm(`Set ${item.full_name}'s membership to ${status}?`)) return;
    setUserBusy(true);
    setUserError('');
    setUserNotice('');
    try {
      await request(`/api/v1/users/${item.id}`, {method: 'PATCH', body: JSON.stringify({status})});
      setUserNotice(`User set to ${status}.`);
      await loadUsers();
    } catch (error) {
      setUserError(error.message);
    } finally {
      setUserBusy(false);
    }
  }
  async function importUsersForm(event) {
    event.preventDefault();
    setUserBusy(true);
    setUserError('');
    setUserNotice('');
    setUserImportResults(null);
    try {
      const lines = userImportText.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
      const dataLines = lines[0]?.toLowerCase().startsWith('email') ? lines.slice(1) : lines;
      const rows = dataLines.map(line => {
        const [email, full_name, role, password] = line.split(',').map(cell => cell.trim());
        return {email, full_name, role: role || 'teacher', password};
      });
      if (!rows.length) {
        setUserError('Paste at least one CSV row.');
        return;
      }
      const result = await request('/api/v1/users/import', {method: 'POST', body: JSON.stringify({rows})});
      setUserImportResults(result);
      setUserNotice(`Imported ${result.created} user(s); ${result.failed} row(s) failed.`);
      await loadUsers();
    } catch (error) {
      setUserError(error.message);
    } finally {
      setUserBusy(false);
    }
  }

  function buildAuditParams(filters, offsetValue, withPaging) {
    const params = new URLSearchParams();
    if (filters.action.trim()) params.set('action', filters.action.trim());
    if (filters.resource.trim()) params.set('resource_type', filters.resource.trim());
    if (filters.query.trim()) params.set('q', filters.query.trim());
    if (filters.from) params.set('date_from', filters.from);
    if (filters.to) params.set('date_to', filters.to);
    if (withPaging) {
      params.set('limit', '25');
      params.set('offset', String(offsetValue));
    }
    return params.toString();
  }
  async function loadAuditLogs(offsetValue = 0, overrides) {
    if (!token || !me?.role) return;
    setAuditBusy(true);
    setAuditError('');
    setAuditNotice('');
    try {
      if (me.role !== 'school_admin') {
        setAuditItems([]);
        setAuditTotal(0);
        return;
      }
      const filters = overrides ?? {
        action: auditFilterAction,
        resource: auditFilterResource,
        query: auditFilterQuery,
        from: auditFilterFrom,
        to: auditFilterTo,
      };
      const query = buildAuditParams(filters, offsetValue, true);
      const data = await request(`/api/v1/audit-logs?${query}`);
      setAuditItems(data.items);
      setAuditTotal(data.total);
      setAuditOffset(data.offset);
    } catch (error) {
      setAuditError(error.message);
    } finally {
      setAuditBusy(false);
    }
  }
  function applyAuditFilters(event) {
    event.preventDefault();
    loadAuditLogs(0);
  }
  function resetAuditFilters() {
    setAuditFilterAction('');
    setAuditFilterResource('');
    setAuditFilterQuery('');
    setAuditFilterFrom('');
    setAuditFilterTo('');
    loadAuditLogs(0, {action: '', resource: '', query: '', from: '', to: ''});
  }
  async function exportAuditLogs() {
    setAuditExporting(true);
    setAuditError('');
    setAuditNotice('');
    try {
      const query = buildAuditParams({
        action: auditFilterAction,
        resource: auditFilterResource,
        query: auditFilterQuery,
        from: auditFilterFrom,
        to: auditFilterTo,
      }, 0, false);
      const res = await fetch(`${API}/api/v1/audit-logs/export${query ? `?${query}` : ''}`, {
        headers: token ? {Authorization: `Bearer ${token}`} : {},
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({detail: 'Export failed'}));
        throw new Error(data.detail || 'Export failed');
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `audit-logs-${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setAuditNotice('Audit log CSV exported.');
    } catch (error) {
      setAuditError(error.message);
    } finally {
      setAuditExporting(false);
    }
  }

  async function loadDelegations() {
    if (!token || !me?.role) return;
    setDelegationBusy(true);
    setDelegationError('');
    try {
      if (me.role !== 'school_admin') {
        const mine = await request('/api/v1/delegations/me');
        setDelegationMine(mine);
        setDelegations([]);
        return;
      }
      const [list, permissions, users] = await Promise.all([
        request('/api/v1/delegations'),
        request('/api/v1/access/permissions'),
        request('/api/v1/users?include_inactive=true'),
      ]);
      setDelegations(list.items || []);
      setDelegationPermissions(permissions || []);
      const eligible = (users || []).filter(item => item.id !== me.id && item.status === 'active');
      setDelegationUsers(eligible);
      setDelegationGrantee(current => eligible.some(item => item.id === current) ? current : (eligible[0]?.id || ''));
      setDelegationPermission(current => permissions.some(item => item.code === current) ? current : (permissions[0]?.code || 'parents.create'));
    } catch (error) {
      setDelegationError(error.message);
    } finally {
      setDelegationBusy(false);
    }
  }
  async function grantDelegation(event) {
    event.preventDefault();
    setDelegationBusy(true);
    setDelegationError('');
    setDelegationNotice('');
    try {
      const body = {
        grantee_id: delegationGrantee,
        permission_code: delegationPermission,
        reason: delegationReason.trim(),
      };
      if (delegationExpiry) body.expires_at = new Date(delegationExpiry).toISOString();
      await request('/api/v1/delegations', {method: 'POST', body: JSON.stringify(body)});
      setDelegationNotice('Permission delegated.');
      setDelegationReason('');
      setDelegationExpiry('');
      await loadDelegations();
    } catch (error) {
      setDelegationError(error.message);
    } finally {
      setDelegationBusy(false);
    }
  }
  async function revokeDelegation(item) {
    if (!window.confirm(`Revoke ${item.permission_code} from ${item.grantee?.full_name || 'this user'}?`)) return;
    setDelegationBusy(true);
    setDelegationError('');
    setDelegationNotice('');
    try {
      await request(`/api/v1/delegations/${item.id}/revoke`, {method: 'POST'});
      setDelegationNotice('Delegation revoked.');
      await loadDelegations();
    } catch (error) {
      setDelegationError(error.message);
    } finally {
      setDelegationBusy(false);
    }
  }

  async function loadRoles() {
    if (!token || !me?.role) return;
    setRoleBusy(true);
    setRoleError('');
    try {
      if (me.role !== 'school_admin') {
        setRoles([]);
        return;
      }
      const [data, users] = await Promise.all([
        request('/api/v1/roles'),
        request('/api/v1/users?include_inactive=true'),
      ]);
      const items = data.items || [];
      setRoles(items);
      setRolePermissionCodes(data.permission_codes || []);
      setRoleEdits(Object.fromEntries(items.map(item => [item.id, item.permissions])));
      const eligible = (users || []).filter(item => item.status === 'active' && item.id !== me.id);
      setRoleUserOptions(eligible);
      setRoleAssignmentUser(current => eligible.some(item => item.id === current) ? current : (eligible[0]?.id || ''));
      setRoleAssignRole(current => {
        const assignable = items.filter(item => !(item.is_system && item.name === 'school_admin'));
        return assignable.some(item => item.id === current) ? current : (assignable[0]?.id || '');
      });
    } catch (error) {
      setRoleError(error.message);
    } finally {
      setRoleBusy(false);
    }
  }
  async function loadRoleAssignments(userId = roleAssignmentUser) {
    if (!token || !userId) { setRoleAssignments([]); return; }
    try {
      const data = await request(`/api/v1/users/${userId}/roles`);
      setRoleAssignments(data.items || []);
    } catch (error) {
      setRoleError(error.message);
    }
  }
  function toggleCode(list, code) {
    return list.includes(code) ? list.filter(item => item !== code) : [...list, code];
  }
  async function createRole(event) {
    event.preventDefault();
    setRoleBusy(true);
    setRoleError('');
    setRoleNotice('');
    try {
      await request('/api/v1/roles', {method: 'POST', body: JSON.stringify({
        name: roleName.trim(),
        permissions: roleCreatePermissions,
      })});
      setRoleNotice('Role created.');
      setRoleName('');
      setRoleCreatePermissions([]);
      await loadRoles();
    } catch (error) {
      setRoleError(error.message);
    } finally {
      setRoleBusy(false);
    }
  }
  async function saveRolePermissions(role) {
    setRoleBusy(true);
    setRoleError('');
    setRoleNotice('');
    try {
      await request(`/api/v1/roles/${role.id}`, {method: 'PATCH', body: JSON.stringify({
        permissions: roleEdits[role.id] || [],
      })});
      setRoleNotice(`Permissions saved for ${role.name}.`);
      await loadRoles();
    } catch (error) {
      setRoleError(error.message);
    } finally {
      setRoleBusy(false);
    }
  }
  async function deleteRole(role) {
    if (!window.confirm(`Delete the role ${role.name}?`)) return;
    setRoleBusy(true);
    setRoleError('');
    setRoleNotice('');
    try {
      await request(`/api/v1/roles/${role.id}`, {method: 'DELETE'});
      setRoleNotice('Role deleted.');
      await loadRoles();
    } catch (error) {
      setRoleError(error.message);
    } finally {
      setRoleBusy(false);
    }
  }
  async function assignRole(event) {
    event.preventDefault();
    if (!roleAssignmentUser || !roleAssignRole) return;
    setRoleBusy(true);
    setRoleError('');
    setRoleNotice('');
    try {
      await request(`/api/v1/users/${roleAssignmentUser}/roles`, {method: 'POST', body: JSON.stringify({role_id: roleAssignRole})});
      setRoleNotice('Role assigned.');
      await Promise.all([loadRoleAssignments(), loadRoles()]);
    } catch (error) {
      setRoleError(error.message);
    } finally {
      setRoleBusy(false);
    }
  }
  async function removeUserRole(role) {
    if (!window.confirm(`Remove ${role.name} from this user?`)) return;
    setRoleBusy(true);
    setRoleError('');
    setRoleNotice('');
    try {
      await request(`/api/v1/users/${roleAssignmentUser}/roles/${role.id}`, {method: 'DELETE'});
      setRoleNotice('Role removed.');
      await Promise.all([loadRoleAssignments(), loadRoles()]);
    } catch (error) {
      setRoleError(error.message);
    } finally {
      setRoleBusy(false);
    }
  }

  async function loadSettings() {
    if (!token || !me?.role) return;
    setSettingsBusy(true);
    setSettingsError('');
    setSettingsNotice('');
    try {
      const data = await request('/api/v1/settings');
      setSchoolSettings(data);
      setSettingsDraft({
        timezone: data.timezone,
        default_language: data.default_language,
        attendance_allow_future: data.attendance_allow_future,
        complaint_sla_hours: String(data.complaint_sla_hours),
        complaint_rejection_enabled: data.complaint_rejection_enabled,
      });
      try {
        setSecurityMfaStatus(await request('/api/v1/auth/mfa/status'));
      } catch (error) {
        setSecurityMfaError(error.message);
      }
      if (me?.role === 'school_admin') {
        try {
          applySecurityMfaPolicy(await request('/api/v1/security/mfa'));
        } catch (error) {
          setSecurityMfaPolicyError(error.message);
        }
        try {
          applyIpPolicy(await request('/api/v1/security/ip-allowlist'));
        } catch (error) {
          setIpError(error.message);
        }
        try {
          applySsoPolicy(await request('/api/v1/security/sso'));
        } catch (error) {
          setSsoError(error.message);
        }
        try {
          setScimPolicy(await request('/api/v1/security/scim'));
        } catch (error) {
          setScimError(error.message);
        }
      }
    } catch (error) {
      setSettingsError(error.message);
    } finally {
      setSettingsBusy(false);
    }
  }
  function applyIpPolicy(policy) {
    setIpPolicy(policy);
    setIpDraft({
      enabled: Boolean(policy.enabled),
      entries: (policy.entries || []).join('\n'),
    });
  }
  async function saveIpPolicy(event) {
    event.preventDefault();
    setIpBusy(true);
    setIpError('');
    setIpNotice('');
    try {
      const entries = ipDraft.entries
        .split(/[\n,]+/)
        .map(value => value.trim())
        .filter(Boolean);
      const data = await request('/api/v1/security/ip-allowlist', {
        method: 'PUT',
        body: JSON.stringify({enabled: ipDraft.enabled, entries}),
      });
      applyIpPolicy(data);
      setIpNotice(t('IP allow-list saved.'));
    } catch (error) {
      setIpError(error.message);
    } finally {
      setIpBusy(false);
    }
  }
  function applySecurityMfaPolicy(policy) {
    setSecurityMfaPolicy(policy);
    setSecurityMfaDraft({
      policy: policy.policy === 'required' ? 'required' : 'optional',
      trust_idp_mfa: Boolean(policy.trust_idp_mfa),
    });
  }
  async function saveSecurityMfaPolicy(event) {
    event.preventDefault();
    setSecurityMfaPolicyBusy(true);
    setSecurityMfaPolicyError('');
    setSecurityMfaPolicyNotice('');
    try {
      const data = await request('/api/v1/security/mfa', {
        method: 'PUT',
        body: JSON.stringify({
          policy: securityMfaDraft.policy,
          trust_idp_mfa: Boolean(securityMfaDraft.trust_idp_mfa),
        }),
      });
      applySecurityMfaPolicy(data);
      setSecurityMfaPolicyNotice(t('Multi-factor authentication policy saved.'));
      await reloadSecurityMfa();
      refresh();
    } catch (error) {
      setSecurityMfaPolicyError(error.message);
    } finally {
      setSecurityMfaPolicyBusy(false);
    }
  }
  async function reloadSecurityMfa(requestToken = token) {
    try {
      setSecurityMfaStatus(await request('/api/v1/auth/mfa/status', {}, requestToken));
    } catch (error) {
      setSecurityMfaError(error.message);
    }
    if (me?.role === 'school_admin') {
      try {
        applySecurityMfaPolicy(await request('/api/v1/security/mfa', {}, requestToken));
      } catch (error) {
        setSecurityMfaPolicyError(error.message);
      }
    }
  }
  async function startSecurityMfaSetup() {
    setSecurityMfaBusy(true);
    setSecurityMfaError('');
    setSecurityMfaNotice('');
    setSecurityMfaCodes([]);
    setSecurityMfaSetupPassword('');
    setSecurityMfaSetupCode('');
    try {
      const data = await request('/api/v1/auth/mfa/setup', {method: 'POST'});
      setSecurityMfaSetup(data);
    } catch (error) {
      setSecurityMfaError(error.message);
    } finally {
      setSecurityMfaBusy(false);
    }
  }
  async function enableSecurityMfa(event) {
    event.preventDefault();
    setSecurityMfaBusy(true);
    setSecurityMfaError('');
    setSecurityMfaNotice('');
    try {
      const data = await request('/api/v1/auth/mfa/enable', {
        method: 'POST',
        body: JSON.stringify({
          password: securityMfaSetupPassword,
          code: securityMfaSetupCode.trim(),
        }),
      });
      if (data.access_token) applyToken(data.access_token);
      setSecurityMfaCodes(data.recovery_codes || []);
      setSecurityMfaSetup(null);
      setSecurityMfaSetupPassword('');
      setSecurityMfaSetupCode('');
      setSecurityMfaNotice(t('Multi-factor authentication enabled. Save your recovery codes now.'));
      await reloadSecurityMfa(data.access_token);
    } catch (error) {
      setSecurityMfaError(error.message);
    } finally {
      setSecurityMfaBusy(false);
    }
  }
  async function disableSecurityMfa(event) {
    event.preventDefault();
    if (!window.confirm(t('Turn off two-step verification for your account?'))) return;
    setSecurityMfaBusy(true);
    setSecurityMfaError('');
    setSecurityMfaNotice('');
    setSecurityMfaCodes([]);
    try {
      const data = await request('/api/v1/auth/mfa/disable', {
        method: 'POST',
        body: JSON.stringify({
          password: securityMfaManagePassword,
          code: securityMfaManageCode.trim(),
        }),
      });
      if (data.access_token) applyToken(data.access_token);
      setSecurityMfaManagePassword('');
      setSecurityMfaManageCode('');
      setSecurityMfaNotice(t('Multi-factor authentication disabled.'));
      await reloadSecurityMfa(data.access_token);
    } catch (error) {
      setSecurityMfaError(error.message);
    } finally {
      setSecurityMfaBusy(false);
    }
  }
  async function regenerateSecurityMfaCodes(event) {
    event.preventDefault();
    if (!window.confirm(t('Replace all existing recovery codes?'))) return;
    setSecurityMfaBusy(true);
    setSecurityMfaError('');
    setSecurityMfaNotice('');
    try {
      const data = await request('/api/v1/auth/mfa/recovery-codes/regenerate', {
        method: 'POST',
        body: JSON.stringify({
          password: securityMfaManagePassword,
          code: securityMfaManageCode.trim(),
        }),
      });
      setSecurityMfaCodes(data.recovery_codes || []);
      setSecurityMfaManagePassword('');
      setSecurityMfaManageCode('');
      setSecurityMfaNotice(t('New recovery codes generated. They are shown only once.'));
      await reloadSecurityMfa();
    } catch (error) {
      setSecurityMfaError(error.message);
    } finally {
      setSecurityMfaBusy(false);
    }
  }
  function cancelSecurityMfaSetup() {
    setSecurityMfaSetup(null);
    setSecurityMfaSetupPassword('');
    setSecurityMfaSetupCode('');
    setSecurityMfaError('');
  }
  function dismissSecurityMfaCodes() {
    setSecurityMfaCodes([]);
    setSecurityMfaNotice('');
  }
  async function copyRecoveryCodes() {
    try {
      await navigator.clipboard.writeText(securityMfaCodes.join('\n'));
      setSecurityMfaNotice(t('Recovery codes copied to the clipboard.'));
    } catch {
      setSecurityMfaError(t('Could not copy automatically. Select and copy the codes manually.'));
    }
  }
  async function resetUserMfa(item) {
    if (!window.confirm(t('Reset MFA for this user? They will be signed out and must set up two-step verification again.'))) return;
    setUserMfaResetting(item.id);
    setUserError('');
    setUserNotice('');
    try {
      await request(`/api/v1/users/${item.id}/mfa/reset`, {method: 'POST'});
      setUserNotice(t('MFA reset. The user must set up two-step verification again.'));
    } catch (error) {
      setUserError(error.message);
    } finally {
      setUserMfaResetting('');
    }
  }
  function applySsoPolicy(policy) {
    setSsoPolicy(policy);
    setSsoDraft({
      enabled: Boolean(policy.enabled),
      provider_label: policy.provider_label || '',
      issuer: policy.issuer || '',
      client_id: policy.client_id || '',
      client_secret: '',
      scopes: policy.scopes || 'openid email profile',
      allowed_domains: (policy.allowed_domains || []).join('\n'),
      default_role: policy.default_role || 'student',
      jit_provisioning: Boolean(policy.jit_provisioning),
      clear_secret: false,
    });
  }
  async function saveSso(event) {
    event.preventDefault();
    setSsoBusy(true);
    setSsoError('');
    setSsoNotice('');
    try {
      const body = {
        enabled: ssoDraft.enabled,
        provider_label: ssoDraft.provider_label.trim(),
        issuer: ssoDraft.issuer.trim(),
        client_id: ssoDraft.client_id.trim(),
        scopes: ssoDraft.scopes.trim(),
        allowed_domains: ssoDraft.allowed_domains.split(/[\n,]+/).map(value => value.trim()).filter(Boolean),
        default_role: ssoDraft.default_role,
        jit_provisioning: ssoDraft.jit_provisioning,
      };
      if (ssoDraft.clear_secret) body.client_secret = '';
      else if (ssoDraft.client_secret.trim()) body.client_secret = ssoDraft.client_secret.trim();
      const data = await request('/api/v1/security/sso', {method: 'PUT', body: JSON.stringify(body)});
      applySsoPolicy(data);
      setSsoNotice(t('Single sign-on settings saved.'));
    } catch (error) {
      setSsoError(error.message);
    } finally {
      setSsoBusy(false);
    }
  }
  async function generateScimToken() {
    if (scimPolicy?.has_token && !window.confirm(t('Rotate the SCIM token? Existing identity provider connections will stop working until the new token is configured.'))) return;
    setScimBusy(true);
    setScimError('');
    setScimNotice('');
    setScimToken('');
    try {
      const data = await request('/api/v1/security/scim/token', {method: 'POST'});
      setScimToken(data.token || '');
      setScimPolicy(data);
      setScimNotice(t('SCIM token generated. Copy it now; it will not be shown again.'));
    } catch (error) {
      setScimError(error.message);
    } finally {
      setScimBusy(false);
    }
  }
  async function revokeScimToken() {
    if (!window.confirm(t('Revoke the SCIM token? The identity provider will no longer be able to provision users or groups.'))) return;
    setScimBusy(true);
    setScimError('');
    setScimNotice('');
    setScimToken('');
    try {
      setScimPolicy(await request('/api/v1/security/scim/token', {method: 'DELETE'}));
      setScimNotice(t('SCIM token revoked.'));
    } catch (error) {
      setScimError(error.message);
    } finally {
      setScimBusy(false);
    }
  }
  async function copyScimToken() {
    try {
      await navigator.clipboard.writeText(scimToken);
      setScimNotice(t('SCIM token copied to the clipboard.'));
    } catch {
      setScimError(t('Could not copy automatically. Select and copy the token manually.'));
    }
  }
  async function startSso() {
    const slug = ssoSlug.trim().toLowerCase();
    if (!slug) { setSsoLoginError(t('Enter your school slug to continue with single sign-on.')); return; }
    setAuthBusy(true);
    setSsoLoginError('');
    try {
      const res = await fetch(`${API}/api/v1/auth/sso/${encodeURIComponent(slug)}/start`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({login_hint: email.trim() || null}),
      });
      const data = await res.json().catch(() => ({detail: 'Request failed'}));
      if (!res.ok) throw new Error(data.detail || t('Single sign-on is unavailable'));
      window.location.href = data.authorization_url;
    } catch (error) {
      setSsoLoginError(error.message);
      setAuthBusy(false);
    }
  }
  async function saveSettings(event) {
    event.preventDefault();
    setSettingsBusy(true);
    setSettingsError('');
    setSettingsNotice('');
    try {
      const data = await request('/api/v1/settings', {method: 'PATCH', body: JSON.stringify({
        timezone: settingsDraft.timezone.trim(),
        default_language: settingsDraft.default_language,
        attendance_allow_future: settingsDraft.attendance_allow_future,
        complaint_sla_hours: Number(settingsDraft.complaint_sla_hours),
        complaint_rejection_enabled: settingsDraft.complaint_rejection_enabled,
      })});
      setSchoolSettings(data);
      setSettingsNotice(t('School settings saved.'));
      setLang(data.default_language === 'ur' ? 'UR' : 'EN');
    } catch (error) {
      setSettingsError(error.message);
    } finally {
      setSettingsBusy(false);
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
  async function beginMfaEnrollment(challenge) {
    setMfaChallenge(challenge);
    setMfaAuthSetup(null);
    setMfaAuthCodes([]);
    setMfaAuthToken('');
    setMfaCode('');
    setMfaError('');
    setAuthMode('mfa_enroll');
    setShowLogin(true);
    setAuthBusy(true);
    try {
      const setup = await request('/api/v1/auth/mfa/setup', {method: 'POST'}, challenge);
      setMfaAuthSetup(setup);
    } catch (error) {
      setMfaError(error.message);
    } finally {
      setAuthBusy(false);
    }
  }
  async function submitMfaCode(e) {
    e.preventDefault();
    setAuthBusy(true);
    setMfaError('');
    try {
      const data = await request('/api/v1/auth/mfa/verify', {
        method: 'POST',
        body: JSON.stringify({mfa_challenge: mfaChallenge, code: mfaCode.trim()}),
      }, '');
      applyToken(data.access_token);
      setAccessBlocked('');
      setAuthError('');
      setMfaChallenge('');
      setMfaCode('');
      setShowLogin(false);
    } catch (error) {
      setMfaError(error.message);
    } finally {
      setAuthBusy(false);
    }
  }
  async function confirmMfaEnrollment(e) {
    e.preventDefault();
    setAuthBusy(true);
    setMfaError('');
    try {
      const data = await request('/api/v1/auth/mfa/enable', {
        method: 'POST',
        body: JSON.stringify({code: mfaCode.trim()}),
      }, mfaChallenge);
      setMfaAuthCodes(data.recovery_codes || []);
      setMfaAuthToken(data.access_token || '');
      setMfaCode('');
      setAuthMode('mfa_recovery');
    } catch (error) {
      setMfaError(error.message);
    } finally {
      setAuthBusy(false);
    }
  }
  function finishMfaRecovery() {
    applyToken(mfaAuthToken);
    setMfaAuthToken('');
    setMfaAuthCodes([]);
    setMfaAuthSetup(null);
    setMfaChallenge('');
    setMfaCode('');
    setMfaError('');
    setAccessBlocked('');
    setAuthError('');
    setAuthMode('login');
    setShowLogin(false);
  }
  async function copyMfaAuthCodes() {
    try {
      await navigator.clipboard.writeText(mfaAuthCodes.join('\n'));
      setAuthMessage(t('Recovery codes copied to the clipboard.'));
    } catch {
      setAuthMessage(t('Could not copy automatically. Select and copy the codes manually.'));
    }
  }
  async function login(e) {
    e.preventDefault();
    const body = new URLSearchParams({username:email,password});
    const res = await fetch(`${API}/api/v1/auth/login`, {method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body});
    const data = await res.json().catch(() => ({detail:'Sign in failed. Please try again.'}));
    if (!res.ok) {
      if (res.status === 403) {
        const message = blockedAccessMessage(data.detail);
        setAccessBlocked(message);
        setAuthError(message);
      } else {
        setAuthError(data.detail || 'Sign in failed. Please try again.');
      }
      return;
    }
    if (data.mfa_required) {
      setMfaChallenge(data.mfa_challenge);
      setMfaCode('');
      setMfaError('');
      setAuthError('');
      setAuthMode('mfa');
      return;
    }
    if (data.mfa_enrollment_required) {
      setAuthError('');
      await beginMfaEnrollment(data.mfa_challenge);
      return;
    }
    applyToken(data.access_token);
    setAccessBlocked('');
    setAuthError('');
    setShowLogin(false);
  }
  function openAuth(mode) {
    setAuthMode(mode);
    setAuthTokenInput('');
    setAuthNewPassword('');
    setAuthMessage('');
    setAuthError('');
    setSsoLoginError('');
    setAuthDevToken('');
    setMfaChallenge('');
    setMfaCode('');
    setMfaError('');
    setMfaAuthSetup(null);
    setMfaAuthCodes([]);
    setMfaAuthToken('');
    setShowLogin(true);
  }
  async function requestPasswordReset() {
    if (!email.trim()) { setAuthError('Enter your email first.'); return; }
    setAuthBusy(true); setAuthError(''); setAuthMessage('');
    try {
      const data = await request('/api/v1/auth/password-reset/request', {method:'POST', body:JSON.stringify({email:email.trim()})});
      setAuthMode('reset');
      setAuthMessage(data.delivery==='email' ? 'If that account exists, a reset code was emailed.' : 'Email delivery is not configured. Use the development code below if shown.');
      if (data.dev_token) setAuthDevToken(data.dev_token);
    } catch (error) { setAuthError(error.message); }
    finally { setAuthBusy(false); }
  }
  async function confirmPasswordReset(e) {
    e.preventDefault();
    setAuthBusy(true); setAuthError(''); setAuthMessage('');
    try {
      await request('/api/v1/auth/password-reset/confirm', {method:'POST', body:JSON.stringify({token:authTokenInput.trim(), new_password:authNewPassword})});
      setAuthMode('login');
      setPassword('');
      setAuthTokenInput('');
      setAuthNewPassword('');
      setAuthMessage('Password updated. Sign in with your new password.');
    } catch (error) { setAuthError(error.message); }
    finally { setAuthBusy(false); }
  }
  async function requestEmailVerification() {
    const target = (me?.email || email).trim();
    if (!target) { setAuthError('Enter your email first.'); return; }
    setAuthBusy(true); setAuthError(''); setAuthMessage('');
    try {
      const data = await request('/api/v1/auth/email-verification/request', {method:'POST', body:JSON.stringify({email:target})});
      setAuthMessage(data.delivery==='email' ? 'Verification code sent.' : 'Email delivery is not configured. Use the development code below if shown.');
      if (data.dev_token) setAuthDevToken(data.dev_token);
    } catch (error) { setAuthError(error.message); }
    finally { setAuthBusy(false); }
  }
  async function confirmEmailVerification(e) {
    e.preventDefault();
    setAuthBusy(true); setAuthError(''); setAuthMessage('');
    try {
      await request('/api/v1/auth/email-verification/confirm', {method:'POST', body:JSON.stringify({token:authTokenInput.trim()})});
      setMe(current => current ? {...current, email_verified:true} : current);
      setAuthTokenInput('');
      setAuthMessage('Email verified.');
      setAuthMode('login');
    } catch (error) { setAuthError(error.message); }
    finally { setAuthBusy(false); }
  }
  async function loadMessages(chat) {
    setSelectedChat(chat);
    setChatMemberError('');
    try { setMessages(await request(`/api/v1/chat/conversations/${chat.id}/messages`)); }
    catch(e) { alert(e.message); }
    await loadChatMembers(chat.id);
  }
  async function loadChatMembers(conversationId) {
    if (!conversationId) { setChatMembers([]); return; }
    try { setChatMembers(await request(`/api/v1/chat/conversations/${conversationId}/members`)); }
    catch(e) { setChatMemberError(e.message); setChatMembers([]); }
  }
  async function addChatMember() {
    if (!selectedChat || !chatMemberChoice) return;
    setChatMemberBusy(true); setChatMemberError('');
    try {
      await request(`/api/v1/chat/conversations/${selectedChat.id}/members`, {method:'POST', body:JSON.stringify({user_id:chatMemberChoice})});
      setChatMemberChoice('');
      await loadChatMembers(selectedChat.id);
    } catch(e) { setChatMemberError(e.message); }
    finally { setChatMemberBusy(false); }
  }
  async function removeChatMember(userId) {
    if (!selectedChat) return;
    setChatMemberBusy(true); setChatMemberError('');
    try {
      await request(`/api/v1/chat/conversations/${selectedChat.id}/members/${userId}`, {method:'DELETE'});
      await loadChatMembers(selectedChat.id);
      setChats(await request('/api/v1/chat/conversations'));
    } catch(e) { setChatMemberError(e.message); }
    finally { setChatMemberBusy(false); }
  }
  async function sendMessage(e) {
    e.preventDefault();
    if (!draft.trim() || !selectedChat) return;
    const socket = chatSocketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) {
      try {
        socket.send(JSON.stringify({content:draft}));
        setDraft('');
        return;
      } catch { /* fall back to REST below */ }
    }
    try {
      await request(`/api/v1/chat/conversations/${selectedChat.id}/messages`, {method:'POST',body:JSON.stringify({content:draft})});
      setDraft(''); await loadMessages(selectedChat);
    } catch(e) { alert(e.message); }
  }
  async function loadAssistant() {
    if (!token || !me?.role) return;
    setAssistantBusy(true);
    setAssistantError('');
    try {
      const [info, proposals] = await Promise.all([
        request('/api/v1/assistant/actions'),
        request('/api/v1/assistant/proposals?limit=50')
      ]);
      setAssistantInfo(info);
      setAssistantProposals(proposals.items || []);
      const eligible = (info.actions || []).filter(action => action.can_request);
      setAssistantAction(current => eligible.some(action => action.code === current) ? current : (eligible[0]?.code || ''));
    } catch (error) {
      setAssistantError(error.message);
    } finally {
      setAssistantBusy(false);
    }
  }
  async function loadBilling() {
    if (!token || !me?.role) return;
    setBillingBusy(true);
    setBillingError('');
    try {
      const [summary, plans, invoices] = await Promise.all([
        request('/api/v1/billing/plan'),
        request('/api/v1/billing/plans'),
        request('/api/v1/billing/invoices?limit=50')
      ]);
      setBillingSummary(summary);
      setBillingPlans(plans.items || []);
      setBillingInvoices(invoices.items || []);
    } catch (error) {
      setBillingError(error.message);
    } finally {
      setBillingBusy(false);
    }
  }
  async function loadAnalytics() {
    if (!token || !me?.role) return;
    setAnalyticsBusy(true);
    setAnalyticsError('');
    try {
      const overview = await request(`/api/v1/analytics/overview?days=${analyticsDays}`);
      setAnalyticsOverview(overview);
    } catch (error) {
      setAnalyticsError(error.message);
    } finally {
      setAnalyticsBusy(false);
    }
  }
  async function startBillingCheckout(planCode) {
    setBillingBusy(true);
    setBillingError('');
    setBillingNotice('');
    try {
      const result = await request('/api/v1/billing/checkout', {
        method: 'POST',
        body: JSON.stringify({ plan_code: planCode })
      });
      setBillingNotice(result.message || 'Checkout started.');
    } catch (error) {
      setBillingError(error.message);
    } finally {
      setBillingBusy(false);
    }
  }
  async function loadPlatform() {
    if (!token || !me?.is_platform_admin) return;
    setPlatformBusy(true);
    setPlatformError('');
    try {
      const [tenants, plans, invoices] = await Promise.all([
        request('/api/v1/platform/tenants'),
        request('/api/v1/platform/plans'),
        request('/api/v1/platform/invoices?limit=100')
      ]);
      const tenantItems = tenants.items || [];
      const planItems = plans.items || [];
      setPlatformTenants(tenantItems);
      setPlatformPlans(planItems);
      setPlatformInvoices(invoices.items || []);
      setPlatformForm(current => ({
        tenant_id: current.tenant_id || tenantItems[0]?.id || '',
        plan_code: current.plan_code || (planItems.find(item => item.code === 'starter')?.code || planItems[0]?.code || ''),
        status: current.status || 'active',
        note: current.note || ''
      }));
      setPlatformInvoiceForm(current => ({
        tenant_id: current.tenant_id || tenantItems[0]?.id || '',
        amount: current.amount || ''
      }));
    } catch (error) {
      setPlatformError(error.message);
    } finally {
      setPlatformBusy(false);
    }
  }
  async function savePlatformSubscription(event) {
    event.preventDefault();
    if (!platformForm.tenant_id || !platformForm.plan_code) return;
    setPlatformBusy(true);
    setPlatformError('');
    setPlatformNotice('');
    try {
      await request(`/api/v1/platform/tenants/${platformForm.tenant_id}/subscription`, {
        method: 'POST',
        body: JSON.stringify({
          plan_code: platformForm.plan_code,
          status: platformForm.status,
          note: platformForm.note
        })
      });
      setPlatformNotice('Subscription updated.');
      await loadPlatform();
    } catch (error) {
      setPlatformError(error.message);
    } finally {
      setPlatformBusy(false);
    }
  }
  async function createPlatformInvoice(event) {
    event.preventDefault();
    const amount = Math.round(Number(platformInvoiceForm.amount) * 100);
    if (!platformInvoiceForm.tenant_id || !Number.isFinite(amount) || amount <= 0) return;
    setPlatformBusy(true);
    setPlatformError('');
    setPlatformNotice('');
    try {
      await request('/api/v1/platform/invoices', {
        method: 'POST',
        body: JSON.stringify({
          tenant_id: platformInvoiceForm.tenant_id,
          amount_cents: amount,
          currency: 'USD'
        })
      });
      setPlatformInvoiceForm(current => ({ ...current, amount: '' }));
      setPlatformNotice('Invoice created.');
      await loadPlatform();
    } catch (error) {
      setPlatformError(error.message);
    } finally {
      setPlatformBusy(false);
    }
  }
  async function markPlatformInvoicePaid(invoiceId) {
    setPlatformBusy(true);
    setPlatformError('');
    setPlatformNotice('');
    try {
      await request(`/api/v1/platform/invoices/${invoiceId}/mark-paid`, { method: 'POST' });
      setPlatformNotice('Invoice marked paid.');
      await loadPlatform();
    } catch (error) {
      setPlatformError(error.message);
    } finally {
      setPlatformBusy(false);
    }
  }
  async function voidPlatformInvoice(invoiceId) {
    setPlatformBusy(true);
    setPlatformError('');
    setPlatformNotice('');
    try {
      await request(`/api/v1/platform/invoices/${invoiceId}/void`, { method: 'POST' });
      setPlatformNotice('Invoice voided.');
      await loadPlatform();
    } catch (error) {
      setPlatformError(error.message);
    } finally {
      setPlatformBusy(false);
    }
  }
  function updateAssistantParam(key, value) {
    setAssistantParams(previous => ({ ...previous, [key]: value }));
  }
  async function submitAssistantProposal(event) {
    event.preventDefault();
    if (!assistantAction) return;
    setAssistantBusy(true);
    setAssistantError('');
    setAssistantNotice('');
    try {
      await request('/api/v1/assistant/proposals', {
        method: 'POST',
        body: JSON.stringify({ action_type: assistantAction, parameters: assistantParams })
      });
      setAssistantParams({});
      setAssistantNotice('Proposal created. Nothing runs until a reviewer approves it.');
      await loadAssistant();
    } catch (error) {
      setAssistantError(error.message);
    } finally {
      setAssistantBusy(false);
    }
  }
  async function askAssistant(event) {
    event.preventDefault();
    if (!assistantInstruction.trim()) return;
    setAssistantBusy(true);
    setAssistantError('');
    setAssistantNotice('');
    try {
      await request('/api/v1/assistant/proposals', {
        method: 'POST',
        body: JSON.stringify({ instruction: assistantInstruction })
      });
      setAssistantInstruction('');
      setAssistantNotice('Proposal created. Nothing runs until a reviewer approves it.');
      await loadAssistant();
    } catch (error) {
      setAssistantError(error.message);
    } finally {
      setAssistantBusy(false);
    }
  }
  async function approveAssistantProposal(item) {
    if (!window.confirm(t('Approve and execute "{action}"?', { action: t(item.label) }))) return;
    setAssistantBusy(true);
    setAssistantError('');
    setAssistantNotice('');
    try {
      await request(`/api/v1/assistant/proposals/${item.id}/approve`, { method: 'POST', body: JSON.stringify({}) });
      setAssistantNotice('Action executed.');
      await loadAssistant();
    } catch (error) {
      setAssistantError(error.message);
    } finally {
      setAssistantBusy(false);
    }
  }
  async function rejectAssistantProposal(item) {
    const note = window.prompt(t('Why are you rejecting this proposal?'));
    if (!note || !note.trim()) return;
    setAssistantBusy(true);
    setAssistantError('');
    setAssistantNotice('');
    try {
      await request(`/api/v1/assistant/proposals/${item.id}/reject`, { method: 'POST', body: JSON.stringify({ note }) });
      setAssistantNotice('Proposal rejected.');
      await loadAssistant();
    } catch (error) {
      setAssistantError(error.message);
    } finally {
      setAssistantBusy(false);
    }
  }
  async function createChat() {
    const title = prompt('Conversation name?');
    if (!title) return;
    try { await request('/api/v1/chat/conversations',{method:'POST',body:JSON.stringify({title,kind:'group'})}); setChats(await request('/api/v1/chat/conversations')); }
    catch(e) { alert(e.message); }
  }
  const rtl = lang === 'UR';
  const attendanceStaff = ['school_admin', 'principal', 'teacher'].includes(me?.role);
  const selectedExam = examList.find(item => item.id === examSelectedId);
  const announcementCanSchool = reviewerRoles.includes(me?.role);
  const effectiveAudience = announcementCanSchool ? announcementAudience : 'class';
  const structureEnrollmentRows = enrollments.filter(item =>
    (!enrollmentFilterSession || item.academic_session_id === enrollmentFilterSession)
    && (!enrollmentFilterClass || item.class_id === enrollmentFilterClass)
  );
  const guardianRows = guardianLinks.filter(item =>
    !guardianStatusFilter || item.verification_status === guardianStatusFilter
  );
  const guardianPendingCount = guardianLinks.filter(item => item.verification_status === 'pending').length;
  const activeSession = academicSessions.find(item => item.status === 'active');
  const visibleNav = nav.filter(([name]) =>
    (!me?.role || navRoles[name]?.includes(me.role)) &&
    (name !== 'Platform' || !!me?.is_platform_admin)
  );
  const quickAction = me?.role ? quickActionFor(me.role) : 'Students';
  const dashboardCards = dashboard?.cards || [];
  const dashboardPanels = dashboard?.panels || [];
  const dashboardCardValue = card => {
    const meta = dashboardCardMeta[card.key] || {};
    if (meta.percent) return `${card.value}%`;
    if (meta.money) return formatMoney(card.value, card.currency);
    return card.value;
  };
  const dashboardCardHint = card => {
    if (card.key === 'attendance_rate') {
      return card.marked ? t('{marked} of {expected} marked', { marked: card.marked, expected: card.expected ?? card.marked }) : t('No attendance marked today');
    }
    if (card.key === 'fees_collected') return t('{amount} invoiced', { amount: formatMoney(card.invoiced, card.currency) });
    if (card.key === 'fees_outstanding') return card.count ? t('{count} unpaid invoices', { count: card.count }) : t('No outstanding invoices');
    return t(dashboardCardMeta[card.key]?.hint || '');
  };
  const assistantActions = assistantInfo?.actions || [];
  const assistantEligible = assistantActions.filter(action => action.can_request);
  const assistantCanApprove = code => !!assistantActions.find(action => action.code === code && action.can_approve);
  const assistantSelected = assistantActions.find(action => action.code === assistantAction);
  const billingCanUpgrade = me?.role === 'school_admin';
  const platformTenantName = tenantId => platformTenants.find(tenant => tenant.id === tenantId)?.name || tenantId;

  return <div className={rtl ? 'app rtl' : 'app'}>
    <a className="skip-link" href="#main-content">{t('Skip to main content')}</a>
    <aside className="sidebar" aria-label={t('Primary navigation')}>
      <div className="brand"><div className="brand-icon"><School size={21}/></div><div><b>{t('Unified School')}</b><small>{t('Management platform')}</small></div></div>
      <div className="school-switch"><span className="school-avatar">DS</span><span><b>Demo School</b><small>{t('School workspace')}</small></span><span className="chevron">⌄</span></div>
      <div className="nav-label">{t('WORKSPACE')}</div>
      {visibleNav.map(([name,Icon])=><button key={name} type="button" aria-current={active===name?'page':undefined} aria-label={t(name)} title={t(name)} className={`nav-item ${active===name?'active':''}`} onClick={()=>setActive(name)}><Icon size={18} aria-hidden="true"/><span>{t(name)}</span>{name==='Chatboard'&&<i className="dot"/>}</button>)}
      <div className="nav-label lower">{t('PREFERENCES')}</div>
      <button type="button" className="nav-item" aria-label={t('Settings')} title={t('Settings')} aria-current={active==='Settings'?'page':undefined} onClick={()=>setActive('Settings')}><Settings size={18} aria-hidden="true"/><span>{t('Settings')}</span></button>
      <div className="sidebar-bottom"><div className="help-card"><Sparkles size={17}/><b>{t('School assistant')}</b><p>{t('Get insights and help with daily school operations.')}</p><button onClick={()=>setActive('Chatboard')}>{t('Open assistant')}</button></div><div className="user-mini"><div className="avatar">{(me?.full_name||'School Admin').split(' ').filter(Boolean).map(part=>part[0]).slice(0,2).join('').toUpperCase()}</div><div><b>{me?.full_name || t('School Admin')}</b><small>{t(me?.role || 'Preview mode')}</small></div></div></div>
    </aside>
    <main className="main" id="main-content" tabIndex={-1}>
      <header className="topbar" aria-label={t('Workspace header')}><div className="crumb"><Menu size={18} aria-hidden="true"/><span>{t('Workspace')}</span><b>/</b><strong>{t(active)}</strong></div><div className="top-actions"><button type="button" className="icon-btn" aria-label={lang==='EN'?t('Switch language to Urdu'):t('Switch language to English')} onClick={()=>setLang(lang==='EN'?'UR':'EN')}><Globe size={17} aria-hidden="true"/>{lang}</button><button type="button" className="icon-btn search-btn" aria-label={t('Search')}><Search size={17} aria-hidden="true"/></button><div className="notification-wrap"><button type="button" className="icon-btn notification" aria-label={notifications.unread?t('Notifications ({count} unread)',{count:notifications.unread}):t('Notifications')} aria-expanded={showNotifications} aria-controls="notification-panel" onClick={toggleNotifications}><Bell size={17} aria-hidden="true"/>{notifications.unread>0&&<i/>}</button>{showNotifications&&<div className="notification-panel" id="notification-panel" role="region" aria-label={t('Notifications')}><div className="notification-head"><b>{t('Notifications')}</b><button type="button" className="text-btn" onClick={markAllNotificationsRead}>{t('Mark all read')}</button></div>{notificationsBusy?<div className="empty small">{t('Loading…')}</div>:notifications.notifications.length?notifications.notifications.map(note=><button type="button" key={note.id} className={`notification-row ${note.read?'read':''}`} onClick={()=>markNotificationRead(note.id)}><b>{note.title}</b><small>{note.body}</small><time>{new Date(note.created_at).toLocaleString(locale)}</time></button>):<div className="empty small">{t('No notifications.')}</div>}</div>}</div>      {token?<button type="button" className="login-btn" onClick={()=>{applyToken('');setMe(null);setAccessBlocked('')}}>{t('Sign out')}</button>:<button type="button" className="login-btn" onClick={()=>openAuth('login')}>{t('Sign in')}</button>}</div></header>
      <div className="content">
        <div className="welcome-row"><div><div className="eyebrow">{t('THURSDAY, SCHOOL WORKSPACE')}</div><h1>{active==='Overview'?t('Good day, {name}',{name:me?.full_name || t('there')}):active==='Attendance'?attendanceText.title:t(active)}</h1><p>{active==='Attendance'?attendanceText.description:t('Here’s what’s happening across your school today.')}</p></div>{active!=='Attendance'&&<button type="button" className="primary" onClick={()=>active==='Chatboard'?createChat():setActive(quickAction)}><Plus size={17}/>{active==='Chatboard'?t('New conversation'):t('Quick action')}</button>}</div>
        {token&&me&&me.email_verified===false&&<div className="attendance-alert" role="status"><span>{t('Your email is not verified yet. Verify it to secure password recovery.')}</span><button type="button" className="outline-btn" onClick={()=>openAuth('verify')}>{t('Verify email')}</button></div>}
        {accessBlocked&&!token&&!showLogin&&<div className="attendance-alert error" role="alert">{t(accessBlocked)}</div>}
        {active==='Overview'&&<>
          {!token?<section className="panel coming"><div className="assistant-icon"><LayoutDashboard/></div><h3>{t('Role-based dashboard')}</h3><p>{t('Sign in to see live numbers for your role, school and classes.')}</p><button type="button" className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></section>:
          dashboardBusy?<div className="empty"><LayoutDashboard size={30}/><b>{t('Loading dashboard…')}</b></div>:
          dashboardError?<div className="attendance-alert error" role="alert">{dashboardError}<button type="button" className="text-btn" onClick={()=>setDashboardReload(value=>value+1)}>{t('Try again')}</button></div>:
          <><div className="stats">
            {dashboardCards.map(card=>{const meta=dashboardCardMeta[card.key]||{};const Icon=meta.Icon||LayoutDashboard;return <button type="button" className="stat-card stat-button" key={card.key} onClick={()=>meta.link&&setActive(meta.link)}><div className="stat-top"><span>{t(meta.label||card.key)}</span><span className="stat-icon"><Icon size={18}/></span></div><strong>{dashboardCardValue(card)}</strong><small>{dashboardCardHint(card)}</small></button>})}
          </div><div className="grid-main">
            {dashboardPanels.map(panel=>{const meta=dashboardPanelMeta[panel.key]||{title:panel.key};return <section className="panel" key={panel.key}><div className="panel-head"><div><h3>{t(meta.title)}</h3><p>{t('Updated from live school data')}</p></div>{meta.link&&<button type="button" className="text-btn" onClick={()=>setActive(meta.link)}>{t('View all')}</button>}</div>{panel.items.length?panel.items.map(item=><div className="student-row" key={item.id}><div className="avatar student">{(item.primary||'?').slice(0,1)}</div><div className="grow"><b>{item.primary}</b>{item.secondary&&<small>{item.secondary}</small>}</div>{item.badge&&<span className="status">{item.badge}</span>}</div>):<div className="empty small">{t('Nothing here yet.')}</div>}</section>})}
          </div></>}
        </>}
        {active==='Students'&&<section className="panel"><div className="panel-head"><div><h3>{t('Students')}</h3><p>{t('Student records for your school')}</p></div><span className="count">{t('{count} records',{count:students.length})}</span></div>{students.map(s=><div className="student-row" key={s.id}><div className="avatar student">{s.full_name.slice(0,1)}</div><div className="grow"><b>{s.full_name}</b><small>{s.admission_number} · {s.class_name}</small></div><span className="status">{t('Active')}</span></div>)}{!students.length&&<div className="empty">{t('No students loaded. Sign in with an initialized school account.')}</div>}</section>}
        {active==='Attendance'&&<section className="panel attendance-panel">
          {!token?<div className="empty"><CalendarCheck size={30}/><b>{attendanceText.signIn}</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:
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
              {correctionTarget&&<div className="correction-form"><div className="panel-head"><div><h3>Request attendance correction</h3><p>{correctionTarget.attendance_date} · {attendanceText[correctionTarget.status]||correctionTarget.status}</p></div><button className="text-btn" onClick={()=>setCorrectionTarget(null)}>{t('Close')}</button></div>{correctionsError&&<div className="attendance-alert error" role="alert">{correctionsError}</div>}<div className="correction-fields"><label>{attendanceText.status}<select value={correctionStatus} onChange={event=>setCorrectionStatus(event.target.value)}>{attendanceStatuses.map(status=><option key={status} value={status}>{attendanceText[status]}</option>)}</select></label><label>{attendanceText.note}<input maxLength="500" value={correctionReason} onChange={event=>setCorrectionReason(event.target.value)} placeholder="Reason for correction"/></label><button className="primary" onClick={submitCorrection} disabled={correctionBusy}>{correctionBusy?'Submitting...':'Submit request'}</button></div></div>}
            </>:<div className="empty">{attendanceText.noPermission}</div>}
          {token&&<div className="corrections-panel"><div className="panel-head"><div><h3>{reviewerRoles.includes(me?.role)?'Attendance correction requests':'My correction requests'}</h3><p>{reviewerRoles.includes(me?.role)?'Approve or reject pending corrections':'Track the status of your correction requests'}</p></div><span className="count">{corrections.length}</span></div>{correctionsError&&!correctionTarget&&<div className="attendance-alert error" role="alert">{correctionsError}</div>}{corrections.length?<div className="correction-list">{corrections.map(row=><article className="correction-row" key={row.id}><div className="grow"><b>{row.student_name} · {row.attendance_date}</b><small>{row.current_status} → {row.requested_status} · {row.status}{row.reason?` · ${row.reason}`:''}{row.review_note?` · ${row.review_note}`:''}</small></div>{reviewerRoles.includes(me?.role)&&row.status==='pending'&&<div className="correction-actions"><button className="text-btn" onClick={()=>reviewCorrection(row.id,'approved')}>Approve</button><button className="text-btn danger" onClick={()=>reviewCorrection(row.id,'rejected')}>Reject</button></div>}</article>)}</div>:<div className="empty small">No correction requests yet.</div>}</div>}
        </section>}
        {active==='Meetings'&&<section className="panel meetings-panel">
          {!token?<div className="empty"><CalendarClock size={30}/><b>Sign in to manage parent-teacher meetings.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {meetingsError&&<div className="attendance-alert error" role="alert">{meetingsError}</div>}
            {meetingsNotice&&<div className="attendance-alert success" role="status">{meetingsNotice}</div>}
            {staffRoles.includes(me?.role)&&<form className="meeting-form" onSubmit={createSlot}><label>Start<input type="datetime-local" value={slotStart} onChange={event=>setSlotStart(event.target.value)} required/></label><label>End<input type="datetime-local" value={slotEnd} onChange={event=>setSlotEnd(event.target.value)} required/></label><button className="primary" disabled={meetingsBusy}>Create slot</button></form>}
            <div className="panel-head"><div><h3>Available slots</h3><p>Upcoming parent-teacher meeting slots</p></div><span className="count">{meetingSlots.length} slots</span></div>
            <div className="meeting-grid">{meetingSlots.map(slot=><article className="meeting-card" key={slot.id}><div><b>{new Date(slot.starts_at).toLocaleString(locale)}</b><small>{slot.teacher_name} · {slot.status}</small></div>{me?.role==='parent'?<button className="primary" onClick={()=>bookSlot(slot)} disabled={meetingsBusy||slot.status!=='available'}>Book</button>:<button className="outline-btn" onClick={()=>cancelSlot(slot)} disabled={meetingsBusy||slot.status!=='available'}>Cancel slot</button>}</article>)}{!meetingSlots.length&&<div className="empty small">No meeting slots available.</div>}</div>
            {me?.role==='parent'&&<div className="meeting-booking-form"><label>Student<select value={meetingStudentId} onChange={event=>setMeetingStudentId(event.target.value)}>{linkedStudents.map(link=><option key={link.student_id} value={link.student_id}>{link.student_name}</option>)}</select></label><label>Note<input value={meetingNote} onChange={event=>setMeetingNote(event.target.value)} placeholder="Optional note for the teacher"/></label></div>}
            {['school_admin','principal','teacher','parent'].includes(me?.role)&&<><div className="panel-head"><div><h3>Meeting bookings</h3><p>Requested, confirmed and completed meetings</p></div><span className="count">{meetingBookings.length}</span></div><div className="booking-list">{meetingBookings.map(booking=><article className="booking-row" key={booking.id}><div className="grow"><b>{booking.student_name} · {booking.teacher_name}</b><small>{new Date(booking.starts_at).toLocaleString(locale)} · {booking.status}{booking.parent_note?` · ${booking.parent_note}`:''}</small></div><div className="booking-actions">{staffRoles.includes(me?.role)&&booking.status==='requested'&&<button className="text-btn" onClick={()=>updateBooking(booking,'confirmed')}>Confirm</button>}{staffRoles.includes(me?.role)&&booking.status==='confirmed'&&<button className="text-btn" onClick={()=>updateBooking(booking,'completed')}>Complete</button>}{staffRoles.includes(me?.role)&&booking.status==='confirmed'&&<button className="text-btn" onClick={()=>updateBooking(booking,'no_show')}>No show</button>}{staffRoles.includes(me?.role)&&['requested','confirmed'].includes(booking.status)&&<button className="text-btn" onClick={()=>updateBooking(booking,'rescheduled')}>Reschedule</button>}{['requested','confirmed'].includes(booking.status)&&<button className="text-btn danger" onClick={()=>updateBooking(booking,'cancelled')}>{t('Cancel')}</button>}</div></article>)}{!meetingBookings.length&&<div className="empty small">No meeting bookings yet.</div>}</div></>}
          </>}
        </section>}
        {active==='Timeline'&&<section className="panel timeline-panel">
          {!token?<div className="empty"><History size={30}/><b>Sign in to view student timelines.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {timelineError&&<div className="attendance-alert error" role="alert">{timelineError}</div>}
            <div className="timeline-controls">
              {staffRoles.includes(me?.role)?<label>Student<select value={timelineStudentId} onChange={event=>{setTimelineStudentId(event.target.value);loadTimeline(event.target.value);}}>{students.map(student=><option key={student.id} value={student.id}>{student.full_name}</option>)}</select></label>:<label>Student<select value={timelineStudentId} onChange={event=>{setTimelineStudentId(event.target.value);loadTimeline(event.target.value);}}>{linkedStudents.map(link=><option key={link.student_id} value={link.student_id}>{link.student_name}</option>)}{!linkedStudents.length&&<option value="">No linked students</option>}</select></label>}
              <button className="outline-btn" onClick={()=>loadTimeline(timelineStudentId)} disabled={timelineBusy||!timelineStudentId}>Refresh</button>
            </div>
            {staffRoles.includes(me?.role)&&<form className="timeline-form" onSubmit={addTimelineEvent}><label>{t('Title')}<input value={timelineTitle} onChange={event=>setTimelineTitle(event.target.value)} required/></label><label>Description<input value={timelineDescription} onChange={event=>setTimelineDescription(event.target.value)}/></label><label>Visibility<select value={timelineVisibility} onChange={event=>setTimelineVisibility(event.target.value)}><option value="parent_visible">Parent visible</option><option value="staff_only">Staff only</option></select></label><button className="primary" disabled={timelineBusy||!timelineStudentId}>Add event</button></form>}
            {timelineBusy?<div className="empty small">Loading timeline…</div>:<div className="timeline-list">{timelineEvents.map(event=><article className={`timeline-item ${event.visibility}`} key={event.id}><span className="timeline-dot"/><div><b>{event.title}</b><small>{new Date(event.created_at).toLocaleString(locale)} · {event.event_type} · {event.visibility}</small>{event.description&&<p>{event.description}</p>}</div></article>)}{!timelineEvents.length&&<div className="empty small">No timeline events yet.</div>}</div>}
          </>}
        </section>}
        {active==='Academics'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Building2 size={30}/><b>Sign in to view academics.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {structureError&&<div className="attendance-alert error" role="alert">{structureError}</div>}
            {structureNotice&&<div className="attendance-alert success" role="status">{structureNotice}</div>}
            {!me?<div className="empty small">Loading academic structure…</div>:structureViewRoles.includes(me.role)?<>
              <div className="finance-summary">
                <div className="finance-stat"><small>Campuses</small><b>{campuses.length}</b></div>
                <div className="finance-stat"><small>Active session</small><b>{activeSession?.name || '—'}</b><span>{activeSession?`${activeSession.start_date} → ${activeSession.end_date}`:'No active session'}</span></div>
                <div className="finance-stat"><small>Classes</small><b>{schoolClasses.length}</b></div>
                <div className="finance-stat"><small>Active enrollments</small><b>{enrollments.filter(item=>item.status==='active').length}</b></div>
              </div>
              {structureAdminRoles.includes(me?.role)&&<>
                <form className="academic-form" onSubmit={createCampus}>
                  <label>Campus name<input value={campusName} onChange={event=>setCampusName(event.target.value)} required maxLength={120} placeholder="Main campus"/></label>
                  <label>Code<input value={campusCode} onChange={event=>setCampusCode(event.target.value)} maxLength={40} placeholder="MAIN"/></label>
                  <label>Address<input value={campusAddress} onChange={event=>setCampusAddress(event.target.value)} maxLength={500} placeholder="Optional"/></label>
                  <button className="primary" disabled={structureBusy}>{structureBusy?'Saving…':'Add campus'}</button>
                </form>
                <form className="academic-form" onSubmit={createAcademicSession}>
                  <label>Session name<input value={sessionName} onChange={event=>setSessionName(event.target.value)} required maxLength={80} placeholder="2026-2027"/></label>
                  <label>Start date<input type="date" value={sessionStart} onChange={event=>setSessionStart(event.target.value)} required/></label>
                  <label>End date<input type="date" value={sessionEnd} onChange={event=>setSessionEnd(event.target.value)} required/></label>
                  <button className="primary" disabled={structureBusy}>{structureBusy?'Saving…':'Add session'}</button>
                </form>
                <form className="academic-form" onSubmit={createStructureClass}>
                  <label>Class name<input value={structureClassName} onChange={event=>setStructureClassName(event.target.value)} required maxLength={100} placeholder="Grade 6"/></label>
                  <label>Section<input value={structureClassSection} onChange={event=>setStructureClassSection(event.target.value)} maxLength={50} required/></label>
                  <label>Campus<select value={structureCampusId} onChange={event=>setStructureCampusId(event.target.value)}><option value="">No campus</option>{campuses.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
                  <label>Session<select value={structureSessionId} onChange={event=>setStructureSessionId(event.target.value)}><option value="">No session</option>{academicSessions.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
                  <button className="primary" disabled={structureBusy}>{structureBusy?'Saving…':'Add class'}</button>
                </form>
              </>}
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>Campuses</h3><p>Physical school locations.</p></div></div>
                <div className="academic-list">
                  {campuses.map(item=><article className="academic-card" key={item.id}>
                    <div className="grow"><b>{item.name} {item.code&&<span className="status-pill active">{item.code}</span>}</b><small>{item.address || 'No address recorded'}</small></div>
                    {structureAdminRoles.includes(me?.role)&&<button className="text-btn danger" onClick={()=>archiveCampus(item)} disabled={structureBusy}>{t('Archive')}</button>}
                  </article>)}
                  {!campuses.length&&!structureBusy&&<div className="empty small">No campuses yet. Classes can still exist without a campus.</div>}
                </div>
              </div>
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>Academic sessions</h3><p>One active session at a time.</p></div></div>
                <div className="academic-list">
                  {academicSessions.map(item=><article className="academic-card" key={item.id}>
                    <div className="grow"><b>{item.name} <span className={`status-pill ${item.status}`}>{item.status}</span></b><small>{item.start_date} → {item.end_date}</small></div>
                    {structureAdminRoles.includes(me?.role)&&<button className="text-btn danger" onClick={()=>archiveAcademicSession(item)} disabled={structureBusy}>{t('Archive')}</button>}
                  </article>)}
                  {!academicSessions.length&&!structureBusy&&<div className="empty small">No active academic session yet.</div>}
                </div>
              </div>
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>Classes</h3><p>Sections grouped by campus and session.</p></div></div>
                <div className="academic-list">
                  {schoolClasses.map(item=><article className="academic-card" key={item.id}>
                    <div className="grow"><b>{item.name} · {item.section}</b><small>{item.campus_name || 'No campus'}{item.academic_session_name?` · ${item.academic_session_name}`:''}</small></div>
                  </article>)}
                  {!schoolClasses.length&&!structureBusy&&<div className="empty small">No classes yet.</div>}
                </div>
              </div>
              {structureAdminRoles.includes(me?.role)&&<div className="academic-subpanel">
                <div className="panel-head"><div><h3>Enroll students</h3><p>Enrollment sets the student's current class.</p></div></div>
                <form className="academic-form" onSubmit={submitEnrollments}>
                  <label>Session<select value={enrollmentSessionId} onChange={event=>setEnrollmentSessionId(event.target.value)} required>{academicSessions.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}{!academicSessions.length&&<option value="">No active session</option>}</select></label>
                  <label>{t('Class')}<select value={enrollmentClassId} onChange={event=>setEnrollmentClassId(event.target.value)} required>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}{!schoolClasses.length&&<option value="">{t('No classes')}</option>}</select></label>
                  <div className="wide enroll-picker">
                    <span className="field-label">Students ({enrollmentStudentIds.length} selected)</span>
                    <div className="enroll-options">
                      {students.filter(student=>student.status==='active').map(student=><label className="enroll-option" key={student.id}><input type="checkbox" checked={enrollmentStudentIds.includes(student.id)} onChange={()=>toggleEnrollmentStudent(student.id)}/><span>{student.full_name}<small>{student.admission_number}</small></span></label>)}
                      {!students.length&&<small>No students available.</small>}
                    </div>
                  </div>
                  <button className="primary" disabled={structureBusy||!enrollmentStudentIds.length||!enrollmentClassId||!enrollmentSessionId}>{structureBusy?'Enrolling…':'Enroll selected'}</button>
                </form>
              </div>}
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>Enrollments</h3><p>Current and historical student placements.</p></div><button className="outline-btn" onClick={()=>loadAcademics()} disabled={structureBusy}>Refresh</button></div>
                <div className="academic-controls">
                  <label>Session<select value={enrollmentFilterSession} onChange={event=>setEnrollmentFilterSession(event.target.value)}><option value="">All sessions</option>{academicSessions.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
                  <label>{t('Class')}<select value={enrollmentFilterClass} onChange={event=>setEnrollmentFilterClass(event.target.value)}><option value="">All classes</option>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}</select></label>
                </div>
                <div className="academic-list">
                  {structureEnrollmentRows.map(item=><article className="academic-card" key={item.id}>
                    <div className="grow"><b>{item.student_name} <span className={`status-pill ${item.status==='active'?'approved':'rejected'}`}>{item.status}</span></b><small>{item.class_label} · {item.academic_session_name}{item.admission_number?` · ${item.admission_number}`:''}</small></div>
                    {structureAdminRoles.includes(me?.role)&&item.status==='active'&&<button className="text-btn danger" onClick={()=>withdrawEnrollment(item)} disabled={structureBusy}>Withdraw</button>}
                  </article>)}
                  {!structureEnrollmentRows.length&&!structureBusy&&<div className="empty small">No enrollments match these filters.</div>}
                </div>
              </div>
            </>:<>
              <div className="academic-controls">
                <label>Student<select value={structureStudentId} onChange={event=>changeStructureStudent(event.target.value)} disabled={structureBusy}>{structureStudentOptions.map(student=><option key={student.id} value={student.id}>{student.name}</option>)}{!structureStudentOptions.length&&<option value="">{structureBusy?'Loading…':'No linked students'}</option>}</select></label>
                <button className="outline-btn" onClick={()=>loadAcademics()} disabled={structureBusy||!structureStudentId}>Refresh</button>
              </div>
              <div className="academic-list">
                {(structureMyEnrollments||[]).map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.class_label} <span className={`status-pill ${item.status==='active'?'approved':'rejected'}`}>{item.status}</span></b><small>{item.academic_session_name}{item.enrolled_at?` · enrolled ${new Date(item.enrolled_at).toLocaleDateString()}`:''}</small></div>
                </article>)}
                {!(structureMyEnrollments||[]).length&&<div className="empty small">{structureBusy?'Loading…':'No enrollment records yet.'}</div>}
              </div>
            </>}
          </>}
        </section>}
        {active==='Guardians'&&<section className="panel academic-panel">
          {!token?<div className="empty"><UserCheck size={30}/><b>Sign in to view guardian links.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {guardianError&&<div className="attendance-alert error" role="alert">{guardianError}</div>}
            {guardianNotice&&<div className="attendance-alert success" role="status">{guardianNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Verified links</small><b>{guardianLinks.filter(item=>item.verification_status==='verified').length}</b></div>
              <div className="finance-stat"><small>Awaiting approval</small><b>{guardianPendingCount}</b></div>
              <div className="finance-stat"><small>Students covered</small><b>{new Set(guardianLinks.filter(item=>item.verification_status==='verified').map(item=>item.student_id)).size}</b></div>
              <div className="finance-stat"><small>Total links</small><b>{guardianLinks.length}</b></div>
            </div>
            {me?.role==='school_admin'&&<form className="academic-form" onSubmit={createGuardianLink}>
              <label>Parent<select value={guardianParentId} onChange={event=>setGuardianParentId(event.target.value)} required>{guardianParents.map(item=><option key={item.id} value={item.id}>{item.full_name} · {item.email}</option>)}{!guardianParents.length&&<option value="">No parent accounts</option>}</select></label>
              <label>Student<select value={guardianStudentId} onChange={event=>setGuardianStudentId(event.target.value)} required>{students.map(item=><option key={item.id} value={item.id}>{item.full_name} · {item.admission_number}</option>)}{!students.length&&<option value="">No students</option>}</select></label>
              <label>Relationship<input value={guardianRelationship} onChange={event=>setGuardianRelationship(event.target.value)} maxLength={40} placeholder="guardian"/></label>
              <button className="primary" disabled={guardianBusy||!guardianParentId||!guardianStudentId}>{guardianBusy?'Saving…':'Add guardian link'}</button>
            </form>}
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Guardian links</h3><p>{me?.role==='parent'?'Students linked to your account.':'Parent verification for student records.'}</p></div><button className="outline-btn" onClick={()=>loadGuardians()} disabled={guardianBusy}>Refresh</button></div>
              <div className="academic-controls">
                <label>{t('Status')}<select value={guardianStatusFilter} onChange={event=>setGuardianStatusFilter(event.target.value)}><option value="">All links</option><option value="pending">Pending</option><option value="verified">Verified</option><option value="rejected">Rejected</option><option value="revoked">Revoked</option></select></label>
              </div>
              <div className="academic-list">
                {guardianRows.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.student_name} <span className={`status-pill ${item.verification_status}`}>{item.verification_status}</span></b><small>{item.parent_name} · {item.parent_email} · {item.relationship_label}</small><small>{item.student_class_name||'Unassigned'}{item.student_admission_number?` · ${item.student_admission_number}`:''}</small></div>
                  {me?.role==='school_admin'&&<div className="guardian-actions">
                    {item.verification_status==='pending'&&<><button className="text-btn" onClick={()=>reviewGuardianLink(item,'approve')} disabled={guardianBusy}>Approve</button><button className="text-btn danger" onClick={()=>reviewGuardianLink(item,'reject')} disabled={guardianBusy}>Reject</button></>}
                    {item.verification_status==='verified'&&<button className="text-btn danger" onClick={()=>reviewGuardianLink(item,'revoke')} disabled={guardianBusy}>Revoke</button>}
                  </div>}
                </article>)}
                {!guardianRows.length&&<div className="empty small">{guardianBusy?'Loading…':'No guardian links match this filter.'}</div>}
              </div>
            </div>
          </>}
        </section>}
        {active==='Teachers'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Users size={30}/><b>Sign in to view the teacher workspace.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:!structureViewRoles.includes(me?.role)?<div className="empty"><Users size={30}/><b>Teacher workspace is for school staff.</b><span>Parents and students can follow classes from Academics and Homework.</span></div>:<>
            {teacherError&&<div className="attendance-alert error" role="alert">{teacherError}</div>}
            {teacherNotice&&<div className="attendance-alert success" role="status">{teacherNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Assigned teachers</small><b>{new Set(teacherAssignments.map(item=>item.teacher_user_id)).size}</b></div>
              <div className="finance-stat"><small>Active assignments</small><b>{teacherAssignments.filter(item=>item.status==='active').length}</b></div>
              <div className="finance-stat"><small>Classes covered</small><b>{new Set(teacherAssignments.map(item=>item.class_id)).size}</b></div>
              <div className="finance-stat"><small>Students in workspace</small><b>{teacherWorkspace?.stats?.students??0}</b></div>
            </div>
            {me?.role==='school_admin'&&<form className="academic-form" onSubmit={createTeacherAssignment}>
              <label>Teacher<select value={teacherUserId} onChange={event=>setTeacherUserId(event.target.value)} required>{teacherUsers.map(item=><option key={item.id} value={item.id}>{item.full_name} · {item.email}</option>)}{!teacherUsers.length&&<option value="">No teacher accounts</option>}</select></label>
              <label>{t('Class')}<select value={teacherClassId} onChange={event=>changeTeacherClass(event.target.value)} required>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}{!schoolClasses.length&&<option value="">{t('No classes')}</option>}</select></label>
              <label>Subject<select value={teacherSubjectId} onChange={event=>setTeacherSubjectId(event.target.value)}><option value="">All subjects</option>{teacherSubjectOptions.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
              <button className="primary" disabled={teacherBusy||!teacherUserId||!teacherClassId}>{teacherBusy?'Saving…':'Assign teacher'}</button>
            </form>}
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Class assignments</h3><p>{me?.role==='teacher'?'Classes and subjects assigned to you.':'Teachers assigned to classes and subjects.'}</p></div><div className="guardian-actions"><label className="inline-check"><input type="checkbox" checked={teacherIncludeArchived} onChange={event=>{setTeacherIncludeArchived(event.target.checked);loadTeachers(event.target.checked);}}/> Include archived</label><button className="outline-btn" onClick={()=>loadTeachers()} disabled={teacherBusy}>Refresh</button></div></div>
              <div className="academic-list">
                {teacherAssignments.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.teacher_name} <span className={`status-pill ${item.status}`}>{item.status}</span></b><small>{item.teacher_email||'—'}</small><small>{item.class_label}{item.subject_name?` · ${item.subject_name}`:' · all subjects'}</small></div>
                  {me?.role==='school_admin'&&item.status==='active'&&<button className="text-btn danger" onClick={()=>archiveTeacherAssignment(item)} disabled={teacherBusy}>{t('Archive')}</button>}
                </article>)}
                {!teacherAssignments.length&&<div className="empty small">{teacherBusy?'Loading…':'No teacher assignments yet.'}</div>}
              </div>
            </div>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{me?.role==='teacher'?'My workspace':'Teacher workspace'}</h3><p>Assigned classes, rosters and workload.</p></div>{me?.role!=='teacher'&&<div className="guardian-actions"><select value={teacherWorkspaceId} onChange={event=>viewTeacherWorkspace(event.target.value)}><option value="">Select teacher</option>{(me?.role==='school_admin'?teacherUsers:Object.values(teacherAssignments.reduce((acc,item)=>{if(!acc[item.teacher_user_id])acc[item.teacher_user_id]={id:item.teacher_user_id,full_name:item.teacher_name,email:item.teacher_email};return acc;},{}))).map(item=><option key={item.id} value={item.id}>{item.full_name||item.email}</option>)}</select></div>}</div>
              {teacherWorkspace?<>
                <div className="finance-summary">
                  <div className="finance-stat"><small>Teacher</small><b>{teacherWorkspace.teacher.full_name||'—'}</b></div>
                  <div className="finance-stat"><small>Assigned classes</small><b>{teacherWorkspace.stats.assigned_classes}</b></div>
                  <div className="finance-stat"><small>Students</small><b>{teacherWorkspace.stats.students}</b></div>
                  <div className="finance-stat"><small>Homework / exams</small><b>{teacherWorkspace.stats.homework} / {teacherWorkspace.stats.exams}</b></div>
                </div>
                <div className="academic-list">
                  {teacherWorkspace.classes.map(cls=><article className="academic-card" key={cls.id}>
                    <div className="grow"><b>{cls.class_label}</b><small>{cls.students.length} student(s){cls.subjects.length?` · ${cls.subjects.join(', ')}`:''}</small>{cls.students.length?<ul className="roster-list">{cls.students.map(student=><li key={student.id}>{student.full_name} <span>{student.admission_number}</span></li>)}</ul>:<small>No enrolled students yet.</small>}</div>
                  </article>)}
                  {!teacherWorkspace.classes.length&&<div className="empty small">No active class assignments for this teacher.</div>}
                </div>
              </>:<div className="empty small">{teacherBusy?'Loading workspace…':'Select a teacher to view their workspace.'}</div>}
            </div>
          </>}
        </section>}
        {active==='Users'&&<section className="panel academic-panel">
          {!token?<div className="empty"><UserCog size={30}/><b>Sign in to manage users.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:me?.role!=='school_admin'?<div className="empty"><UserCog size={30}/><b>User management is for school administrators.</b><span>Teachers, parents and students can use their own workspace screens.</span></div>:<>
            {userError&&<div className="attendance-alert error" role="alert">{userError}</div>}
            {userNotice&&<div className="attendance-alert success" role="status">{userNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Total accounts</small><b>{userList.length}</b></div>
              <div className="finance-stat"><small>Active</small><b>{userList.filter(item=>item.status==='active').length}</b></div>
              <div className="finance-stat"><small>Suspended</small><b>{userList.filter(item=>item.status==='suspended').length}</b></div>
              <div className="finance-stat"><small>Archived</small><b>{userList.filter(item=>item.status==='archived').length}</b></div>
            </div>
            <form className="academic-form" onSubmit={createUserForm}>
              <label>{t('Email')}<input type="email" value={userEmail} onChange={event=>setUserEmail(event.target.value)} required placeholder="name@example.com" /></label>
              <label>Full name<input value={userFullName} onChange={event=>setUserFullName(event.target.value)} required placeholder="Display name" /></label>
              <label>{t('Role')}<select value={userRole} onChange={event=>setUserRole(event.target.value)}>{manageableRoles.map(role=><option key={role} value={role}>{role}</option>)}</select></label>
              <label>Temporary password<input type="password" value={userPassword} onChange={event=>setUserPassword(event.target.value)} required minLength={10} placeholder="At least 10 characters" /></label>
              <button className="primary" disabled={userBusy||!userEmail.trim()||!userFullName.trim()||userPassword.length<10}>{userBusy?'Saving…':'Create user'}</button>
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>School accounts</h3><p>Manage roles and membership status. Suspended or archived accounts lose access immediately.</p></div><div className="guardian-actions"><select value={userFilterRole} onChange={event=>{setUserFilterRole(event.target.value);loadUsers({role:event.target.value});}}><option value="">All roles</option>{['school_admin','principal','teacher','parent','student','accountant','receptionist'].map(role=><option key={role} value={role}>{role}</option>)}</select><select value={userFilterStatus} onChange={event=>{setUserFilterStatus(event.target.value);loadUsers({status:event.target.value});}}><option value="">All statuses</option><option value="active">active</option><option value="suspended">suspended</option><option value="archived">archived</option></select><label className="inline-check"><input type="checkbox" checked={userIncludeInactive} onChange={event=>{setUserIncludeInactive(event.target.checked);loadUsers({includeInactive:event.target.checked});}}/> Include inactive</label><button className="outline-btn" onClick={()=>loadUsers()} disabled={userBusy}>Refresh</button></div></div>
              <div className="academic-list">
                {userList.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.full_name} <span className={`status-pill ${item.role==='school_admin'||item.role==='principal'?'verified':item.role}`}>{item.role}</span> <span className={`status-pill ${item.status}`}>{item.status}</span>{item.id===me?.id?' · you':''}</b><small>{item.email}{item.created_at?` · joined ${new Date(item.created_at).toLocaleDateString()}`:''}</small></div>
                  <div className="guardian-actions">
                    <button className="text-btn" onClick={()=>startUserEdit(item)} disabled={userBusy}>{t('Edit')}</button>
                    {item.id!==me?.id&&item.status==='active'&&<><button className="text-btn danger" onClick={()=>changeUserStatus(item,'suspended')} disabled={userBusy}>Suspend</button><button className="text-btn danger" onClick={()=>changeUserStatus(item,'archived')} disabled={userBusy}>{t('Archive')}</button></>}
                    {item.id!==me?.id&&item.status==='suspended'&&<><button className="text-btn" onClick={()=>changeUserStatus(item,'active')} disabled={userBusy}>Restore</button><button className="text-btn danger" onClick={()=>changeUserStatus(item,'archived')} disabled={userBusy}>{t('Archive')}</button></>}
                    {item.id!==me?.id&&item.status==='archived'&&<button className="text-btn" onClick={()=>changeUserStatus(item,'active')} disabled={userBusy}>Restore</button>}
                    {item.id!==me?.id&&<button className="text-btn danger" onClick={()=>resetUserMfa(item)} disabled={userBusy||userMfaResetting===item.id}>{userMfaResetting===item.id?t('Working…'):t('Reset MFA')}</button>}
                  </div>
                </article>)}
                {!userList.length&&<div className="empty small">{userBusy?'Loading…':'No accounts match these filters.'}</div>}
              </div>
            </div>
            {userEdit&&<div className="academic-subpanel">
              <div className="panel-head"><div><h3>Edit account</h3><p>Role or status changes are audited and take effect on the next request.</p></div><button className="text-btn" onClick={()=>setUserEdit(null)}>{t('Close')}</button></div>
              <form className="academic-form" onSubmit={saveUserEdit}>
                <label>Full name<input value={userEdit.full_name} onChange={event=>setUserEdit({...userEdit, full_name:event.target.value})} required /></label>
                <label>{t('Role')}<select value={userEdit.role} onChange={event=>setUserEdit({...userEdit, role:event.target.value})} disabled={!userEdit.editableRole}>{userEdit.editableRole?manageableRoles.map(role=><option key={role} value={role}>{role}</option>):<option value={userEdit.role}>{userEdit.role}</option>}</select></label>
                <label>{t('Status')}<select value={userEdit.status} onChange={event=>setUserEdit({...userEdit, status:event.target.value})} disabled={userEdit.self}>{['active','suspended','archived'].map(status=><option key={status} value={status}>{status}</option>)}</select></label>
                <button className="primary" disabled={userBusy||!userEdit.full_name.trim()}>{userBusy?'Saving…':'Save changes'}</button>
              </form>
            </div>}
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Bulk CSV import</h3><p>One row per account: email, full name, role, temporary password.</p></div></div>
              <form className="academic-form" onSubmit={importUsersForm}>
                <label className="wide">CSV rows<textarea value={userImportText} onChange={event=>setUserImportText(event.target.value)} rows={4} placeholder={'email,full_name,role,password\nteacher1@example.com,Teacher One,teacher,SecurePassword123!'} /></label>
                <button className="primary" disabled={userBusy||!userImportText.trim()}>{userBusy?'Importing…':'Import users'}</button>
              </form>
              {userImportResults&&<div className="academic-list">
                <div className="finance-summary">
                  <div className="finance-stat"><small>Created</small><b>{userImportResults.created}</b></div>
                  <div className="finance-stat"><small>Failed</small><b>{userImportResults.failed}</b></div>
                </div>
                {userImportResults.results.map(row=><article className="academic-card" key={`${row.row}-${row.email}`}>
                  <div className="grow"><b>Row {row.row} <span className={`status-pill ${row.status==='created'?'active':'rejected'}`}>{row.status}</span></b><small>{row.email}{row.error?` · ${row.error}`:''}</small></div>
                </article>)}
              </div>}
            </div>
          </>}
        </section>}
        {active==='Audit Log'&&<section className="panel academic-panel">
          {!token?<div className="empty"><ScrollText size={30}/><b>Sign in to view audit logs.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:me?.role!=='school_admin'?<div className="empty"><ScrollText size={30}/><b>Audit logs are for school administrators.</b><span>Account and lifecycle changes are recorded for school administrators.</span></div>:<>
            {auditError&&<div className="attendance-alert error" role="alert">{auditError}</div>}
            {auditNotice&&<div className="attendance-alert success" role="status">{auditNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Matching events</small><b>{auditTotal}</b></div>
              <div className="finance-stat"><small>Showing</small><b>{auditItems.length}</b></div>
              <div className="finance-stat"><small>Page</small><b>{Math.floor(auditOffset/25)+1}</b></div>
            </div>
            <form className="academic-form" onSubmit={applyAuditFilters}>
              <label>Action<input value={auditFilterAction} onChange={event=>setAuditFilterAction(event.target.value)} placeholder="user.updated" /></label>
              <label>Resource type<input value={auditFilterResource} onChange={event=>setAuditFilterResource(event.target.value)} placeholder="user" /></label>
              <label>{t('Search')}<input value={auditFilterQuery} onChange={event=>setAuditFilterQuery(event.target.value)} placeholder="Actor, action or resource id" /></label>
              <label>From<input type="date" value={auditFilterFrom} onChange={event=>setAuditFilterFrom(event.target.value)} /></label>
              <label>To<input type="date" value={auditFilterTo} onChange={event=>setAuditFilterTo(event.target.value)} /></label>
              <div className="guardian-actions">
                <button className="primary" disabled={auditBusy}>{auditBusy?'Searching…':'Search'}</button>
                <button className="outline-btn" type="button" onClick={resetAuditFilters} disabled={auditBusy}>Reset</button>
              </div>
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Audit trail</h3><p>Newest first. Password, token, secret and credential fields are redacted in listings and exports.</p></div><button className="outline-btn" onClick={exportAuditLogs} disabled={auditExporting||auditBusy}>{auditExporting?'Exporting…':'Export CSV'}</button></div>
              <div className="academic-list">
                {auditItems.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow">
                    <b>{item.action} <span className={`status-pill ${item.resource_type==='user'?'verified':'teacher'}`}>{item.resource_type}</span></b>
                    <small>{item.created_at?new Date(item.created_at).toLocaleString(locale):'Unknown time'} · {item.actor?`${item.actor.full_name} (${item.actor.email})`:'System'} · {item.resource_id||'no resource id'}{item.ip_address?` · ${item.ip_address}`:''}</small>
                    {Object.keys(item.metadata||{}).length>0&&<pre className="audit-meta">{JSON.stringify(item.metadata, null, 2)}</pre>}
                  </div>
                </article>)}
                {!auditItems.length&&<div className="empty small">{auditBusy?'Loading…':'No audit events match these filters.'}</div>}
              </div>
              <div className="guardian-actions">
                <button className="outline-btn" onClick={()=>loadAuditLogs(Math.max(0, auditOffset-25))} disabled={auditBusy||auditOffset===0}>Previous</button>
                <button className="outline-btn" onClick={()=>loadAuditLogs(auditOffset+25)} disabled={auditBusy||auditOffset+auditItems.length>=auditTotal}>Next</button>
              </div>
            </div>
          </>}
        </section>}
        {active==='Delegations'&&<section className="panel academic-panel">
          {!token?<div className="empty"><KeyRound size={30}/><b>Sign in to view delegations.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:me?.role!=='school_admin'?<>
            <div className="empty small"><KeyRound size={26}/><b>Your delegated permissions</b><span>School administrators can grant temporary, scoped permissions. Ask an administrator if you need one.</span></div>
            <div className="finance-summary">
              <div className="finance-stat"><small>Active permissions</small><b>{delegationMine.permissions.length}</b></div>
              <div className="finance-stat"><small>Records</small><b>{delegationMine.items.length}</b></div>
            </div>
            <div className="academic-list">
              {delegationMine.items.map(item=><article className="academic-card" key={item.id}>
                <div className="grow"><b>{item.permission_code} <span className={`status-pill ${item.status==='active'?'active':item.status}`}>{item.status}</span></b><small>{item.reason||'No reason recorded'}{item.expires_at?` · expires ${new Date(item.expires_at).toLocaleString(locale)}`:''} · granted by {item.grantor?.full_name||'administrator'}</small></div>
              </article>)}
              {!delegationMine.items.length&&<div className="empty small">{delegationBusy?'Loading…':'No delegated permissions yet.'}</div>}
            </div>
          </>:<>
            {delegationError&&<div className="attendance-alert error" role="alert">{delegationError}</div>}
            {delegationNotice&&<div className="attendance-alert success" role="status">{delegationNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Active delegations</small><b>{delegations.filter(item=>item.status==='active').length}</b></div>
              <div className="finance-stat"><small>Expired</small><b>{delegations.filter(item=>item.status==='expired').length}</b></div>
              <div className="finance-stat"><small>Revoked</small><b>{delegations.filter(item=>item.status==='revoked').length}</b></div>
              <div className="finance-stat"><small>Permission codes</small><b>{delegationPermissions.length}</b></div>
            </div>
            <form className="academic-form" onSubmit={grantDelegation}>
              <label>Grant to<select value={delegationGrantee} onChange={event=>setDelegationGrantee(event.target.value)} required>{delegationUsers.map(item=><option key={item.id} value={item.id}>{item.full_name} · {item.role} · {item.email}</option>)}</select></label>
              <label>Permission<select value={delegationPermission} onChange={event=>setDelegationPermission(event.target.value)} required>{delegationPermissions.map(item=><option key={item.code} value={item.code}>{item.code}</option>)}</select></label>
              <label>Expires (optional)<input type="datetime-local" value={delegationExpiry} onChange={event=>setDelegationExpiry(event.target.value)} /></label>
              <label>Reason<input value={delegationReason} onChange={event=>setDelegationReason(event.target.value)} required minLength={3} placeholder="Why is this access needed?" /></label>
              <button className="primary" disabled={delegationBusy||!delegationGrantee||delegationReason.trim().length<3}>{delegationBusy?'Saving…':'Grant permission'}</button>
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Active and past delegations</h3><p>Granted at school scope. Expired and revoked permissions stop working on the next request.</p></div><button className="outline-btn" onClick={loadDelegations} disabled={delegationBusy}>Refresh</button></div>
              <div className="academic-list">
                {delegations.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow">
                    <b>{item.permission_code} <span className={`status-pill ${item.status==='active'?'active':item.status}`}>{item.status}</span></b>
                    <small>For {item.grantee?`${item.grantee.full_name} (${item.grantee.email})`:'removed user'} · granted by {item.grantor?.full_name||'administrator'} · scope {item.scope_type}{item.expires_at?` · expires ${new Date(item.expires_at).toLocaleString(locale)}`:' · no expiry'}</small>
                    <small>Reason: {item.reason||'not recorded'}{item.revoked_at?` · revoked ${new Date(item.revoked_at).toLocaleString(locale)}`:''}</small>
                  </div>
                  {item.status!=='revoked'&&<button className="text-btn danger" onClick={()=>revokeDelegation(item)} disabled={delegationBusy}>Revoke</button>}
                </article>)}
                {!delegations.length&&<div className="empty small">{delegationBusy?'Loading…':'No delegations yet.'}</div>}
              </div>
            </div>
          </>}
        </section>}
        {active==='Roles'&&<section className="panel academic-panel">
          {!token?<div className="empty"><ShieldCheck size={30}/><b>Sign in to view roles.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:me?.role!=='school_admin'?<div className="empty"><ShieldCheck size={30}/><b>Role management is for school administrators.</b><span>Custom roles grant permission-gated actions; ask an administrator if you need additional access.</span></div>:<>
            {roleError&&<div className="attendance-alert error" role="alert">{roleError}</div>}
            {roleNotice&&<div className="attendance-alert success" role="status">{roleNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Roles</small><b>{roles.length}</b></div>
              <div className="finance-stat"><small>Custom roles</small><b>{roles.filter(item=>!item.is_system).length}</b></div>
              <div className="finance-stat"><small>Permission codes</small><b>{rolePermissionCodes.length}</b></div>
            </div>
            <form className="academic-form" onSubmit={createRole}>
              <label>New role name<input value={roleName} onChange={event=>setRoleName(event.target.value)} required minLength={2} placeholder="e.g. front_desk" /></label>
              <div className="guardian-actions">
                <button className="primary" disabled={roleBusy||roleName.trim().length<2}>{roleBusy?'Saving…':'Create role'}</button>
              </div>
              <div className="role-matrix">
                {rolePermissionCodes.map(code=><label className="inline-check" key={code}><input type="checkbox" checked={roleCreatePermissions.includes(code)} onChange={()=>setRoleCreatePermissions(toggleCode(roleCreatePermissions, code))}/> {code}</label>)}
              </div>
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Permission matrix</h3><p>Custom roles grant permission-gated actions. The school administrator role always keeps every permission and cannot be edited or deleted. Legacy role checks still apply to classic screens.</p></div><button className="outline-btn" onClick={loadRoles} disabled={roleBusy}>Refresh</button></div>
              <div className="academic-list">
                {roles.map(role=><article className="academic-card" key={role.id}>
                  <div className="grow">
                    <b>{role.name} <span className={`status-pill ${role.is_system?'active':'teacher'}`}>{role.is_system?'system':'custom'}</span> <span className="status-pill verified">{role.user_count} assigned</span></b>
                    <div className="role-matrix">
                      {rolePermissionCodes.map(code=><label className="inline-check" key={code}><input type="checkbox" checked={(roleEdits[role.id]||[]).includes(code)} disabled={roleBusy||(role.is_system&&role.name==='school_admin')} onChange={()=>setRoleEdits({...roleEdits, [role.id]:toggleCode(roleEdits[role.id]||[], code)})}/> {code}</label>)}
                    </div>
                  </div>
                  <div className="guardian-actions">
                    {(role.is_system&&role.name==='school_admin')?<small>All permissions</small>:<button className="outline-btn" onClick={()=>saveRolePermissions(role)} disabled={roleBusy}>{t('Save')}</button>}
                    {!role.is_system&&<button className="text-btn danger" onClick={()=>deleteRole(role)} disabled={roleBusy}>{t('Delete')}</button>}
                  </div>
                </article>)}
                {!roles.length&&<div className="empty small">{roleBusy?'Loading…':'No roles found.'}</div>}
              </div>
            </div>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Assign roles</h3><p>Assign a custom or system role to an active member. You cannot change your own assignments or assign the school administrator role.</p></div></div>
              <form className="academic-form" onSubmit={assignRole}>
                <label>Member<select value={roleAssignmentUser} onChange={event=>{setRoleAssignmentUser(event.target.value);loadRoleAssignments(event.target.value);}} required>{roleUserOptions.map(item=><option key={item.id} value={item.id}>{item.full_name} · {item.role} · {item.email}</option>)}</select></label>
                <label>{t('Role')}<select value={roleAssignRole} onChange={event=>setRoleAssignRole(event.target.value)} required>{roles.filter(item=>!(item.is_system&&item.name==='school_admin')).map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
                <button className="primary" disabled={roleBusy||!roleAssignmentUser||!roleAssignRole}>{roleBusy?'Saving…':'Assign role'}</button>
              </form>
              <div className="academic-list">
                {roleAssignments.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.name} <span className={`status-pill ${item.is_system?'active':'teacher'}`}>{item.is_system?'system':'custom'}</span></b><small>{item.permissions.length} permissions</small></div>
                  <button className="text-btn danger" onClick={()=>removeUserRole(item)} disabled={roleBusy}>{t('Remove')}</button>
                </article>)}
                {!roleAssignments.length&&<div className="empty small">Select a member to see their role assignments.</div>}
              </div>
            </div>
          </>}
        </section>}
        {active==='Settings'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Settings size={30}/><b>{t('Sign in to view school settings.')}</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {settingsError&&<div className="attendance-alert error" role="alert">{settingsError}</div>}
            {settingsNotice&&<div className="attendance-alert success" role="status">{settingsNotice}</div>}
            {schoolSettings&&<div className="finance-summary">
              <div className="finance-stat"><small>{t('Timezone')}</small><b>{schoolSettings.timezone}</b></div>
              <div className="finance-stat"><small>{t('Default language')}</small><b>{schoolSettings.default_language.toUpperCase()}</b></div>
              <div className="finance-stat"><small>{t('Complaint SLA')}</small><b>{schoolSettings.complaint_sla_hours}h</b></div>
              <div className="finance-stat"><small>{t('Future attendance')}</small><b>{schoolSettings.attendance_allow_future?t('Allowed'):t('Blocked')}</b></div>
            </div>}
            {me?.role!=='school_admin'&&<div className="empty small"><Settings size={26}/><b>{t('These rules are managed by school administrators.')}</b><span>{t('You can see the policy but not change it.')}</span></div>}
            <form className="academic-form" onSubmit={saveSettings}>
              <label>{t('Timezone')}<input value={settingsDraft.timezone} onChange={event=>setSettingsDraft({...settingsDraft, timezone:event.target.value})} disabled={me?.role!=='school_admin'||settingsBusy} placeholder="Asia/Karachi" required /></label>
              <label>{t('Default language')}<select value={settingsDraft.default_language} onChange={event=>setSettingsDraft({...settingsDraft, default_language:event.target.value})} disabled={me?.role!=='school_admin'||settingsBusy}><option value="en">{t('English')}</option><option value="ur">{t('Urdu')}</option></select></label>
              <label>{t('Complaint SLA (hours)')}<input type="number" min="1" max="720" value={settingsDraft.complaint_sla_hours} onChange={event=>setSettingsDraft({...settingsDraft, complaint_sla_hours:event.target.value})} disabled={me?.role!=='school_admin'||settingsBusy} required /></label>
              <label className="inline-check"><input type="checkbox" checked={settingsDraft.attendance_allow_future} onChange={event=>setSettingsDraft({...settingsDraft, attendance_allow_future:event.target.checked})} disabled={me?.role!=='school_admin'||settingsBusy}/> {t('Allow future-dated attendance')}</label>
              <label className="inline-check"><input type="checkbox" checked={settingsDraft.complaint_rejection_enabled} onChange={event=>setSettingsDraft({...settingsDraft, complaint_rejection_enabled:event.target.checked})} disabled={me?.role!=='school_admin'||settingsBusy}/> {t('Allow complaint rejection')}</label>
              {me?.role==='school_admin'&&<button className="primary" disabled={settingsBusy||!settingsDraft.timezone.trim()||Number(settingsDraft.complaint_sla_hours)<1}>{settingsBusy?t('Saving…'):t('Save settings')}</button>}
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('How these rules are enforced')}</h3><p>{t('The API blocks future attendance unless allowed, marks complaints overdue after the SLA window, and removes the rejected complaint option when rejection is disabled. The default language is applied on sign-in; timezone is used for attendance-day calculations.')}</p></div></div>
            </div>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('Two-step verification (MFA)')}</h3><p>{t('Protect your account with an authenticator app. Recovery codes are shown once.')}</p></div></div>
              {securityMfaError&&<div className="attendance-alert error" role="alert">{t(securityMfaError)}</div>}
              {securityMfaNotice&&<div className="attendance-alert success" role="status">{t(securityMfaNotice)}</div>}
              {(securityMfaStatus?.available===false||securityMfaPolicy?.available===false)&&<div className="attendance-alert error" role="status">{t('Multi-factor authentication is unavailable until database migration 026 is applied')}</div>}
              {securityMfaStatus?.available!==false&&<>
                <div className="finance-summary">
                  <div className="finance-stat"><small>{t('Status:')}</small><b>{securityMfaStatus?.enabled?t('Enabled'):t('Disabled')}</b></div>
                  <div className="finance-stat"><small>{t('MFA policy:')}</small><b>{securityMfaStatus?.policy==='required'?t('Required'):t('Optional')}</b></div>
                  <div className="finance-stat"><small>{t('Recovery codes left')}</small><b>{securityMfaStatus?.recovery_codes_remaining??0}</b></div>
                </div>
                {!securityMfaStatus?.enabled&&!securityMfaSetup&&<button type="button" className="primary" onClick={startSecurityMfaSetup} disabled={securityMfaBusy}>{securityMfaBusy?t('Working…'):t('Set up authenticator app')}</button>}
                {!securityMfaStatus?.enabled&&securityMfaSetup&&<>
                  <div className="mfa-setup">
                    <div className="mfa-qr-wrap"><QrCode value={securityMfaSetup.otpauth_uri} label={t('Authenticator setup QR code')}/></div>
                    <div className="mfa-setup-copy">
                      <p>{t('Scan this code with an authenticator app, or enter the setup key manually.')}</p>
                      <label>{t('Manual setup key')}</label>
                      <code className="mfa-secret">{securityMfaSetup.secret}</code>
                      <small>{securityMfaSetup.account}</small>
                    </div>
                  </div>
                  <form className="academic-form" onSubmit={enableSecurityMfa}>
                    <label>{t('Current password')}<input type="password" autoComplete="current-password" value={securityMfaSetupPassword} onChange={event=>setSecurityMfaSetupPassword(event.target.value)} required /></label>
                    <label>{t('Authentication code')}<input value={securityMfaSetupCode} onChange={event=>setSecurityMfaSetupCode(event.target.value)} required autoComplete="one-time-code" /></label>
                    <button className="primary" type="submit" disabled={securityMfaBusy||!securityMfaSetupPassword||!securityMfaSetupCode.trim()}>{securityMfaBusy?t('Verifying…'):t('Verify and enable')}</button>
                    <button className="outline-btn" type="button" onClick={cancelSecurityMfaSetup} disabled={securityMfaBusy}>{t('Cancel')}</button>
                  </form>
                </>}
                {securityMfaStatus?.enabled&&<>
                  <p className="form-hint">{t('Two-step verification is active for your account.')}</p>
                  <form className="academic-form" onSubmit={regenerateSecurityMfaCodes}>
                    <label>{t('Current password')}<input type="password" autoComplete="current-password" value={securityMfaManagePassword} onChange={event=>setSecurityMfaManagePassword(event.target.value)} required /></label>
                    <label>{t('Authentication code')}<input value={securityMfaManageCode} onChange={event=>setSecurityMfaManageCode(event.target.value)} required autoComplete="one-time-code" /></label>
                    <button className="primary" type="submit" disabled={securityMfaBusy||!securityMfaManagePassword||!securityMfaManageCode.trim()}>{securityMfaBusy?t('Working…'):t('Generate new recovery codes')}</button>
                    <button className="outline-btn danger" type="button" onClick={disableSecurityMfa} disabled={securityMfaBusy||!securityMfaManagePassword||!securityMfaManageCode.trim()}>{t('Turn off two-step verification')}</button>
                  </form>
                </>}
              </>}
              {securityMfaCodes.length>0&&<div className="recovery-box">
                <h3>{t('Your recovery codes')}</h3>
                <p className="form-hint">{t('These single-use codes are shown only once. Store them somewhere safe.')}</p>
                <ul className="recovery-codes">{securityMfaCodes.map(code=><li key={code}><code>{code}</code></li>)}</ul>
                <div className="guardian-actions">
                  <button type="button" className="outline-btn" onClick={copyRecoveryCodes}>{t('Copy recovery codes')}</button>
                  <button type="button" className="outline-btn" onClick={dismissSecurityMfaCodes}>{t('I have saved these codes')}</button>
                </div>
              </div>}
              {me?.role==='school_admin'&&<div className="mfa-policy">
                <div className="panel-head"><div><h3>{t('School MFA policy')}</h3><p>{t('Applies to school admins, principals and accountants. Enrolled accounts always verify a second step.')}</p></div></div>
                {securityMfaPolicyError&&<div className="attendance-alert error" role="alert">{t(securityMfaPolicyError)}</div>}
                {securityMfaPolicyNotice&&<div className="attendance-alert success" role="status">{t(securityMfaPolicyNotice)}</div>}
                <form className="academic-form" onSubmit={saveSecurityMfaPolicy}>
                  <label>{t('Policy')}<select value={securityMfaDraft.policy} onChange={event=>setSecurityMfaDraft({...securityMfaDraft, policy:event.target.value})} disabled={securityMfaPolicyBusy||securityMfaPolicy?.available===false}><option value="optional">{t('Optional')}</option><option value="required">{t('Required for school admins, principals and accountants')}</option></select></label>
                  <label className="checkbox-field"><input type="checkbox" checked={securityMfaDraft.trust_idp_mfa} onChange={event=>setSecurityMfaDraft({...securityMfaDraft, trust_idp_mfa:event.target.checked})} disabled={securityMfaPolicyBusy||securityMfaPolicy?.available===false}/> {t('Trust the identity provider MFA for single sign-on')}</label>
                  <p className="form-hint">{t('When trusted, single sign-on skips the local MFA prompt. Accounts without this trust complete local MFA just like password sign-in.')}</p>
                  <button className="primary" type="submit" disabled={securityMfaPolicyBusy||securityMfaPolicy?.available===false}>{securityMfaPolicyBusy?t('Saving…'):t('Save MFA policy')}</button>
                </form>
              </div>}
            </div>
            {me?.role==='school_admin'&&<div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('IP allow-list')}</h3><p>{t('Restrict school access to approved IP addresses. Disabled by default.')}</p></div></div>
              {ipError&&<div className="attendance-alert error" role="alert">{ipError}</div>}
              {ipNotice&&<div className="attendance-alert success" role="status">{ipNotice}</div>}
              {ipPolicy?.available===false&&<div className="attendance-alert error" role="status">{t('IP allow-list is unavailable until database migration 023 is applied.')}</div>}
              <form className="academic-form" onSubmit={saveIpPolicy}>
                <label className="checkbox-field"><input type="checkbox" checked={ipDraft.enabled} onChange={event=>setIpDraft({...ipDraft, enabled:event.target.checked})} disabled={ipBusy||ipPolicy?.available===false}/> {t('Require an approved IP address')}</label>
                <label className="wide">{t('Approved IP addresses or ranges')}<textarea rows={4} value={ipDraft.entries} onChange={event=>setIpDraft({...ipDraft, entries:event.target.value})} placeholder={"203.0.113.0/24\n198.51.100.10"} disabled={ipBusy||ipPolicy?.available===false}/></label>
                <p className="form-hint">{t('One address or CIDR range per line. Your current IP must be included before you can enable the allow-list.')}</p>
                <p className="form-hint">{ipPolicy?.client_ip?`${t('Your current IP:')} ${ipPolicy.client_ip}${ipPolicy.enabled?` · ${ipPolicy.client_ip_allowed?t('Allowed'):t('Blocked')}`:''}`:t('Your current IP could not be determined.')}</p>
                {ipPolicy&&!ipPolicy.trust_proxy_headers&&<p className="form-hint">{t('Behind a reverse proxy or platform edge, enable TRUST_PROXY_HEADERS on the server so client addresses resolve correctly.')}</p>}
                <button className="primary" disabled={ipBusy||ipPolicy?.available===false}>{ipBusy?t('Saving…'):t('Save IP allow-list')}</button>
              </form>
            </div>}
            {me?.role==='school_admin'&&<div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('Single sign-on (OIDC)')}</h3><p>{t('Let members sign in through your school identity provider. Disabled by default.')}</p></div></div>
              {ssoError&&<div className="attendance-alert error" role="alert">{ssoError}</div>}
              {ssoNotice&&<div className="attendance-alert success" role="status">{ssoNotice}</div>}
              {ssoPolicy?.available===false&&<div className="attendance-alert error" role="status">{t('Single sign-on is unavailable until database migration 024 is applied.')}</div>}
              <form className="academic-form" onSubmit={saveSso}>
                <label className="checkbox-field"><input type="checkbox" checked={ssoDraft.enabled} onChange={event=>setSsoDraft({...ssoDraft, enabled:event.target.checked})} disabled={ssoBusy||ssoPolicy?.available===false}/> {t('Enable single sign-on')}</label>
                <label>{t('Provider label')}<input value={ssoDraft.provider_label} onChange={event=>setSsoDraft({...ssoDraft, provider_label:event.target.value})} disabled={ssoBusy||ssoPolicy?.available===false} placeholder="Google Workspace / Microsoft Entra" maxLength={120}/></label>
                <label>{t('Issuer URL')}<input value={ssoDraft.issuer} onChange={event=>setSsoDraft({...ssoDraft, issuer:event.target.value})} disabled={ssoBusy||ssoPolicy?.available===false} placeholder="https://accounts.example.com" maxLength={500}/></label>
                <label>{t('Client ID')}<input value={ssoDraft.client_id} onChange={event=>setSsoDraft({...ssoDraft, client_id:event.target.value})} disabled={ssoBusy||ssoPolicy?.available===false} maxLength={255}/></label>
                <label>{t('Client secret')}<input type="password" autoComplete="new-password" value={ssoDraft.client_secret} onChange={event=>setSsoDraft({...ssoDraft, client_secret:event.target.value})} disabled={ssoBusy||ssoPolicy?.available===false||ssoDraft.clear_secret} placeholder={ssoPolicy?.has_client_secret?t('Stored secret — leave blank to keep'):''} maxLength={1024}/></label>
                {ssoPolicy?.has_client_secret&&<label className="checkbox-field"><input type="checkbox" checked={ssoDraft.clear_secret} onChange={event=>setSsoDraft({...ssoDraft, clear_secret:event.target.checked})} disabled={ssoBusy||ssoPolicy?.available===false}/> {t('Clear stored client secret')}</label>}
                <p className="form-hint">{t('The client secret is stored encrypted and never shown again.')}</p>
                <label>{t('Scopes')}<input value={ssoDraft.scopes} onChange={event=>setSsoDraft({...ssoDraft, scopes:event.target.value})} disabled={ssoBusy||ssoPolicy?.available===false} maxLength={255}/></label>
                <label className="wide">{t('Allowed email domains')}<textarea rows={3} value={ssoDraft.allowed_domains} onChange={event=>setSsoDraft({...ssoDraft, allowed_domains:event.target.value})} disabled={ssoBusy||ssoPolicy?.available===false} placeholder={"school.edu.pk\nexample.org"}/></label>
                <p className="form-hint">{t('One domain per line. Sign-in is rejected for email addresses outside these domains.')}</p>
                <label>{t('Default role for new users')}<select value={ssoDraft.default_role} onChange={event=>setSsoDraft({...ssoDraft, default_role:event.target.value})} disabled={ssoBusy||ssoPolicy?.available===false}>{(ssoPolicy?.allowed_roles||['student','teacher','parent','accountant','receptionist']).map(role=><option key={role} value={role}>{t(role)}</option>)}</select></label>
                <label className="checkbox-field"><input type="checkbox" checked={ssoDraft.jit_provisioning} onChange={event=>setSsoDraft({...ssoDraft, jit_provisioning:event.target.checked})} disabled={ssoBusy||ssoPolicy?.available===false}/> {t('Create accounts automatically on first sign-in (JIT provisioning)')}</label>
                <p className="form-hint">{t('Redirect URI to register with your identity provider:')} <code>{ssoPolicy?.callback_url||''}</code></p>
                {ssoPolicy?.mock_provider_allowed&&<p className="form-hint">{t('Use issuer mock://local outside production to test the flow without an identity provider.')}</p>}
                <button className="primary" disabled={ssoBusy||ssoPolicy?.available===false}>{ssoBusy?t('Saving…'):t('Save single sign-on')}</button>
              </form>
            </div>}
            {me?.role==='school_admin'&&<div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('SCIM 2.0 provisioning')}</h3><p>{t('Let your identity provider create and deactivate users and groups automatically. Disabled until a token is generated.')}</p></div></div>
              {scimError&&<div className="attendance-alert error" role="alert">{scimError}</div>}
              {scimNotice&&<div className="attendance-alert success" role="status">{scimNotice}</div>}
              {scimPolicy?.available===false&&<div className="attendance-alert error" role="status">{t('SCIM provisioning is unavailable until database migration 025 is applied.')}</div>}
              {scimToken&&<div className="attendance-alert success" role="status">
                <b>{t('New SCIM token')}</b>
                <p className="form-hint">{t('Copy this token now. It is stored only as a hash and cannot be shown again.')}</p>
                <code>{scimToken}</code> <button type="button" className="outline-btn" onClick={copyScimToken}>{t('Copy token')}</button>
              </div>}
              <div className="academic-form">
                <p className="form-hint">{t('SCIM base URL:')} <code>{scimPolicy?.scim_base_url||''}</code></p>
                <p className="form-hint">{scimPolicy?.has_token?`${t('Current token prefix:')} ${scimPolicy.token_prefix}${scimPolicy.token_created_at?` · ${t('Created:')} ${new Date(scimPolicy.token_created_at).toLocaleString(locale)}`:''}`:t('No SCIM token is configured.')}</p>
                <p className="form-hint">{t('Status:')} {scimPolicy?.enabled?t('Enabled'):t('Disabled')}</p>
                <div className="guardian-actions">
                  <button type="button" className="primary" onClick={generateScimToken} disabled={scimBusy||scimPolicy?.available===false}>{scimBusy?t('Working…'):scimPolicy?.has_token?t('Rotate SCIM token'):t('Generate SCIM token')}</button>
                  {scimPolicy?.has_token&&<button type="button" className="outline-btn danger" onClick={revokeScimToken} disabled={scimBusy||scimPolicy?.available===false}>{t('Revoke SCIM token')}</button>}
                </div>
              </div>
            </div>}
          </>}
        </section>}
        {active==='Homework'&&<section className="panel academic-panel">
          {!token?<div className="empty"><BookOpen size={30}/><b>Sign in to view homework.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {homeworkError&&<div className="attendance-alert error" role="alert">{homeworkError}</div>}
            {homeworkNotice&&<div className="attendance-alert success" role="status">{homeworkNotice}</div>}
            {staffRoles.includes(me?.role)?<>
              <form className="academic-form" onSubmit={assignHomework}>
                <label>{t('Class')}<select value={homeworkClassId} onChange={event=>changeHomeworkClass(event.target.value)}>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}</select></label>
                <label>Subject<select value={homeworkSubjectId} onChange={event=>setHomeworkSubjectId(event.target.value)}><option value="">No subject</option>{homeworkSubjects.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
                <label>{t('Title')}<input value={homeworkTitle} onChange={event=>setHomeworkTitle(event.target.value)} required maxLength={180}/></label>
                <label>Due date<input type="date" value={homeworkDueDate} onChange={event=>setHomeworkDueDate(event.target.value)} required/></label>
                <label className="wide">Description<textarea value={homeworkDescription} onChange={event=>setHomeworkDescription(event.target.value)} rows={2} maxLength={5000}/></label>
                <button className="primary" disabled={homeworkBusy||!homeworkClassId}>{homeworkBusy?'Saving…':'Assign homework'}</button>
                {reviewerRoles.includes(me?.role)&&<button type="button" className="outline-btn" onClick={addSubject} disabled={homeworkBusy||!homeworkClassId}>Add subject</button>}
              </form>
              <div className="academic-list">
                {homeworkList.map(item=><article className={`academic-card ${homeworkSelectedId===item.id?'selected':''}`} key={item.id}>
                  <div className="grow"><b>{item.title}</b><small>{item.subject_name||'General'} · due {item.due_date} · {item.submission_count} submission(s)</small>{item.description&&<p>{item.description}</p>}</div>
                  <button className="text-btn" onClick={()=>selectHomework(item)}>View submissions</button>
                </article>)}
                {!homeworkList.length&&!homeworkBusy&&<div className="empty small">No homework assigned for this class yet.</div>}
              </div>
              {homeworkSelectedId&&<div className="academic-subpanel">
                <div className="panel-head"><div><h3>Submissions</h3><p>Review and grade submitted work</p></div><button className="text-btn" onClick={()=>{setHomeworkSelectedId('');setHomeworkSubmissions([]);setHomeworkGradeTarget(null);}}>{t('Close')}</button></div>
                {homeworkSubmissions.map(submission=><article className="academic-card" key={submission.id}>
                  <div className="grow"><b>{submission.student_name}</b><small>{submission.status} · {submission.submitted_at?new Date(submission.submitted_at).toLocaleString(locale):''}</small>{submission.content&&<p>{submission.content}</p>}{submission.grade&&<small className="grade-ok">Grade: {submission.grade}{submission.feedback?` · ${submission.feedback}`:''}</small>}</div>
                  <button className="text-btn" onClick={()=>{setHomeworkGradeTarget(submission);setHomeworkGradeValue(submission.grade||'');setHomeworkGradeFeedback(submission.feedback||'');}}>Grade</button>
                </article>)}
                {!homeworkSubmissions.length&&<div className="empty small">No submissions yet.</div>}
                {homeworkGradeTarget&&<div className="academic-grade">
                  <label>Grade<input value={homeworkGradeValue} onChange={event=>setHomeworkGradeValue(event.target.value)} maxLength={20}/></label>
                  <label>Feedback<input value={homeworkGradeFeedback} onChange={event=>setHomeworkGradeFeedback(event.target.value)} maxLength={2000}/></label>
                  <button className="primary" onClick={()=>gradeHomeworkSubmission(homeworkGradeTarget)} disabled={homeworkBusy}>Save grade</button>
                  <button className="text-btn" onClick={()=>setHomeworkGradeTarget(null)}>{t('Cancel')}</button>
                </div>}
              </div>}
            </>:<>
              <div className="academic-controls">
                <label>Student<select value={homeworkStudentId} onChange={event=>{setHomeworkStudentId(event.target.value);setHomeworkSubmitTarget(null);loadHomework(event.target.value);}}>{homeworkStudentOptions.map(student=><option key={student.id} value={student.id}>{student.name}</option>)}{!homeworkStudentOptions.length&&<option value="">No linked students</option>}</select></label>
                <button className="outline-btn" onClick={()=>loadHomework()} disabled={homeworkBusy||!homeworkStudentId}>Refresh</button>
              </div>
              <div className="academic-list">
                {homeworkList.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.title}</b><small>{item.subject_name||'General'} · due {item.due_date}</small>{item.description&&<p>{item.description}</p>}
                    {item.submission?<small className={item.submission.status==='graded'?'grade-ok':''}>Submitted{item.submission.submitted_at?` ${new Date(item.submission.submitted_at).toLocaleDateString()}`:''}{item.submission.grade?` · Grade: ${item.submission.grade}`:''}{item.submission.feedback?` · ${item.submission.feedback}`:''}</small>:<small>Not submitted</small>}
                  </div>
                  <button className="primary" onClick={()=>{setHomeworkSubmitTarget(item);setHomeworkSubmitContent(item.submission?.content||'');}} disabled={homeworkBusy||!homeworkStudentId}>{item.submission?'Resubmit':'Submit'}</button>
                </article>)}
                {!homeworkList.length&&!homeworkBusy&&<div className="empty small">No homework for this student yet.</div>}
              </div>
              {homeworkSubmitTarget&&<form className="academic-subpanel" onSubmit={submitHomework}>
                <div className="panel-head"><div><h3>Submit homework</h3><p>{homeworkSubmitTarget.title}</p></div><button type="button" className="text-btn" onClick={()=>setHomeworkSubmitTarget(null)}>{t('Close')}</button></div>
                <label>Your answer<textarea value={homeworkSubmitContent} onChange={event=>setHomeworkSubmitContent(event.target.value)} rows={4} maxLength={10000}/></label>
                <button className="primary" disabled={homeworkBusy}>{homeworkBusy?'Submitting…':'Submit homework'}</button>
              </form>}
            </>}
          </>}
        </section>}
        {active==='Exams'&&<section className="panel academic-panel">
          {!token?<div className="empty"><ClipboardList size={30}/><b>Sign in to view exams.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {examError&&<div className="attendance-alert error" role="alert">{examError}</div>}
            {examNotice&&<div className="attendance-alert success" role="status">{examNotice}</div>}
            {staffRoles.includes(me?.role)?<>
              <form className="academic-form" onSubmit={createExam}>
                <label>{t('Class')}<select value={examClassId} onChange={event=>changeExamClass(event.target.value)}>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}</select></label>
                <label>Subject<select value={examSubjectId} onChange={event=>setExamSubjectId(event.target.value)}><option value="">No subject</option>{examSubjects.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
                <label>{t('Title')}<input value={examTitle} onChange={event=>setExamTitle(event.target.value)} required maxLength={180}/></label>
                <label>{t('Date')}<input type="date" value={examDate} onChange={event=>setExamDate(event.target.value)} required/></label>
                <label>Total marks<input type="number" min="1" max="10000" value={examTotalMarks} onChange={event=>setExamTotalMarks(event.target.value)} required/></label>
                <button className="primary" disabled={examBusy||!examClassId}>{examBusy?'Saving…':'Create exam'}</button>
              </form>
              <div className="academic-list">
                {examList.map(item=><article className={`academic-card ${examSelectedId===item.id?'selected':''}`} key={item.id}>
                  <div className="grow"><b>{item.title}</b><small>{item.subject_name||'General'} · {item.exam_date} · total {item.total_marks} · {item.result_count} result(s)</small></div>
                  <span className={`status-pill ${item.status}`}>{item.status}</span>
                  <button className="text-btn" onClick={()=>selectExam(item)}>Record results</button>
                </article>)}
                {!examList.length&&!examBusy&&<div className="empty small">No exams created for this class yet.</div>}
              </div>
              {examSelectedId&&<div className="academic-subpanel">
                <div className="panel-head"><div><h3>{selectedExam?.title||'Exam'} results</h3><p>Enter marks and publish when ready</p></div><button className="text-btn" onClick={()=>{setExamSelectedId('');setExamRoster([]);}}>{t('Close')}</button></div>
                {examRoster.length?<div className="attendance-table-wrap"><table className="attendance-table" aria-label="Exam results"><thead><tr><th>Student</th><th>Marks</th><th>Grade</th><th>Remarks</th></tr></thead><tbody>
                  {examRoster.map(row=><tr key={row.student_id}><td>{row.name}</td><td><input type="number" min="0" max={selectedExam?.total_marks||10000} value={row.marks_obtained} onChange={event=>setExamRoster(current=>current.map(item=>item.student_id===row.student_id?{...item,marks_obtained:event.target.value}:item))}/></td><td><input maxLength="20" value={row.grade} onChange={event=>setExamRoster(current=>current.map(item=>item.student_id===row.student_id?{...item,grade:event.target.value}:item))}/></td><td><input maxLength="2000" value={row.remarks} onChange={event=>setExamRoster(current=>current.map(item=>item.student_id===row.student_id?{...item,remarks:event.target.value}:item))}/></td></tr>)}
                </tbody></table></div>:<div className="empty small">No students in this class.</div>}
                <div className="academic-actions"><button className="primary" onClick={saveExamResults} disabled={examBusy||!examRoster.length}>Save results</button><button className="outline-btn" onClick={publishExam} disabled={examBusy||selectedExam?.status==='published'}>{selectedExam?.status==='published'?'Published':'Publish results'}</button></div>
              </div>}
            </>:<>
              <div className="academic-controls">
                <label>Student<select value={examStudentId} onChange={event=>{setExamStudentId(event.target.value);loadExams(event.target.value);}}>{examStudentOptions.map(student=><option key={student.id} value={student.id}>{student.name}</option>)}{!examStudentOptions.length&&<option value="">No linked students</option>}</select></label>
                <button className="outline-btn" onClick={()=>loadExams()} disabled={examBusy||!examStudentId}>Refresh</button>
              </div>
              <div className="academic-list">
                {examStudentResults.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.title}</b><small>{item.subject_name||'General'} · {item.exam_date} · total {item.total_marks}</small>
                    {item.result?<small className="grade-ok">Marks: {item.result.marks_obtained}/{item.total_marks}{item.result.grade?` · Grade: ${item.result.grade}`:''}{item.result.remarks?` · ${item.result.remarks}`:''}</small>:<small>Result not recorded yet.</small>}
                  </div>
                </article>)}
                {!examStudentResults.length&&!examBusy&&<div className="empty small">No published exam results yet.</div>}
              </div>
            </>}
          </>}
        </section>}
        {active==='Announcements'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Megaphone size={30}/><b>{t('Sign in to view announcements.')}</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {announcementError&&<div className="attendance-alert error" role="alert">{announcementError}</div>}
            {announcementNotice&&<div className="attendance-alert success" role="status">{announcementNotice}</div>}
            {staffRoles.includes(me?.role)&&<form className="academic-form" onSubmit={createAnnouncement}>
              <label>{t('Title')}<input value={announcementTitle} onChange={event=>setAnnouncementTitle(event.target.value)} required maxLength={180}/></label>
              <label>{t('Audience')}<select value={effectiveAudience} onChange={event=>setAnnouncementAudience(event.target.value)} disabled={!announcementCanSchool}><option value="school">{t('School-wide')}</option><option value="class">{t('Class')}</option></select></label>
              {effectiveAudience==='class'&&<label>{t('Class')}<select value={announcementClassId} onChange={event=>setAnnouncementClassId(event.target.value)}>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}{!schoolClasses.length&&<option value="">{t('No classes')}</option>}</select></label>}
              <label>{t('Priority')}<select value={announcementPriority} onChange={event=>setAnnouncementPriority(event.target.value)}><option value="normal">{t('Normal')}</option><option value="urgent">{t('Urgent')}</option></select></label>
              <label>{t('Expires on')}<input type="date" value={announcementExpires} onChange={event=>setAnnouncementExpires(event.target.value)}/></label>
              <label className="wide">{t('Message')}<textarea value={announcementBody} onChange={event=>setAnnouncementBody(event.target.value)} rows={3} maxLength={5000} required/></label>
              <label className="checkbox-field"><input type="checkbox" checked={announcementPublishNow} onChange={event=>setAnnouncementPublishNow(event.target.checked)}/> {t('Publish immediately')}</label>
              <button className="primary" disabled={announcementBusy||!schoolClasses.length}>{announcementBusy?t('Saving…'):(announcementPublishNow?t('Publish announcement'):t('Save draft'))}</button>
            </form>}
            {announcementCanSchool&&deliveryStatus&&<div className="delivery-bar">
              <div><b>{t('External delivery')}</b><small>{deliveryStatus.available?`${deliveryStatus.provider} · ${(deliveryStatus.channels||[]).join(', ')||'no channels'}`:t('Disabled (in-app only). Configure a provider to enable email, SMS, WhatsApp or push delivery.')}</small></div>
              {deliveryStatus.available&&<button className="outline-btn" onClick={dispatchDeliveries} disabled={deliveryBusy}>{deliveryBusy?t('Sending…'):t('Send pending deliveries')}</button>}
            </div>}
            <div className="academic-list">
              {announcements.map(item=><article className={`academic-card announcement-card ${item.priority==='urgent'?'urgent':''}`} key={item.id}>
                <div className="grow"><b>{item.title}{item.priority==='urgent'&&<span className="status-pill rejected">{t('Urgent')}</span>}{!staffRoles.includes(me?.role)&&!item.read&&<span className="status-pill pending">{t('New')}</span>}</b><small>{item.audience==='school'?t('School-wide'):(item.class_label||t('Class'))} · {item.status}{item.expires_on?` · ${t('until {date}',{date:item.expires_on})}`:''} · {new Date(item.created_at).toLocaleString(locale)}</small><p>{item.body}</p></div>
                <div className="announcement-actions">
                  {!staffRoles.includes(me?.role)&&!item.read&&<button className="text-btn" onClick={()=>readAnnouncement(item)}>{t('Mark read')}</button>}
                  {staffRoles.includes(me?.role)&&item.status==='draft'&&<button className="text-btn" onClick={()=>publishAnnouncement(item)}>{t('Publish')}</button>}
                  {staffRoles.includes(me?.role)&&item.status!=='archived'&&<button className="text-btn danger" onClick={()=>archiveAnnouncement(item)}>{t('Archive')}</button>}
                </div>
              </article>)}
              {!announcements.length&&!announcementBusy&&<div className="empty small">t('No announcements yet.')</div>}
            </div>
          </>}
        </section>}
        {active==='Complaints'&&<section className="panel academic-panel">
          {!token?<div className="empty"><AlertTriangle size={30}/><b>Sign in to use complaints.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {complaintError&&<div className="attendance-alert error" role="alert">{complaintError}</div>}
            {complaintNotice&&<div className="attendance-alert success" role="status">{complaintNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Total</small><b>{complaintList.length}</b></div>
              <div className="finance-stat"><small>Open</small><b>{complaintList.filter(item=>['submitted','under_review','assigned','reopened'].includes(item.status)).length}</b></div>
              <div className="finance-stat"><small>Action taken</small><b>{complaintList.filter(item=>item.status==='action_taken').length}</b></div>
              <div className="finance-stat"><small>Resolved</small><b>{complaintList.filter(item=>item.status==='resolved').length}</b></div>
            </div>
            <form className="academic-form" onSubmit={submitComplaintForm}>
              <label>Category<select value={complaintCategory} onChange={event=>setComplaintCategory(event.target.value)}><option value="transport">Transport</option><option value="academics">Academics</option><option value="facilities">Facilities</option><option value="safety">Safety</option><option value="staff">Staff</option><option value="other">Other</option></select></label>
              <label>{t('Title')}<input value={complaintTitle} onChange={event=>setComplaintTitle(event.target.value)} maxLength={180} required placeholder="Short summary" /></label>
              <label>Description<textarea value={complaintDescription} onChange={event=>setComplaintDescription(event.target.value)} rows={3} required placeholder="What happened?" /></label>
              <label>{t('Priority')}<select value={complaintPriority} onChange={event=>setComplaintPriority(event.target.value)}><option value="low">Low</option><option value="normal">{t('Normal')}</option><option value="high">High</option></select></label>
              <label className="inline-check"><input type="checkbox" checked={complaintConfidential} onChange={event=>setComplaintConfidential(event.target.checked)}/> Confidential</label>
              <button className="primary" disabled={complaintBusy||!complaintTitle.trim()||!complaintDescription.trim()}>{complaintBusy?'Submitting…':'Submit complaint'}</button>
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Complaints</h3><p>{reviewerRoles.includes(me?.role)?'All complaints for this school.':staffRoles.includes(me?.role)?'Complaints assigned to you or visible to staff.':'Your submitted complaints.'}</p></div><div className="guardian-actions"><select value={complaintFilterStatus} onChange={event=>{setComplaintFilterStatus(event.target.value);loadComplaints(event.target.value);}}><option value="">All statuses</option>{Object.keys(complaintTransitions).filter(status=>status!=='rejected'||schoolSettings?.complaint_rejection_enabled!==false).map(status=><option key={status} value={status}>{status.replace('_',' ')}</option>)}</select><button className="outline-btn" onClick={()=>loadComplaints()} disabled={complaintBusy}>Refresh</button></div></div>
              <div className="academic-list">
                {complaintList.map(item=><article className={`academic-card ${complaintSelected?.id===item.id?'selected':''}`} key={item.id} onClick={()=>selectComplaint(item)} style={{cursor:'pointer'}}>
                  <div className="grow"><b>{item.title} <span className={`status-pill ${item.status}`}>{item.status.replace('_',' ')}</span>{item.overdue&&<span className="status-pill overdue">overdue</span>}</b><small>{item.tracking_code} · {item.category} · {item.priority}{item.confidential?' · confidential':''}</small><small>{item.submitter_name?`By ${item.submitter_name}`:'—'}{item.assigned_name?` · Assigned to ${item.assigned_name}`:''}{item.sla_hours?` · ${item.sla_hours}h SLA`:''}</small></div>
                </article>)}
                {!complaintList.length&&<div className="empty small">{complaintBusy?'Loading…':'No complaints yet.'}</div>}
              </div>
            </div>
            {complaintSelected&&<div className="academic-subpanel">
              <div className="panel-head"><div><h3>{complaintSelected.title} <span className={`status-pill ${complaintSelected.status}`}>{complaintSelected.status.replace('_',' ')}</span>{complaintSelected.overdue&&<span className="status-pill overdue">overdue</span>}</h3><p>{complaintSelected.tracking_code} · {complaintSelected.category} · {complaintSelected.priority}{complaintSelected.sla_hours?` · ${complaintSelected.sla_hours}h SLA`:''}</p></div><button className="text-btn" onClick={()=>setComplaintSelected(null)}>{t('Close')}</button></div>
              <p>{complaintSelected.description}</p>
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>Attachments</h3><p>Private files with short-lived download links.</p></div><button className="outline-btn" onClick={()=>loadComplaintAttachments(complaintSelected.id)} disabled={complaintAttachmentBusy}>Refresh</button></div>
                {complaintAttachmentError&&<div className="attendance-alert error" role="alert">{complaintAttachmentError}</div>}
                <div className="academic-list">
                  {complaintAttachments.map(item=><article className="academic-card" key={item.id}>
                    <div className="grow"><b>{item.filename} <span className={`status-pill ${item.scan_status==='clean'?'active':item.scan_status==='infected'?'overdue':'archived'}`}>{item.scan_status.replace('_',' ')}</span></b><small>{item.content_type} · {formatBytes(item.size_bytes)} · uploaded {item.created_at?new Date(item.created_at).toLocaleString(locale):''}{item.scan_engine?` · ${item.scan_engine}`:''}</small></div>
                    {attachmentScanInfo?.available&&<button className="text-btn" disabled={attachmentScanBusy===item.id} onClick={()=>rescanComplaintAttachment(item)}>{attachmentScanBusy===item.id?'Scanning…':'Scan'}</button>}
                    <button className="outline-btn" onClick={()=>downloadComplaintAttachment(item)}>Download</button>
                  </article>)}
                  {!complaintAttachments.length&&<div className="empty small">No attachments yet.</div>}
                </div>
                {(reviewerRoles.includes(me?.role)||complaintSelected.submitted_by===me?.id||complaintSelected.assigned_to===me?.id)&&<form className="academic-form" onSubmit={uploadComplaintAttachment}>
                  <label className="wide">Add attachment<input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" onChange={event=>setComplaintAttachmentFile(event.target.files?.[0]||null)} /></label>
                  <button className="primary" disabled={complaintAttachmentBusy||!complaintAttachmentFile}>{complaintAttachmentBusy?'Uploading…':'Upload attachment'}</button>
                </form>}
                <small>PDF, PNG, JPEG or WebP only · maximum {formatBytes(complaintAttachmentLimits?.max_bytes||2000000)} · up to {complaintAttachmentLimits?.max_per_complaint||10} files. Files are stored privately; {attachmentScanInfo?.available?`uploads are scanned for malware with ${attachmentScanInfo.provider} and infected files are rejected.`:'no malware scanner is configured, so uploads are type- and size-checked only.'}</small>
              </div>
              {reviewerRoles.includes(me?.role)&&['submitted','under_review','assigned','reopened'].includes(complaintSelected.status)&&<form className="academic-form" onSubmit={assignComplaint}>
                <label>Assign to<select value={complaintAssignee} onChange={event=>setComplaintAssignee(event.target.value)} required><option value="">Select staff</option>{complaintStaff.map(staff=><option key={staff.id} value={staff.id}>{staff.full_name} · {staff.role}</option>)}{!complaintStaff.length&&<option value="">No staff accounts available</option>}</select></label>
                <button className="primary" disabled={complaintBusy||!complaintAssignee}>{complaintBusy?'Saving…':'Assign'}</button>
              </form>}
              <div className="guardian-actions">
                {(reviewerRoles.includes(me?.role)||complaintSelected.assigned_to===me?.id)&&(complaintTransitions[complaintSelected.status]||[]).filter(target=>reviewerRoles.includes(me?.role)||!['assigned','rejected'].includes(target)).filter(target=>target!=='rejected'||schoolSettings?.complaint_rejection_enabled!==false).map(target=><button key={target} className="outline-btn" onClick={()=>changeComplaintStatus(target)} disabled={complaintBusy}>Mark {target.replace('_',' ')}</button>)}
              </div>
              {(reviewerRoles.includes(me?.role)||complaintSelected.assigned_to===me?.id)&&<form className="academic-form" onSubmit={addComplaintNote}>
                <label>Note<textarea value={complaintNote} onChange={event=>setComplaintNote(event.target.value)} rows={2} placeholder="Add a note or reply" /></label>
                <label>Visibility<select value={complaintNoteVisibility} onChange={event=>setComplaintNoteVisibility(event.target.value)}><option value="internal">Internal note</option><option value="parent">Reply to submitter</option></select></label>
                <button className="primary" disabled={complaintBusy||!complaintNote.trim()}>{complaintBusy?'Saving…':'Add note'}</button>
              </form>}
              {complaintSelected.submitted_by===me?.id&&['action_taken','resolved','rejected'].includes(complaintSelected.status)&&<form className="academic-form" onSubmit={reopenComplaint}>
                <label>Reopen reason<input value={complaintReopenReason} onChange={event=>setComplaintReopenReason(event.target.value)} required placeholder="Why should this be reopened?" /></label>
                <button className="primary" disabled={complaintBusy||!complaintReopenReason.trim()}>{complaintBusy?'Saving…':'Request reopen'}</button>
              </form>}
              <div className="academic-list">
                {(complaintSelected.history||[]).map(entry=><article className="academic-card" key={entry.id}>
                  <div className="grow"><b>{entry.action.replace('_',' ')} <span className={`status-pill ${entry.visibility==='internal'?'archived':'active'}`}>{entry.visibility}</span></b><small>{entry.actor_name||'—'} · {entry.created_at?new Date(entry.created_at).toLocaleString(locale):''}</small>{entry.note&&<small>{entry.note}</small>}</div>
                </article>)}
                {!(complaintSelected.history||[]).length&&<div className="empty small">No history yet.</div>}
              </div>
            </div>}
          </>}
        </section>}
        {active==='Suggestions'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Lightbulb size={30}/><b>Sign in to use suggestions.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {suggestionError&&<div className="attendance-alert error" role="alert">{suggestionError}</div>}
            {suggestionNotice&&<div className="attendance-alert success" role="status">{suggestionNotice}</div>}
            <div className="finance-summary">
              <div className="finance-stat"><small>Suggestions</small><b>{suggestionList.length}</b></div>
              <div className="finance-stat"><small>Published</small><b>{suggestionList.filter(item=>item.published).length}</b></div>
              <div className="finance-stat"><small>Implemented</small><b>{suggestionList.filter(item=>item.status==='implemented').length}</b></div>
              <div className="finance-stat"><small>Total votes</small><b>{suggestionList.reduce((sum,item)=>sum+(item.vote_count||0),0)}</b></div>
            </div>
            <form className="academic-form" onSubmit={submitSuggestion}>
              <label>Category<select value={suggestionCategory} onChange={event=>setSuggestionCategory(event.target.value)}><option value="facilities">Facilities</option><option value="academics">Academics</option><option value="safety">Safety</option><option value="transport">Transport</option><option value="activities">Activities</option><option value="other">Other</option></select></label>
              <label>{t('Title')}<input value={suggestionTitle} onChange={event=>setSuggestionTitle(event.target.value)} maxLength={180} required placeholder="Your idea" /></label>
              <label>Description<textarea value={suggestionDescription} onChange={event=>setSuggestionDescription(event.target.value)} rows={3} required placeholder="Describe the suggestion" /></label>
              <label className="inline-check"><input type="checkbox" checked={suggestionAnonymous} onChange={event=>setSuggestionAnonymous(event.target.checked)}/> Display anonymously</label>
              <button className="primary" disabled={suggestionBusy||!suggestionTitle.trim()||!suggestionDescription.trim()}>{suggestionBusy?'Submitting…':'Submit suggestion'}</button>
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>Suggestions</h3><p>Vote on ideas and follow the roadmap.</p></div><div className="guardian-actions">{reviewerRoles.includes(me?.role)&&<label className="inline-check"><input type="checkbox" checked={suggestionIncludeUnpublished} onChange={event=>{setSuggestionIncludeUnpublished(event.target.checked);loadSuggestions(event.target.checked);}}/> Include unpublished</label>}<button className="outline-btn" onClick={()=>loadSuggestions()} disabled={suggestionBusy}>Refresh</button></div></div>
              <div className="academic-list">
                {suggestionList.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.title} <span className={`status-pill ${item.status}`}>{item.status.replace('_',' ')}</span>{!item.published&&<span className="status-pill archived"> unpublished</span>}</b><small>{item.category} · {item.author_name||'Anonymous'} · {item.vote_count} vote(s)</small><small>{item.description}</small>{item.response&&<small className="suggestion-response">Response: {item.response}</small>}</div>
                  <div className="guardian-actions">
                    {item.published&&!item.has_voted&&<button className="outline-btn" onClick={()=>voteSuggestion(item)} disabled={suggestionBusy}>Vote</button>}
                    {reviewerRoles.includes(me?.role)&&<button className="text-btn" onClick={()=>startSuggestionModeration(item)}>Moderate</button>}
                  </div>
                </article>)}
                {!suggestionList.length&&<div className="empty small">{suggestionBusy?'Loading…':'No published suggestions yet.'}</div>}
              </div>
            </div>
            {suggestionModeration&&<div className="academic-subpanel">
              <div className="panel-head"><div><h3>Moderate · {suggestionModeration.title}</h3><p>Set the roadmap status, publish state and official response.</p></div><button className="text-btn" onClick={()=>setSuggestionModeration(null)}>{t('Close')}</button></div>
              <form className="academic-form" onSubmit={moderateSuggestion}>
                <label>{t('Status')}<select value={suggestionStatus} onChange={event=>setSuggestionStatus(event.target.value)}>{suggestionStatuses.map(status=><option key={status} value={status}>{status.replace('_',' ')}</option>)}</select></label>
                <label>Response<textarea value={suggestionResponse} onChange={event=>setSuggestionResponse(event.target.value)} rows={2} placeholder="Official response" /></label>
                <label className="inline-check"><input type="checkbox" checked={suggestionPublished} onChange={event=>setSuggestionPublished(event.target.checked)}/> Published</label>
                <button className="primary" disabled={suggestionBusy}>{suggestionBusy?'Saving…':'Save'}</button>
              </form>
            </div>}
          </>}
        </section>}
        {active==='Feedback'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Star size={30}/><b>Sign in to use feedback surveys.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {feedbackError&&<div className="attendance-alert error" role="alert">{feedbackError}</div>}
            {feedbackNotice&&<div className="attendance-alert success" role="status">{feedbackNotice}</div>}
            {reviewerRoles.includes(me?.role)?<>
              <div className="finance-summary">
                <div className="finance-stat"><small>Surveys</small><b>{feedbackSurveys.length}</b></div>
                <div className="finance-stat"><small>Open</small><b>{feedbackSurveys.filter(item=>item.status==='open').length}</b></div>
                <div className="finance-stat"><small>Responses</small><b>{feedbackSurveys.reduce((sum,item)=>sum+(item.response_count||0),0)}</b></div>
                <div className="finance-stat"><small>Closed</small><b>{feedbackSurveys.filter(item=>item.status==='closed').length}</b></div>
              </div>
              <form className="academic-form" onSubmit={createFeedbackSurvey}>
                <label>{t('Title')}<input value={feedbackTitle} onChange={event=>setFeedbackTitle(event.target.value)} maxLength={180} required placeholder="e.g. Term 1 parent satisfaction" /></label>
                <label>Description<textarea value={feedbackDescription} onChange={event=>setFeedbackDescription(event.target.value)} rows={2} maxLength={2000} placeholder="What should parents know about this survey?" /></label>
                <label>{t('Status')}<select value={feedbackStatus} onChange={event=>setFeedbackStatus(event.target.value)}><option value="draft">Draft</option><option value="open">Open</option></select></label>
                <label className="inline-check"><input type="checkbox" checked={feedbackAnonymous} onChange={event=>setFeedbackAnonymous(event.target.checked)}/> Anonymous responses</label>
                <button className="primary" disabled={feedbackBusy||!feedbackTitle.trim()}>{feedbackBusy?'Creating…':'Create survey'}</button>
              </form>
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>Feedback surveys</h3><p>Create, open and close parent satisfaction surveys. Anonymity is locked once responses arrive.</p></div><button className="outline-btn" onClick={()=>loadFeedback()} disabled={feedbackBusy}>Refresh</button></div>
                <div className="academic-list">
                  {feedbackSurveys.map(item=><article className="academic-card" key={item.id}>
                    <div className="grow"><b>{item.title} <span className={`status-pill ${item.status}`}>{item.status}</span><span className={`status-pill ${item.anonymous?'archived':'parent'}`}>{item.anonymous?'anonymous':'identified'}</span></b><small>{item.description||'No description'}</small><small>{item.response_count||0} response(s){item.average_rating!=null?` · average ${item.average_rating}/5`:''} · created {item.created_at?new Date(item.created_at).toLocaleDateString():''}</small></div>
                    <div className="guardian-actions">
                      <button className="outline-btn" onClick={()=>loadFeedbackResults(item)} disabled={feedbackBusy}>Results</button>
                      {item.status!=='open'&&<button className="text-btn" onClick={()=>updateFeedbackSurvey(item,{status:'open'})} disabled={feedbackBusy}>Open</button>}
                      {item.status==='open'&&<button className="text-btn" onClick={()=>updateFeedbackSurvey(item,{status:'closed'})} disabled={feedbackBusy}>{t('Close')}</button>}
                      {!item.response_count&&<button className="text-btn danger" onClick={()=>deleteFeedbackSurvey(item)} disabled={feedbackBusy}>{t('Delete')}</button>}
                    </div>
                  </article>)}
                  {!feedbackSurveys.length&&<div className="empty small">{feedbackBusy?'Loading…':'No feedback surveys yet.'}</div>}
                </div>
              </div>
              {feedbackResults&&feedbackSelected&&<div className="academic-subpanel">
                <div className="panel-head"><div><h3>Results · {feedbackResults.survey.title}</h3><p>{feedbackResults.response_count} response(s){feedbackResults.average_rating!=null?` · average ${feedbackResults.average_rating}/5`:''} · {feedbackResults.survey.anonymous?'anonymous':'identified'}</p></div><button className="text-btn" onClick={()=>{setFeedbackSelected(null);setFeedbackResults(null);}}>{t('Close')}</button></div>
                <div className="finance-summary">
                  {[1,2,3,4,5].map(score=><div className="finance-stat" key={score}><small>{score} star{score>1?'s':''}</small><b>{feedbackResults.distribution?.[String(score)]||0}</b></div>)}
                </div>
                <div className="academic-list">
                  {feedbackResults.items.map(item=><article className="academic-card" key={item.id}><div className="grow"><b>{item.rating}/5 · {item.respondent?`${item.respondent.full_name} (${item.respondent.email})`:'Anonymous'}</b><small>{item.comment||'No comment'}</small><small>{item.submitted_at?new Date(item.submitted_at).toLocaleString(locale):''}</small></div></article>)}
                  {!feedbackResults.items.length&&<div className="empty small">No responses yet.</div>}
                </div>
              </div>}
            </>:me?.role==='parent'?<>
              <div className="panel-head"><div><h3>Feedback surveys</h3><p>Tell the school how it is doing. Anonymous surveys never show your name to staff.</p></div><button className="outline-btn" onClick={()=>loadFeedback()} disabled={feedbackBusy}>Refresh</button></div>
              <div className="academic-list">
                {feedbackSurveys.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow"><b>{item.title} <span className={`status-pill ${item.anonymous?'archived':'parent'}`}>{item.anonymous?'anonymous':'identified'}</span></b><small>{item.description||'No description'}</small></div>
                  {item.has_responded?<div className="feedback-response-note"><small>You responded: {item.my_response?.rating}/5{item.my_response?.comment?` — ${item.my_response.comment}`:''}</small></div>:<form className="academic-form feedback-inline-form" onSubmit={event=>submitFeedbackResponse(event,item)}>
                    <label>Rating<select value={feedbackRating} onChange={event=>setFeedbackRating(event.target.value)}>{[5,4,3,2,1].map(score=><option key={score} value={score}>{score} star{score>1?'s':''}</option>)}</select></label>
                    <label>Comment<textarea value={feedbackComment} onChange={event=>setFeedbackComment(event.target.value)} rows={2} maxLength={1000} placeholder="Optional comment" /></label>
                    <button className="primary" disabled={feedbackBusy}>{feedbackBusy?'Sending…':'Submit feedback'}</button>
                  </form>}
                </article>)}
                {!feedbackSurveys.length&&<div className="empty small">{feedbackBusy?'Loading…':'No open surveys right now.'}</div>}
              </div>
            </>:<div className="empty small"><Star size={26}/><b>Feedback surveys are for parents and school managers.</b><p>Ask a school administrator if you need access.</p></div>}
          </>}
        </section>}
        {active==='Finance'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Wallet size={30}/><b>Sign in to view finance.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {financeError&&<div className="attendance-alert error" role="alert">{financeError}</div>}
            {financeNotice&&<div className="attendance-alert success" role="status">{financeNotice}</div>}
            {financeRoles.includes(me?.role)?<>
              <div className="academic-controls">
                <label>{t('Class')}<select value={financeClassId} onChange={event=>changeFinanceClass(event.target.value)}>{schoolClasses.map(item=><option key={item.id} value={item.id}>{item.name} · {item.section}</option>)}{!schoolClasses.length&&<option value="">{t('No classes')}</option>}</select></label>
                <label>{t('Status')}<select value={financeStatusFilter} onChange={event=>setFinanceStatusFilter(event.target.value)}><option value="">All invoices</option><option value="unpaid">Unpaid</option><option value="partial">Partial</option><option value="paid">Paid</option><option value="overdue">Overdue</option></select></label>
                <button className="outline-btn" onClick={()=>loadFinance()} disabled={financeBusy||!financeClassId}>Refresh</button>
              </div>
              {financeSummary&&<div className="finance-summary">
                <div className="finance-stat"><small>Invoiced</small><b>{formatMoney(financeSummary.invoiced, financeSummary.currency)}</b></div>
                <div className="finance-stat"><small>Collected</small><b>{formatMoney(financeSummary.collected, financeSummary.currency)}</b></div>
                <div className="finance-stat"><small>Outstanding</small><b>{formatMoney(financeSummary.outstanding, financeSummary.currency)}</b></div>
                <div className="finance-stat warn"><small>Overdue</small><b>{formatMoney(financeSummary.overdue_amount, financeSummary.currency)}</b><span>{financeSummary.overdue_count} invoice(s)</span></div>
              </div>}
              <form className="academic-form" onSubmit={createFeeStructure}>
                <label>Fee title<input value={financeStructureTitle} onChange={event=>setFinanceStructureTitle(event.target.value)} required maxLength={180} placeholder="Monthly tuition"/></label>
                <label>{t('Amount')}<input type="number" min="1" max="10000000" value={financeStructureAmount} onChange={event=>setFinanceStructureAmount(event.target.value)} required/></label>
                <label>Frequency<select value={financeStructureFrequency} onChange={event=>setFinanceStructureFrequency(event.target.value)}><option value="one_time">One time</option><option value="monthly">Monthly</option><option value="termly">Termly</option><option value="annual">Annual</option></select></label>
                <button className="primary" disabled={financeBusy||!financeClassId}>{financeBusy?'Saving…':'Add fee structure'}</button>
              </form>
              <form className="academic-form" onSubmit={generateInvoices}>
                <label>Fee structure<select value={financeStructureId} onChange={event=>setFinanceStructureId(event.target.value)}>{financeStructures.map(item=><option key={item.id} value={item.id}>{item.title} · {formatMoney(item.amount, item.currency)}</option>)}{!financeStructures.length&&<option value="">No active structures</option>}</select></label>
                <label>Period<input value={financePeriod} onChange={event=>setFinancePeriod(event.target.value)} required maxLength={40} placeholder="2026-12"/></label>
                <label>Due date<input type="date" value={financeDueDate} onChange={event=>setFinanceDueDate(event.target.value)} required/></label>
                <button className="primary" disabled={financeBusy||!financeStructureId}>{financeBusy?'Working…':'Generate invoices'}</button>
              </form>
              {financePayTarget&&<div className="academic-subpanel">
                <div className="panel-head"><div><h3>Record payment</h3><p>{financePayTarget.student_name} · {financePayTarget.title} · balance {formatMoney(financePayTarget.balance, financePayTarget.currency)}</p></div><button className="text-btn" onClick={()=>setFinancePayTarget(null)}>{t('Close')}</button></div>
                <form className="academic-form" onSubmit={recordFinancePayment}>
                  <label>{t('Amount')}<input type="number" min="1" max={financePayTarget.balance} value={financePayAmount} onChange={event=>setFinancePayAmount(event.target.value)} required/></label>
                  <label>Method<select value={financePayMethod} onChange={event=>setFinancePayMethod(event.target.value)}><option value="cash">Cash</option><option value="bank">Bank</option><option value="card">Card</option><option value="online">Online</option><option value="other">Other</option></select></label>
                  <label>Reference<input value={financePayReference} onChange={event=>setFinancePayReference(event.target.value)} maxLength={120} placeholder="Receipt / transaction no."/></label>
                  <button className="primary" disabled={financeBusy}>{financeBusy?'Saving…':'Record payment'}</button>
                </form>
              </div>}
              <div className="academic-list">
                {financeInvoices.map(item=><article className="academic-card finance-card" key={item.id}>
                  <div className="grow">
                    <b>{item.student_name} <span className={`status-pill ${item.status}`}>{item.status}</span>{item.is_overdue&&<span className="status-pill rejected">Overdue</span>}</b>
                    <small>{item.title}{item.period_label?` · ${item.period_label}`:''} · due {item.due_date}{item.admission_number?` · ${item.admission_number}`:''}</small>
                    <small>{formatMoney(item.amount_paid, item.currency)} paid of {formatMoney(item.amount, item.currency)} · balance {formatMoney(item.balance, item.currency)}</small>
                  </div>
                  <div className="finance-actions">
                    {item.status!=='paid'&&item.status!=='void'&&<button className="text-btn" onClick={()=>openFinancePayment(item)}>Record payment</button>}
                    {item.status==='unpaid'&&<button className="text-btn danger" onClick={()=>voidFinanceInvoice(item)}>Void</button>}
                  </div>
                </article>)}
                {!financeInvoices.length&&!financeBusy&&<div className="empty small">No invoices for this class yet.</div>}
              </div>
            </>:<>
              <div className="academic-controls">
                <label>Student<select value={financeStudentId} onChange={event=>changeFinanceStudent(event.target.value)}>{financeStudentOptions.map(student=><option key={student.id} value={student.id}>{student.name}</option>)}{!financeStudentOptions.length&&<option value="">No linked students</option>}</select></label>
                <button className="outline-btn" onClick={()=>loadFinance()} disabled={financeBusy||!financeStudentId}>Refresh</button>
              </div>
              {financeMyData&&<>
                <div className="finance-summary">
                  <div className="finance-stat"><small>Invoiced</small><b>{formatMoney(financeMyData.summary.invoiced, financeMyData.summary.currency)}</b></div>
                  <div className="finance-stat"><small>Paid</small><b>{formatMoney(financeMyData.summary.collected, financeMyData.summary.currency)}</b></div>
                  <div className="finance-stat"><small>Outstanding</small><b>{formatMoney(financeMyData.summary.outstanding, financeMyData.summary.currency)}</b></div>
                  <div className="finance-stat warn"><small>Overdue</small><b>{formatMoney(financeMyData.summary.overdue_amount, financeMyData.summary.currency)}</b><span>{financeMyData.summary.overdue_count} invoice(s)</span></div>
                </div>
                <div className="academic-list">
                  {financeMyData.invoices.map(item=><article className="academic-card finance-card" key={item.id}>
                    <div className="grow">
                      <b>{item.title} <span className={`status-pill ${item.status}`}>{item.status}</span>{item.is_overdue&&<span className="status-pill rejected">Overdue</span>}</b>
                      <small>{item.period_label?`${item.period_label} · `:''}due {item.due_date}</small>
                      <small>{formatMoney(item.amount_paid, item.currency)} paid of {formatMoney(item.amount, item.currency)} · balance {formatMoney(item.balance, item.currency)}</small>
                      {!!(item.payments||[]).length&&<div className="finance-payments">{item.payments.map(payment=><span key={payment.id}>{payment.receipt_number} · {formatMoney(payment.amount, payment.currency)} · {payment.method} · {payment.paid_at?new Date(payment.paid_at).toLocaleDateString():''}</span>)}</div>}
                    </div>
                  </article>)}
                  {!financeMyData.invoices.length&&!financeBusy&&<div className="empty small">No fee invoices yet.</div>}
                </div>
              </>}
            </>}
          </>}
        </section>}
        {active==='AI Reports'&&<section className="panel ai-panel">
          {!token?<div className="empty"><Sparkles size={30}/><b>Sign in to use the progress assistant.</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {aiError&&<div className="attendance-alert error" role="alert">{aiError}</div>}
            {aiNotice&&<div className="attendance-alert success" role="status">{aiNotice}</div>}
            <div className={`ai-status-bar ${aiStatus.available?'ready':'off'}`}>
              <span className="ai-badge">{aiStatus.available?'AI available':'AI unavailable'}</span>
              <small>{aiStatus.available
                ? `Provider: ${aiStatus.provider}${aiStatus.model?` · ${aiStatus.model}`:''} · prompt ${aiStatus.prompt_version}`
                : 'No AI provider is configured. Reports cannot be generated until an administrator configures one.'}</small>
            </div>
            <div className="ai-controls">
              <label>Student<select value={aiStudentId} onChange={event=>{setAiStudentId(event.target.value);loadAiReports(event.target.value);}}>{aiStudents.map(student=><option key={student.id} value={student.id}>{student.name}</option>)}{!aiStudents.length&&<option value="">No students available</option>}</select></label>
              {staffRoles.includes(me?.role)&&<button className="primary" onClick={generateAiReport} disabled={aiBusy||!aiStudentId||!aiStatus.available}>{aiBusy?'Working…':'Generate report'}</button>}
              <button className="outline-btn" onClick={()=>loadAiReports(aiStudentId)} disabled={aiBusy||!aiStudentId}>Refresh</button>
            </div>
            {staffRoles.includes(me?.role)&&!aiStatus.available&&<div className="ai-hint">The AI adapter is provider-independent. Set <code>AI_PROVIDER</code> and a key on the server to enable generation. Drafts are never shown to parents until a reviewer approves them.</div>}
            {aiBusy&&!aiReports.length?<div className="empty small">Loading reports…</div>:<div className="ai-report-list">
              {aiReports.map(report=><article className={`ai-report-card ${report.status}`} key={report.id}>
                <div className="panel-head">
                  <div><h3>{report.status==='approved'?'Published progress report':`${report.status} progress report`}</h3><p>{report.status==='approved'&&report.published_at?`Published ${new Date(report.published_at).toLocaleString(locale)}`:report.generated_at?`Generated ${new Date(report.generated_at).toLocaleString(locale)}`:''}{report.provider?` · ${report.provider}`:''}</p></div>
                  <span className={`status-pill ${report.status}`}>{report.status}</span>
                </div>
                {report.summary&&<p className="ai-summary">{report.summary}</p>}
                {report.attendance_trend&&<p className="ai-trend"><b>Attendance trend:</b> {report.attendance_trend}</p>}
                <div className="ai-columns">
                  {!!(report.strengths||[]).length&&<div><h4>Strengths</h4><ul>{report.strengths.map((item,index)=><li key={index}>{item}</li>)}</ul></div>}
                  {!!(report.areas_to_review||[]).length&&<div><h4>Areas to review</h4><ul>{report.areas_to_review.map((item,index)=><li key={index}>{item}</li>)}</ul></div>}
                  {!!(report.subject_trends||[]).length&&<div><h4>Subject trends</h4><ul>{report.subject_trends.map((item,index)=><li key={index}>{item}</li>)}</ul></div>}
                  {!!(report.suggested_learning_support||[]).length&&<div><h4>Suggested support</h4><ul>{report.suggested_learning_support.map((item,index)=><li key={index}>{item}</li>)}</ul></div>}
                </div>
                {!!(report.safety_flags||[]).length&&<div className="ai-safety" role="alert">Safety review flags: {report.safety_flags.join(', ')}. A reviewer must resolve these before publishing.</div>}
                {report.review_note&&<p className="ai-note">Review note: {report.review_note}</p>}
                {reviewerRoles.includes(me?.role)&&report.status==='draft'&&<div className="ai-actions"><button className="primary" onClick={()=>openAiReview(report)}>Review & publish</button></div>}
              </article>)}
              {!aiReports.length&&!aiBusy&&<div className="empty small">{staffRoles.includes(me?.role)?'No progress reports yet. Generate one for this student.':'No published progress reports yet.'}</div>}
            </div>}
            {aiEditing&&<div className="ai-editor">
              <div className="panel-head"><div><h3>Review draft report</h3><p>Edit the advisory content, then approve to publish. Parents only ever see the approved snapshot.</p></div><button className="text-btn" onClick={()=>setAiEditing(null)}>{t('Close')}</button></div>
              <label>Summary<textarea value={aiDraft.summary} onChange={event=>setAiDraft(current=>({...current,summary:event.target.value}))} rows={4} maxLength={2000}/></label>
              <label>Attendance trend<textarea value={aiDraft.attendance_trend} onChange={event=>setAiDraft(current=>({...current,attendance_trend:event.target.value}))} rows={2} maxLength={1000}/></label>
              <div className="ai-editor-grid">
                <label>Strengths (one per line)<textarea value={aiDraft.strengths} onChange={event=>setAiDraft(current=>({...current,strengths:event.target.value}))} rows={4}/></label>
                <label>Areas to review (one per line)<textarea value={aiDraft.areas_to_review} onChange={event=>setAiDraft(current=>({...current,areas_to_review:event.target.value}))} rows={4}/></label>
                <label>Subject trends (one per line)<textarea value={aiDraft.subject_trends} onChange={event=>setAiDraft(current=>({...current,subject_trends:event.target.value}))} rows={3}/></label>
                <label>Suggested support (one per line)<textarea value={aiDraft.suggested_learning_support} onChange={event=>setAiDraft(current=>({...current,suggested_learning_support:event.target.value}))} rows={3}/></label>
                <label>Evidence references (one per line)<textarea value={aiDraft.evidence_references} onChange={event=>setAiDraft(current=>({...current,evidence_references:event.target.value}))} rows={3}/></label>
                <label>Review note<textarea value={aiDraft.review_note} onChange={event=>setAiDraft(current=>({...current,review_note:event.target.value}))} rows={3} maxLength={2000}/></label>
              </div>
              <div className="ai-actions"><button className="primary" onClick={()=>submitAiReview('approved')} disabled={aiBusy}>Approve & publish</button><button className="text-btn danger" onClick={()=>submitAiReview('rejected')} disabled={aiBusy}>Reject</button></div>
            </div>}
          </>}
        </section>}
        {active==='Assistant'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Bot size={30}/><b>{t('Sign in to use the assistant.')}</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {assistantError&&<div className="attendance-alert error" role="alert">{assistantError}</div>}
            {assistantNotice&&<div className="attendance-alert success" role="status">{t(assistantNotice)}</div>}
            <div className="panel-head"><div><h3>{t('Assistant')}</h3><p>{t('Turn an instruction into an approval-gated action. Nothing runs until a reviewer approves it.')}</p></div><button type="button" className="outline-btn" onClick={()=>loadAssistant()} disabled={assistantBusy}>{t('Refresh')}</button></div>
            <div className="finance-summary">
              <div className="finance-stat"><small>{t('AI provider')}</small><b>{assistantInfo?.available?assistantInfo.provider:t('disabled')}</b></div>
              <div className="finance-stat"><small>{t('Pending approval')}</small><b>{assistantProposals.filter(item=>item.status==='pending_approval').length}</b></div>
              <div className="finance-stat"><small>{t('Executed')}</small><b>{assistantProposals.filter(item=>item.status==='executed').length}</b></div>
              <div className="finance-stat"><small>{t('Rejected')}</small><b>{assistantProposals.filter(item=>item.status==='rejected').length}</b></div>
            </div>
            {assistantInfo&&!assistantInfo.available&&<div className="attendance-alert" role="status">{t('AI provider is disabled. You can still prepare a structured action; it needs the same human approval.')}</div>}
            <form className="academic-form" onSubmit={submitAssistantProposal}>
              <label>{t('Action')}<select value={assistantAction} onChange={event=>{setAssistantAction(event.target.value);setAssistantParams({});}} disabled={assistantBusy||!assistantEligible.length}>{assistantEligible.map(action=><option key={action.code} value={action.code}>{t(action.label)}</option>)}</select></label>
              {assistantAction==='announcement_draft'&&<>
                <label>{t('Title')}<input value={assistantParams.title||''} onChange={event=>updateAssistantParam('title',event.target.value)} maxLength={180} placeholder={t('e.g. Parent meeting')} required /></label>
                <label>{t('Body')}<textarea value={assistantParams.body||''} onChange={event=>updateAssistantParam('body',event.target.value)} rows={3} maxLength={5000} placeholder={t('What should the announcement say?')} required /></label>
                <label>{t('Priority')}<select value={assistantParams.priority||'normal'} onChange={event=>updateAssistantParam('priority',event.target.value)}><option value="normal">{t('Normal')}</option><option value="urgent">{t('Urgent')}</option></select></label>
              </>}
              {assistantAction==='complaint_assignment'&&<>
                <label>{t('Complaint tracking code')}<input value={assistantParams.tracking_code||''} onChange={event=>updateAssistantParam('tracking_code',event.target.value)} maxLength={40} placeholder="US-XXXXXXXX" required /></label>
                <label>{t('Assignee email')}<input type="email" value={assistantParams.assignee_email||''} onChange={event=>updateAssistantParam('assignee_email',event.target.value)} maxLength={255} placeholder="teacher@example.com" required /></label>
                <label>{t('Note')}<textarea value={assistantParams.note||''} onChange={event=>updateAssistantParam('note',event.target.value)} rows={2} maxLength={500} placeholder={t('Optional instructions for the assignee')} /></label>
              </>}
              {assistantAction==='meeting_slot'&&<>
                <label>{t('Starts at')}<input type="datetime-local" value={assistantParams.starts_at||''} onChange={event=>updateAssistantParam('starts_at',event.target.value)} required /></label>
                <label>{t('Ends at')}<input type="datetime-local" value={assistantParams.ends_at||''} onChange={event=>updateAssistantParam('ends_at',event.target.value)} required /></label>
              </>}
              <button className="primary" disabled={assistantBusy||!assistantAction}>{assistantBusy?t('Preparing…'):t('Prepare proposal')}</button>
            </form>
            {assistantInfo?.available&&<form className="academic-form" onSubmit={askAssistant}>
              <label>{t('Ask the assistant')}<textarea value={assistantInstruction} onChange={event=>setAssistantInstruction(event.target.value)} rows={2} maxLength={2000} placeholder={t('e.g. announcement: Sports day | Sports day starts at 9am | urgent')} /></label>
              <button className="outline-btn" disabled={assistantBusy||!assistantInstruction.trim()}>{t('Ask assistant')}</button>
            </form>}
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('Proposals')}</h3><p>{t('Every proposal needs an eligible reviewer before anything executes.')}</p></div><button type="button" className="text-btn" onClick={()=>loadAssistant()} disabled={assistantBusy}>{t('Refresh')}</button></div>
              <div className="academic-list">
                {assistantProposals.map(item=><article className="academic-card" key={item.id}>
                  <div className="grow">
                    <b>{t(item.label)} <span className={`status-pill ${item.status}`}>{t({pending_approval:'Pending approval',executed:'Executed',rejected:'Rejected',failed:'Failed'}[item.status]||item.status)}</span></b>
                    <small>{item.summary}</small>
                    {item.instruction&&<small>{t('Instruction')}: {item.instruction}</small>}
                    {item.parameters?.title&&<small>{t('Title')}: {item.parameters.title}</small>}
                    {item.parameters?.body&&<small>{item.parameters.body}</small>}
                    {item.parameters?.tracking_code&&<small>{t('Complaint')}: {item.parameters.tracking_code} · {item.parameters.assignee_email}</small>}
                    {item.parameters?.starts_at&&<small>{new Date(item.parameters.starts_at).toLocaleString(locale)} → {new Date(item.parameters.ends_at).toLocaleString(locale)}</small>}
                    {item.safety_flags?.length>0&&<small>{t('Safety flags')}: {item.safety_flags.join(', ')}</small>}
                    {item.result&&<small>{t('Result')}: {Object.entries(item.result).map(([key,value])=>`${key}=${value}`).join(', ')}</small>}
                    {item.error&&<small>{t('Error')}: {item.error}</small>}
                    <small>{t('Requested by {name}',{name:item.requested_by_name||t('unknown')})} · {item.created_at?new Date(item.created_at).toLocaleString(locale):''}{item.reviewed_by_name?` · ${t('Reviewed by {name}',{name:item.reviewed_by_name})}`:''}</small>
                  </div>
                  {item.status==='pending_approval'&&<div className="guardian-actions">
                    {assistantCanApprove(item.action_type)&&<button type="button" className="primary" onClick={()=>approveAssistantProposal(item)} disabled={assistantBusy}>{t('Approve')}</button>}
                    {(assistantCanApprove(item.action_type)||item.requested_by===me?.id)&&<button type="button" className="text-btn danger" onClick={()=>rejectAssistantProposal(item)} disabled={assistantBusy}>{t('Reject')}</button>}
                  </div>}
                </article>)}
                {!assistantProposals.length&&<div className="empty small">{assistantBusy?t('Loading…'):t('No assistant proposals yet.')}</div>}
              </div>
            </div>
          </>}
        </section>}
        {active==='Billing'&&<section className="panel academic-panel">
          {!token?<div className="empty"><CreditCard size={30}/><b>{t('Sign in to view billing.')}</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {billingError&&<div className="attendance-alert error" role="alert">{billingError}</div>}
            {billingNotice&&<div className="attendance-alert success" role="status">{t(billingNotice)}</div>}
            <div className="panel-head"><div><h3>{t('Billing')}</h3><p>{t('Current plan, usage limits and invoices for this school.')}</p></div><button type="button" className="outline-btn" onClick={()=>loadBilling()} disabled={billingBusy}>{t('Refresh')}</button></div>
            <div className="finance-summary">
              <div className="finance-stat"><small>{t('Current plan')}</small><b>{billingSummary?.plan?.name || t('Loading…')}</b></div>
              <div className="finance-stat"><small>{t('Subscription status')}</small><b>{billingSummary?.subscription?t(billingSummary.subscription.status):t('No subscription')}</b></div>
              <div className="finance-stat"><small>{t('Students')}</small><b>{billingSummary?`${billingSummary.usage.students} / ${billingSummary.limits.max_students ?? t('Unlimited')}`:'—'}</b></div>
              <div className="finance-stat"><small>{t('Staff')}</small><b>{billingSummary?`${billingSummary.usage.staff} / ${billingSummary.limits.max_staff ?? t('Unlimited')}`:'—'}</b></div>
              <div className="finance-stat"><small>{t('Enforcement')}</small><b>{billingSummary?.enforcement==='enforced'?t('Enforced'):t('Not enforced')}</b></div>
            </div>
            {billingSummary&&!billingSummary.provider?.checkout_enabled&&<div className="attendance-alert" role="status">{t('No payment provider is configured. Plan changes are handled by a platform administrator; no online payment is taken.')}</div>}
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('Plans')}</h3><p>{t('Plan catalogue and limits.')}</p></div></div>
              <div className="academic-list">
                {billingPlans.map(plan=><article className={`academic-card ${billingSummary?.plan?.code===plan.code?'chosen':''}`} key={plan.id}>
                  <div className="grow">
                    <b>{plan.name} <span className="status-pill">{plan.interval==='none'?t('Free'):`${formatMoney(plan.price_cents, plan.currency)} / ${t(plan.interval)}`}</span></b>
                    <small>{plan.description}</small>
                    <small>{t('Students')}: {plan.max_students ?? t('Unlimited')} · {t('Staff')}: {plan.max_staff ?? t('Unlimited')}</small>
                  </div>
                  {billingSummary?.plan?.code===plan.code?<span className="status-pill active">{t('Current plan')}</span>:(billingSummary?.provider?.checkout_enabled&&billingCanUpgrade?<button type="button" className="outline-btn" disabled={billingBusy} onClick={()=>startBillingCheckout(plan.code)}>{t('Start checkout')}</button>:null)}
                </article>)}
                {!billingPlans.length&&<div className="empty small">{billingBusy?t('Loading…'):t('No plans available.')}</div>}
              </div>
            </div>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('Invoices')}</h3><p>{t('Invoices issued to this school.')}</p></div></div>
              <div className="academic-list">
                {billingInvoices.map(invoice=><article className="academic-card" key={invoice.id}>
                  <div className="grow">
                    <b>{invoice.number} <span className={`status-pill ${invoice.status}`}>{t(invoice.status)}</span></b>
                    <small>{formatMoney(invoice.amount_cents, invoice.currency)}{invoice.due_date?` · ${t('Due')} ${new Date(invoice.due_date).toLocaleDateString(locale)}`:''}</small>
                    <small>{t('Created')}: {new Date(invoice.created_at).toLocaleString(locale)}{invoice.paid_at?` · ${t('Paid')}: ${new Date(invoice.paid_at).toLocaleString(locale)}`:''}</small>
                  </div>
                </article>)}
                {!billingInvoices.length&&<div className="empty small">{billingBusy?t('Loading…'):t('No invoices yet.')}</div>}
              </div>
            </div>
          </>}
        </section>}
        {active==='Analytics'&&<section className="panel academic-panel">
          {!token?<div className="empty"><BarChart3 size={30}/><b>{t('Sign in to view analytics.')}</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:<>
            {analyticsError&&<div className="attendance-alert error" role="alert">{analyticsError}</div>}
            <div className="panel-head">
              <div><h3>{t('Analytics')}</h3><p>{t('Attendance, finance, complaints and workload computed from stored school records.')}</p></div>
              <div className="analytics-controls">
                <label>{t('Range')}<select value={analyticsDays} onChange={event=>setAnalyticsDays(Number(event.target.value))} disabled={analyticsBusy}>
                  <option value={7}>{t('Last 7 days')}</option>
                  <option value={30}>{t('Last 30 days')}</option>
                  <option value={90}>{t('Last 90 days')}</option>
                </select></label>
                <button type="button" className="outline-btn" onClick={()=>loadAnalytics()} disabled={analyticsBusy}>{t('Refresh')}</button>
              </div>
            </div>
            {analyticsOverview?<>
              <div className="finance-summary">
                <div className="finance-stat"><small>{t('Active students')}</small><b>{analyticsOverview.students.active}</b></div>
                <div className="finance-stat"><small>{t('New students')}</small><b>{analyticsOverview.students.new}</b></div>
                <div className="finance-stat"><small>{t('Attendance rate')}</small><b>{analyticsOverview.attendance.rate}%</b></div>
                <div className="finance-stat"><small>{t('Open complaints')}</small><b>{analyticsOverview.complaints.open}</b></div>
                <div className="finance-stat"><small>{t('Overdue complaints')}</small><b>{analyticsOverview.complaints.overdue}</b></div>
                <div className="finance-stat"><small>{t('Active enrollments')}</small><b>{analyticsOverview.enrollments.active}</b></div>
              </div>
              <small className="analytics-range">{t('Range')}: {analyticsOverview.range.since} → {analyticsOverview.range.until} ({analyticsOverview.range.timezone})</small>
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>{t('Attendance trend')}</h3><p>{t('Daily attendance rate in the selected range.')}</p></div></div>
                <div className="analytics-chart" role="img" aria-label={t('Daily attendance rate')}>
                  {analyticsOverview.attendance.series.map(day=><div className="analytics-bar" key={day.date} title={`${day.date} · ${day.rate}% · ${t('{count} records',{count:day.recorded})}`}><div className="analytics-bar-fill" style={{height:`${Math.max(day.rate, day.recorded?2:0)}%`}}/></div>)}
                </div>
                <small className="analytics-range">{t('Recorded records')}: {analyticsOverview.attendance.recorded} · {t('Present')}: {analyticsOverview.attendance.present} · {t('Late')}: {analyticsOverview.attendance.late} · {t('Absent')}: {analyticsOverview.attendance.absent} · {t('Excused')}: {analyticsOverview.attendance.excused}</small>
              </div>
              <div className="academic-subpanel">
                <div className="panel-head"><div><h3>{t('Fees by currency')}</h3><p>{t('Invoiced and collected in the selected range. Outstanding is the current balance. Currencies are never combined.')}</p></div></div>
                <div className="academic-list">
                  {analyticsOverview.fees.by_currency.map(row=><article className="academic-card" key={row.currency}><div className="grow"><b>{row.currency}</b><small>{t('Invoiced')}: {formatMoney(row.invoiced,row.currency)} · {t('Collected')}: {formatMoney(row.collected,row.currency)}</small><small>{t('Outstanding')}: {formatMoney(row.outstanding,row.currency)}</small></div></article>)}
                  {!analyticsOverview.fees.by_currency.length&&<div className="empty small">{t('No invoices yet.')}</div>}
                </div>
              </div>
              <div className="analytics-grid">
                <div className="academic-subpanel">
                  <div className="panel-head"><div><h3>{t('Students by class')}</h3><p>{t('Active students grouped by class.')}</p></div></div>
                  <div className="academic-list">
                    {analyticsOverview.students.by_class.map(row=><article className="academic-card" key={row.class_id||'unassigned'}><div className="grow"><b>{row.class_label||t('Unassigned')}</b><small>{t('{count} students',{count:row.count})}</small></div></article>)}
                    {!analyticsOverview.students.by_class.length&&<div className="empty small">{t('No active students yet.')}</div>}
                  </div>
                </div>
                <div className="academic-subpanel">
                  <div className="panel-head"><div><h3>{t('Enrollments by class')}</h3><p>{t('Active enrollments grouped by class.')}</p></div></div>
                  <div className="academic-list">
                    {analyticsOverview.enrollments.by_class.map(row=><article className="academic-card" key={row.class_id}><div className="grow"><b>{row.class_label||t('Unassigned')}</b><small>{t('{count} enrollments',{count:row.count})}</small></div></article>)}
                    {!analyticsOverview.enrollments.by_class.length&&<div className="empty small">{t('No active enrollments yet.')}</div>}
                  </div>
                </div>
              </div>
              <div className="analytics-grid">
                <div className="academic-subpanel">
                  <div className="panel-head"><div><h3>{t('Complaints')}</h3><p>{t('Open workload against the school complaint SLA.')}</p></div></div>
                  <div className="finance-summary">
                    <div className="finance-stat"><small>{t('Open')}</small><b>{analyticsOverview.complaints.open}</b></div>
                    <div className="finance-stat"><small>{t('Overdue')}</small><b>{analyticsOverview.complaints.overdue}</b></div>
                    <div className="finance-stat"><small>{t('Created in range')}</small><b>{analyticsOverview.complaints.created}</b></div>
                    <div className="finance-stat"><small>{t('Resolved in range')}</small><b>{analyticsOverview.complaints.resolved}</b></div>
                    <div className="finance-stat"><small>{t('SLA')}</small><b>{t('{hours} hours',{hours:analyticsOverview.complaints.sla_hours})}</b></div>
                  </div>
                </div>
                <div className="academic-subpanel">
                  <div className="panel-head"><div><h3>{t('Workload in range')}</h3><p>{t('Homework, grading and messages recorded in the selected range.')}</p></div></div>
                  <div className="finance-summary">
                    <div className="finance-stat"><small>{t('Homework assigned')}</small><b>{analyticsOverview.homework.assigned}</b></div>
                    <div className="finance-stat"><small>{t('Submissions')}</small><b>{analyticsOverview.homework.submissions}</b></div>
                    <div className="finance-stat"><small>{t('Graded')}</small><b>{analyticsOverview.homework.graded}</b></div>
                    <div className="finance-stat"><small>{t('Messages')}</small><b>{analyticsOverview.messages.count}</b></div>
                  </div>
                </div>
              </div>
            </>:<div className="empty small">{analyticsBusy?t('Loading…'):t('No analytics yet.')}</div>}
          </>}
        </section>}
        {active==='Platform'&&<section className="panel academic-panel">
          {!token?<div className="empty"><Landmark size={30}/><b>{t('Sign in to view the platform control plane.')}</b><button className="primary" onClick={()=>openAuth('login')}>{t('Sign in')}</button></div>:!me?.is_platform_admin?<div className="empty"><Landmark size={30}/><b>{t('Platform administration is restricted to platform administrators.')}</b></div>:<>
            {platformError&&<div className="attendance-alert error" role="alert">{platformError}</div>}
            {platformNotice&&<div className="attendance-alert success" role="status">{t(platformNotice)}</div>}
            <div className="panel-head"><div><h3>{t('Platform')}</h3><p>{t('Tenants, subscriptions and manual invoices across the platform.')}</p></div><button type="button" className="outline-btn" onClick={()=>loadPlatform()} disabled={platformBusy}>{t('Refresh')}</button></div>
            <div className="finance-summary">
              <div className="finance-stat"><small>{t('Schools')}</small><b>{platformTenants.length}</b></div>
              <div className="finance-stat"><small>{t('Plans')}</small><b>{platformPlans.length}</b></div>
              <div className="finance-stat"><small>{t('Open invoices')}</small><b>{platformInvoices.filter(item=>item.status==='open').length}</b></div>
            </div>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('Tenants')}</h3><p>{t('Plan and usage for every school.')}</p></div></div>
              <div className="academic-list">
                {platformTenants.map(tenant=><article className="academic-card" key={tenant.id}>
                  <div className="grow">
                    <b>{tenant.name} <span className="status-pill">{tenant.plan?.name || t('No plan')}</span></b>
                    <small>{tenant.slug} · {tenant.status}</small>
                    <small>{t('Usage (students / staff)')}: {tenant.usage.students} / {tenant.usage.staff}</small>
                    <small>{t('Remaining (students / staff)')}: {tenant.remaining.students ?? t('Unlimited')} / {tenant.remaining.staff ?? t('Unlimited')}</small>
                  </div>
                </article>)}
                {!platformTenants.length&&<div className="empty small">{platformBusy?t('Loading…'):t('No tenants found.')}</div>}
              </div>
            </div>
            <form className="academic-form" onSubmit={savePlatformSubscription}>
              <h3>{t('Set subscription')}</h3>
              <p>{t('Choose a school, plan and status. Only platform administrators can change plans.')}</p>
              <label>{t('School')}<select value={platformForm.tenant_id} onChange={event=>setPlatformForm(current=>({...current,tenant_id:event.target.value}))} required>{platformTenants.map(tenant=><option key={tenant.id} value={tenant.id}>{tenant.name}</option>)}</select></label>
              <label>{t('Plan')}<select value={platformForm.plan_code} onChange={event=>setPlatformForm(current=>({...current,plan_code:event.target.value}))} required>{platformPlans.map(plan=><option key={plan.id} value={plan.code}>{plan.name}</option>)}</select></label>
              <label>{t('Status')}<select value={platformForm.status} onChange={event=>setPlatformForm(current=>({...current,status:event.target.value}))}><option value="trial">{t('trial')}</option><option value="active">{t('active')}</option><option value="past_due">{t('past_due')}</option><option value="cancelled">{t('cancelled')}</option></select></label>
              <label>{t('Note')}<input value={platformForm.note} onChange={event=>setPlatformForm(current=>({...current,note:event.target.value}))} maxLength={500} placeholder={t('Optional internal note')} /></label>
              <button className="primary" disabled={platformBusy||!platformForm.tenant_id||!platformForm.plan_code}>{platformBusy?t('Saving…'):t('Save subscription')}</button>
            </form>
            <div className="academic-subpanel">
              <div className="panel-head"><div><h3>{t('Manual invoices')}</h3><p>{t('Create an invoice and record manual payments. No payment provider is called.')}</p></div></div>
              <form className="academic-form" onSubmit={createPlatformInvoice}>
                <label>{t('School')}<select value={platformInvoiceForm.tenant_id} onChange={event=>setPlatformInvoiceForm(current=>({...current,tenant_id:event.target.value}))} required>{platformTenants.map(tenant=><option key={tenant.id} value={tenant.id}>{tenant.name}</option>)}</select></label>
                <label>{t('Amount (USD)')}<input type="number" min="1" step="0.01" value={platformInvoiceForm.amount} onChange={event=>setPlatformInvoiceForm(current=>({...current,amount:event.target.value}))} required /></label>
                <button className="outline-btn" disabled={platformBusy||!platformInvoiceForm.tenant_id||!platformInvoiceForm.amount}>{platformBusy?t('Saving…'):t('Create invoice')}</button>
              </form>
              <div className="academic-list">
                {platformInvoices.map(invoice=><article className="academic-card" key={invoice.id}>
                  <div className="grow">
                    <b>{invoice.number} <span className={`status-pill ${invoice.status}`}>{t(invoice.status)}</span></b>
                    <small>{platformTenantName(invoice.tenant_id)} · {formatMoney(invoice.amount_cents, invoice.currency)}</small>
                    <small>{t('Created')}: {new Date(invoice.created_at).toLocaleString(locale)}{invoice.paid_at?` · ${t('Paid')}: ${new Date(invoice.paid_at).toLocaleString(locale)}`:''}</small>
                  </div>
                  {invoice.status==='open'&&<div className="guardian-actions">
                    <button type="button" className="primary" disabled={platformBusy} onClick={()=>markPlatformInvoicePaid(invoice.id)}>{t('Mark paid')}</button>
                    <button type="button" className="text-btn danger" disabled={platformBusy} onClick={()=>voidPlatformInvoice(invoice.id)}>{t('Void')}</button>
                  </div>}
                </article>)}
                {!platformInvoices.length&&<div className="empty small">{platformBusy?t('Loading…'):t('No platform invoices yet.')}</div>}
              </div>
            </div>
          </>}
        </section>}
        {active==='Chatboard'&&<div className="chat-layout"><section className="panel chat-list"><div className="panel-head"><div><h3>{t('Chatboard')}</h3><p>{t('School conversations')}</p></div><button type="button" className="round-add" aria-label={t('New conversation')} onClick={createChat}><Plus size={17} aria-hidden="true"/></button></div>{chats.map(c=><button className={`chat-choice ${selectedChat?.id===c.id?'chosen':''}`} onClick={()=>loadMessages(c)} key={c.id}><div className="chat-avatar">{c.title.slice(0,1)}</div><div><b>{c.title}</b><small>{c.kind} {t('conversation')}</small></div></button>)}{!chats.length&&<div className="empty small">{token?t('No conversations yet. Start one with New conversation.'):t('Sign in to create a conversation.')}</div>}</section><section className="panel chat-window">{selectedChat?<><div className="chat-head"><div className="chat-avatar">{selectedChat.title.slice(0,1)}</div><div><b>{selectedChat.title}</b><small>{t('School workspace conversation')} · {chatLive?t('Live'):t('Polling')}</small></div></div><div className="chat-members"><div className="chat-members-head"><b>{t('Members')}</b><small>{t('{count} active',{count:chatMembers.length})}</small></div>{chatMemberError&&<div className="attendance-alert error" role="alert">{chatMemberError}</div>}<div className="chat-member-list">{chatMembers.map(member=><div className="chat-member" key={member.id}><div><b>{member.full_name}{member.is_creator?` · ${t('creator')}`:''}</b><small>{member.role_in_group}</small></div>{!member.is_creator&&(selectedChat.created_by===me?.id||me?.role==='school_admin')&&<button type="button" className="text-btn danger" disabled={chatMemberBusy} onClick={()=>removeChatMember(member.user_id)}>{t('Remove')}</button>}</div>)}</div>{me?.role==='school_admin'&&selectedChat.created_by===me?.id&&<div className="chat-member-add"><select value={chatMemberChoice} onChange={e=>setChatMemberChoice(e.target.value)}><option value="">{t('Add a school member…')}</option>{userList.filter(u=>u.status==='active'&&!chatMembers.some(m=>m.user_id===u.id)).map(u=><option key={u.id} value={u.id}>{u.full_name} · {u.role}</option>)}</select><button type="button" className="outline-btn" disabled={chatMemberBusy||!chatMemberChoice} onClick={addChatMember}>{t('Add')}</button></div>}</div><div className="messages">{messages.map(m=><div className="message" key={m.id}><p>{m.content}</p><small>{new Date(m.created_at).toLocaleString(locale)}</small></div>)}{!messages.length&&<div className="empty">{t('Start the conversation.')}</div>}</div><form className="composer" onSubmit={sendMessage}><input value={draft} onChange={e=>setDraft(e.target.value)} placeholder={t('Write a message...')} aria-label={t('Message')}/><button className="primary" type="submit" aria-label={t('Send message')}><Send size={17} aria-hidden="true"/></button></form></>:<div className="empty"><MessageSquare size={30}/><b>{t('Select a conversation')}</b><span>{t('Or create a new school conversation.')}</span></div>}</section></div>}
        {!['Overview','Students','Chatboard','Attendance','Meetings','Timeline','AI Reports','Homework','Exams','Announcements','Complaints','Suggestions','Feedback','Assistant','Billing','Analytics','Platform','Finance','Academics','Guardians','Teachers','Users','Audit Log','Delegations','Roles','Settings'].includes(active)&&<section className="panel coming"><div className="assistant-icon"><CheckCircle2/></div><h3>{active} module foundation</h3><p>This module is included in the product architecture and will be implemented in the next development phase.</p></section>}
        <footer>© 2026 Unified School · School management, connected.</footer>
      </div>
    </main>
    {showLogin&&<div className="modal-backdrop" role="presentation" onMouseDown={event=>{if(event.target===event.currentTarget&&authMode!=='mfa_recovery')setShowLogin(false)}}><form className="modal" role="dialog" aria-modal="true" aria-labelledby="login-title" onSubmit={authMode==='login'?login:authMode==='mfa'?submitMfaCode:authMode==='mfa_enroll'?confirmMfaEnrollment:authMode==='reset'?confirmPasswordReset:authMode==='verify'?confirmEmailVerification:event=>event.preventDefault()}>{authMode!=='mfa_recovery'&&<button type="button" className="modal-close" aria-label={t('Close sign in dialog')} onClick={()=>setShowLogin(false)}>×</button>}<div className="brand-icon" aria-hidden="true"><School/></div>
      {authMode==='login'&&<><h2 id="login-title">{t('Welcome back')}</h2><p>{t('Sign in to your school workspace.')}</p><label htmlFor="login-email">{t('Email')}</label><input id="login-email" ref={loginEmailRef} type="email" autoComplete="email" required value={email} onChange={e=>setEmail(e.target.value)}/><label htmlFor="login-password">{t('Password')}</label><input id="login-password" type="password" autoComplete="current-password" required value={password} onChange={e=>setPassword(e.target.value)}/><button className="primary full" type="submit">{t('Sign in')}</button><div className="login-links"><button type="button" className="text-btn" onClick={()=>openAuth('forgot')}>{t('Forgot password?')}</button><button type="button" className="text-btn" onClick={()=>openAuth('verify')}>{t('Verify email')}</button></div><div className="login-sso"><label htmlFor="login-sso-slug">{t('School slug')}</label><input id="login-sso-slug" value={ssoSlug} onChange={e=>setSsoSlug(e.target.value)} autoComplete="organization" placeholder="my-school"/><button className="outline-btn full" type="button" onClick={startSso} disabled={authBusy}>{authBusy?t('Redirecting…'):t('Continue with single sign-on')}</button></div><small>{t('First-time setup: register an administrator using the backend API documentation.')}</small></>}
      {authMode==='forgot'&&<><h2 id="login-title">{t('Reset password')}</h2><p>{t('Enter your account email and we will send a reset code.')}</p><label htmlFor="reset-email">{t('Email')}</label><input id="reset-email" type="email" autoComplete="email" required value={email} onChange={e=>setEmail(e.target.value)}/><button className="primary full" type="button" onClick={requestPasswordReset} disabled={authBusy}>{authBusy?t('Sending…'):t('Send reset code')}</button><div className="login-links"><button type="button" className="text-btn" onClick={()=>openAuth('login')}>{t('Back to sign in')}</button></div></>}
      {authMode==='reset'&&<><h2 id="login-title">{t('Choose a new password')}</h2><p>{t('Paste the reset code and set a new password.')}</p><label htmlFor="reset-code">{t('Reset code')}</label><input id="reset-code" value={authTokenInput} onChange={e=>setAuthTokenInput(e.target.value)} required autoComplete="one-time-code"/><label htmlFor="reset-password">{t('New password')}</label><input id="reset-password" type="password" autoComplete="new-password" required minLength={10} value={authNewPassword} onChange={e=>setAuthNewPassword(e.target.value)}/><button className="primary full" type="submit" disabled={authBusy}>{authBusy?t('Updating…'):t('Update password')}</button><div className="login-links"><button type="button" className="text-btn" onClick={()=>openAuth('login')}>{t('Back to sign in')}</button><button type="button" className="text-btn" onClick={requestPasswordReset} disabled={authBusy}>{t('Resend code')}</button></div></>}
      {authMode==='verify'&&<><h2 id="login-title">{t('Verify your email')}</h2><p>{t('Send a verification code, then paste it below.')}</p><label htmlFor="verify-email">{t('Email')}</label><input id="verify-email" type="email" autoComplete="email" required value={me?.email||email} readOnly={!!me?.email} onChange={e=>setEmail(e.target.value)}/><button className="primary full" type="button" onClick={requestEmailVerification} disabled={authBusy}>{authBusy?t('Sending…'):t('Send verification code')}</button><label htmlFor="verify-code">{t('Verification code')}</label><input id="verify-code" value={authTokenInput} onChange={e=>setAuthTokenInput(e.target.value)} required autoComplete="one-time-code"/><button className="primary full" type="submit" disabled={authBusy}>{authBusy?t('Verifying…'):t('Verify email')}</button><div className="login-links"><button type="button" className="text-btn" onClick={()=>openAuth('login')}>{t('Back to sign in')}</button></div></>}
      {authMode==='mfa'&&<><h2 id="login-title">{t('Two-step verification')}</h2><p>{t('Enter the 6-digit code from your authenticator app, or a recovery code.')}</p><label htmlFor="mfa-login-code">{t('Authentication code')}</label><input id="mfa-login-code" value={mfaCode} onChange={e=>setMfaCode(e.target.value)} required autoComplete="one-time-code" autoFocus/><button className="primary full" type="submit" disabled={authBusy||!mfaCode.trim()}>{authBusy?t('Verifying…'):t('Verify and sign in')}</button><div className="login-links"><button type="button" className="text-btn" onClick={()=>openAuth('login')}>{t('Back to sign in')}</button></div></>}
      {authMode==='mfa_enroll'&&<><h2 id="login-title">{t('Set up two-step verification')}</h2><p>{t('Your school requires multi-factor authentication before you can continue.')}</p>
        {authBusy&&!mfaAuthSetup&&<p>{t('Preparing your setup key…')}</p>}
        {mfaAuthSetup&&<div className="mfa-setup">
          <div className="mfa-qr-wrap"><QrCode value={mfaAuthSetup.otpauth_uri} label={t('Authenticator setup QR code')}/></div>
          <div className="mfa-setup-copy">
            <p>{t('Scan this code with an authenticator app, or enter the setup key manually.')}</p>
            <label>{t('Manual setup key')}</label>
            <code className="mfa-secret">{mfaAuthSetup.secret}</code>
            <small>{mfaAuthSetup.account}</small>
          </div>
        </div>}
        {mfaAuthSetup&&<><label htmlFor="mfa-enroll-code">{t('Authentication code')}</label><input id="mfa-enroll-code" value={mfaCode} onChange={e=>setMfaCode(e.target.value)} required autoComplete="one-time-code" autoFocus/><button className="primary full" type="submit" disabled={authBusy||!mfaCode.trim()}>{authBusy?t('Verifying…'):t('Enable and continue')}</button></>}
        <div className="login-links"><button type="button" className="text-btn" onClick={()=>openAuth('login')}>{t('Back to sign in')}</button></div></>}
      {authMode==='mfa_recovery'&&<><h2 id="login-title">{t('Save your recovery codes')}</h2><p>{t('These single-use recovery codes are shown only once. Store them somewhere safe. Each code can be used once if you lose access to your authenticator app.')}</p><ul className="recovery-codes">{mfaAuthCodes.map(code=><li key={code}><code>{code}</code></li>)}</ul><button type="button" className="outline-btn full" onClick={copyMfaAuthCodes}>{t('Copy recovery codes')}</button><button type="button" className="primary full" onClick={finishMfaRecovery}>{t('I have saved these codes')}</button></>}
      {ssoLoginError&&<div className="attendance-alert error" role="alert">{t(ssoLoginError)}</div>}
      {mfaError&&<div className="attendance-alert error" role="alert">{t(mfaError)}</div>}
      {(authError||(accessBlocked&&authMode==='login'))&&<div className="attendance-alert error" role="alert">{t(authError||accessBlocked)}</div>}
      {authMessage&&<div className="attendance-alert success" role="status">{authMessage}</div>}
      {authDevToken&&<small>Development code: <code>{authDevToken}</code></small>}
    </form></div>}
  </div>;
}
