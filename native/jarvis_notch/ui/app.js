(() => {
  "use strict";

  const API = "http://127.0.0.1:18765";
  const CANVAS_W = 920;

  // All 28 Dynamic Island state dimensions (matching exact polished proportions)
  const SIZES = {
    tucked: [64, 0],
    idle: [64, 0],
    hover: [132, 16],
    idle_dictate: [256, 30],
    idle_done: [68, 30],
    idle_otp: [256, 30],
    idle_activity: [268, 28],
    idle_privacy: [122, 18],
    idle_lock: [134, 24],
    idle_color: [172, 26],
    idle_net: [182, 26],
    idle_bt: [244, 26],
    idle_call: [184, 26],
    hover_call: [232, 36],
    idle_call_clock: [264, 26],
    hover_call_clock: [338, 36],
    idle_hud: [212, 26],
    idle_battery: [194, 26],
    idle_download: [248, 26],
    idle_clock: [156, 26],
    hover_clock: [242, 36],
    idle_music: [246, 26],
    hover_music: [276, 28],
    idle_music_clock: [326, 26],
    hover_music_clock: [404, 36],
    idle_music_call: [330, 26],
    hover_music_call: [408, 36],
    idle_music_call_clock: [406, 26],
    hover_music_call_clock: [498, 36],
    dashboard: [646, 150],
    dashboard_music: [492, 150],
    dashboard_music_cal: [762, 152],
    dashboard_music_tasks: [682, 152],
    tools: [640, 274],
    lyrics: [604, 248],
    toast: [436, 84],
    timer_done: [448, 84],
    suggestions: [524, 488],
    chat: [584, 360],
    chat_active: [584, 484],
    voice: [544, 308],
    spotlight: [548, 316],
    settings: [576, 362],
    incoming_call: [376, 66],
  };

  const EXPANDED = new Set([
    "dashboard", "tools", "lyrics", "chat", "voice", "suggestions", "toast", "timer_done", "spotlight", "settings", "incoming_call",
  ]);

  // Pure inline vector SVG icons — ZERO Windows emojis!
  const ICONS = {
    prev: `<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><rect x="2" y="3" width="2" height="10" rx="1"/><path d="M13 3.2v9.6a.6.6 0 0 1-.9.5L5.4 8.5a.6.6 0 0 1 0-1l6.7-4.8a.6.6 0 0 1 .9.5Z"/></svg>`,
    next: `<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><rect x="12" y="3" width="2" height="10" rx="1"/><path d="M3 3.2v9.6a.6.6 0 0 0 .9.5l6.7-4.8a.6.6 0 0 0 0-1L3.9 2.7a.6.6 0 0 0-.9.5Z"/></svg>`,
    play: `<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><path d="M4.2 2.8v10.4a.6.6 0 0 0 .9.5l8.1-5.2a.6.6 0 0 0 0-1L5.1 2.3a.6.6 0 0 0-.9.5Z"/></svg>`,
    pause: `<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><rect x="3.5" y="3" width="3.2" height="10" rx="1.2"/><rect x="9.3" y="3" width="3.2" height="10" rx="1.2"/></svg>`,
    lyrics: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><line x1="2.5" y1="4" x2="13.5" y2="4"/><line x1="2.5" y1="8" x2="11.5" y2="8"/><line x1="2.5" y1="12" x2="8.5" y2="12"/></svg>`,
    close: `<svg width="11" height="11" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="3" y1="3" x2="11" y2="11"/><line x1="11" y1="3" x2="3" y2="11"/></svg>`,
    speaker: `<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><path d="M2 6h2.8L8.4 3v10L4.8 10H2a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Z"/><path d="M10.8 5.4a3.6 3.6 0 0 1 0 5.2M12.7 3.6a6.2 6.2 0 0 1 0 8.8" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>`,
    speakerLow: `<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><path d="M3 6h2.8L9.4 3v10L5.8 10H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Z"/></svg>`,
    speakerMid: `<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><path d="M2.4 6h2.8L8.8 3v10L5.2 10H2.4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Z"/><path d="M11.2 5.4a3.6 3.6 0 0 1 0 5.2" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>`,
    muted: `<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><path d="M2 6h2.8L8.4 3v10L4.8 10H2a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Z"/><path d="M11 6l3.5 4M14.5 6L11 10" stroke="#ff453a" stroke-width="1.7" stroke-linecap="round"/></svg>`,
    clock: `<svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="8" cy="8.5" r="5.5"/><path d="M8 5.5v3l2 1.2M6.2 1.8h3.6"/></svg>`,
    mirror: `<svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="2" y="3.5" width="12" height="9" rx="2.4"/><circle cx="8" cy="8" r="2.2"/></svg>`,
    focus: `<svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="8" cy="8" r="5.8"/><circle cx="8" cy="8" r="2.2" fill="currentColor" stroke="none"/></svg>`,
    sun: `<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="#fbbf24" stroke-width="1.5" stroke-linecap="round"><circle cx="8" cy="8" r="3" fill="#fbbf24"/><path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M12.6 3.4l-1.1 1.1M4.5 11.5l-1.1 1.1"/></svg>`,
    moon: `<svg width="14" height="14" viewBox="0 0 16 16" fill="#93c5fd"><path d="M13.2 10.2A5.8 5.8 0 0 1 5.8 2.8a5.8 5.8 0 1 0 7.4 7.4Z"/></svg>`,
    cloud: `<svg width="15" height="15" viewBox="0 0 16 16" fill="#cbd5e1"><path d="M4.5 12.5h7.2a2.8 2.8 0 0 0 .4-5.6A4 4 0 0 0 4.3 6a2.6 2.6 0 0 0 .2 6.5Z"/></svg>`,
    rain: `<svg width="15" height="15" viewBox="0 0 16 16"><path d="M4.5 10.5h7.2a2.5 2.5 0 0 0 .4-5 3.6 3.6 0 0 0-7-.8 2.3 2.3 0 0 0-.6 5.8Z" fill="#cbd5e1"/><path d="M5.5 12.2l-.8 2M8.5 12.2l-.8 2M11.5 12.2l-.8 2" stroke="#38bdf8" stroke-width="1.4" stroke-linecap="round"/></svg>`,
    system: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="#93c5fd" stroke-width="1.4"><rect x="1.8" y="2.5" width="12.4" height="8.5" rx="2"/><path d="M5.5 13.5h5M8 11v2.5" stroke-linecap="round"/></svg>`,
    cpu: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="#38bdf8" stroke-width="1.4"><rect x="4" y="4" width="8" height="8" rx="1.5"/><path d="M6 1.8V4M10 1.8V4M6 12v2.2M10 12v2.2M1.8 6H4M1.8 10H4M12 6h2.2M12 10h2.2" stroke-linecap="round"/></svg>`,
    ram: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="#34d399" stroke-width="1.4"><rect x="2" y="4.2" width="12" height="7.6" rx="1.6"/><path d="M5.2 6.5v3M8 6.5v3M10.8 6.5v3" stroke-linecap="round"/></svg>`,
    disk: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="#fbbf24" stroke-width="1.4"><rect x="2.8" y="2" width="10.4" height="12" rx="2"/><circle cx="8" cy="7.5" r="2.4"/><circle cx="8" cy="7.5" r="0.8" fill="#fbbf24"/></svg>`,
    cal: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="#93c5fd" stroke-width="1.5"><rect x="2" y="3" width="12" height="11" rx="2"/><path d="M2 6.5h12M5.2 1.6v2.6M10.8 1.6v2.6" stroke-linecap="round"/></svg>`,
    bento: `<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><rect x="2" y="2" width="5" height="5" rx="1.4"/><rect x="9" y="2" width="5" height="5" rx="1.4"/><rect x="2" y="9" width="5" height="5" rx="1.4"/><rect x="9" y="9" width="5" height="5" rx="1.4"/></svg>`,
    sparkles: `<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><path d="M8 1.5l1.6 4.4 4.4 1.6-4.4 1.6L8 13.5l-1.6-4.4L2 7.5l4.4-1.6L8 1.5Z"/></svg>`,
    sparklesLg: `<svg width="20" height="20" viewBox="0 0 16 16" fill="currentColor"><path d="M8 1.2l1.8 4.6 4.6 1.8-4.6 1.8L8 14l-1.8-4.6L1.6 7.6l4.6-1.8L8 1.2Z"/></svg>`,
    back: `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M10.5 3.5L6 8l4.5 4.5"/></svg>`,
    chevron: `<svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6l4 4 4-4"/></svg>`,
    trash: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 4.2h11M6 4.2V2.8a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1v1.4M4.2 4.2l.7 9a1.2 1.2 0 0 0 1.2 1.1h3.8a1.2 1.2 0 0 0 1.2-1.1l.7-9"/></svg>`,
    screen: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="1.8" y="2.6" width="12.4" height="8.4" rx="2"/><path d="M5.5 13.6h5M8 11v2.6"/></svg>`,
    arrowUp: `<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 12.5V3.5M4 7.2L8 3.2l4 4"/></svg>`,
    globe: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="8" cy="8" r="6"/><ellipse cx="8" cy="8" rx="2.6" ry="6"/><path d="M2.4 6h11.2M2.4 10h11.2"/></svg>`,
    copy: `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="5.5" width="8" height="8" rx="1.6"/><path d="M10.5 5.5V3.8A1.3 1.3 0 0 0 9.2 2.5H3.8a1.3 1.3 0 0 0-1.3 1.3v5.4a1.3 1.3 0 0 0 1.3 1.3h1.7"/></svg>`,
    check: `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="#30d158" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 8.4l3 3 6.6-6.8"/></svg>`,
    eyedropper: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M10.8 2.4a1.8 1.8 0 0 1 2.6 2.6l-1.5 1.5.7.7-1.1 1.1-.8-.8-4.8 4.8-2.6.8.8-2.6 4.8-4.8-.8-.8 1.1-1.1.7.7 1.5-1.5Z"/></svg>`,
    tasks: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="12" height="12" rx="3"/><path d="M5.2 8.2l2 2 3.8-4.2"/></svg>`,
    plus: `<svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M8 3.2v9.6M3.2 8h9.6"/></svg>`,
    sliders: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2.5 5h11M2.5 11h11"/><circle cx="6" cy="5" r="1.6" fill="#07080b"/><circle cx="10.5" cy="11" r="1.6" fill="#07080b"/></svg>`,
    lock: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="3" y="7" width="10" height="7" rx="2"/><path d="M5.2 7V5a2.8 2.8 0 0 1 5.6 0v2"/></svg>`,
    wifi: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2.2 6.2a8.2 8.2 0 0 1 11.6 0M4.6 8.8a4.8 4.8 0 0 1 6.8 0M7 11.4a1.5 1.5 0 0 1 2 0"/></svg>`,
    hub: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="8" cy="8" r="2.3"/><circle cx="3" cy="4" r="1.4"/><circle cx="13" cy="4" r="1.4"/><circle cx="8" cy="13.5" r="1.4"/><path d="M4.2 4.8L6.2 6.5M11.8 4.8L9.8 6.5M8 10.3v1.8"/></svg>`,
    pin: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 2.5h6l-.8 4.2 2.3 2.3v1.2H3.5V9l2.3-2.3L5 2.5Z"/><path d="M8 10.2V14.5"/></svg>`,
    phone: `<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><path d="M3.6 2.2c.5-.3 1.2-.2 1.6.3l1.4 1.8c.3.5.3 1.1-.1 1.5l-.8.9c.7 1.3 1.8 2.4 3.1 3.1l.9-.8c.4-.4 1-.4 1.5-.1l1.8 1.4c.5.4.6 1.1.3 1.6-.6 1-1.7 1.6-2.9 1.4C6.5 12.6 3.4 9.5 2.7 5.6c-.2-1.2.4-2.3 1.4-2.9Z"/></svg>`,
    mic: `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="5.5" y="2" width="5" height="7.5" rx="2.5"/><path d="M3.2 7.5a4.8 4.8 0 0 0 9.6 0M8 12.3V14.5"/></svg>`,
    micOff: `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="5.5" y="2" width="5" height="7.5" rx="2.5"/><path d="M2.5 2.5l11 11"/></svg>`,
    bt: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 5l7 6-3.5 3V2l3.5 3-7 6"/></svg>`,
    battery: `<svg width="15" height="11" viewBox="0 0 18 12" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="1" y="1.5" width="13.5" height="9" rx="2"/><rect x="3" y="3.5" width="9.5" height="5" rx="1" fill="currentColor" stroke="none"/><path d="M16.2 4.5v3" stroke-linecap="round"/></svg>`,
    bell: `<svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="#ff9f0a" stroke-width="1.8" stroke-linecap="round"><path d="M10 2.5a5 5 0 0 0-5 5v3.2L3.5 13v1h13v-1L15 10.7V7.5a5 5 0 0 0-5-5Z"/><path d="M8.2 16a2 2 0 0 0 3.6 0"/></svg>`,
    search: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="7.2" cy="7.2" r="4.8"/><path d="M10.8 10.8l3 3"/></svg>`,
    gear: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="2.3"/><path d="M8 1.8v1.5M8 12.7v1.5M1.8 8h1.5M12.7 8h1.5M3.6 3.6l1.1 1.1M11.3 11.3l1.1 1.1M12.4 3.6l-1.1 1.1M4.7 11.3l-1.1 1.1"/></svg>`,
    phoneUp: `<svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor"><path d="M3.6 2.2c.5-.3 1.2-.2 1.6.3l1.4 1.8c.3.5.3 1.1-.1 1.5l-.8.9c.7 1.3 1.8 2.4 3.1 3.1l.9-.8c.4-.4 1-.4 1.5-.1l1.8 1.4c.5.4.6 1.1.3 1.6-.6 1-1.7 1.6-2.9 1.4C6.5 12.6 3.4 9.5 2.7 5.6c-.2-1.2.4-2.3 1.4-2.9Z"/></svg>`,
    phoneDown: `<svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor"><path d="M21.4 14.7c-1.8-1.5-5.2-2.7-9.4-2.7s-7.6 1.2-9.4 2.7c-.7.6-.8 1.6-.2 2.3l1.3 1.5c.6.7 1.6.8 2.3.2l2.1-1.6c.4-.3.6-.8.6-1.3v-1.3c1-.2 2.1-.3 3.3-.3s2.3.1 3.3.3v1.3c0 .5.2 1 .6 1.3l2.1 1.6c.7.6 1.7.5 2.3-.2l1.3-1.5c.6-.7.5-1.7-.2-2.3Z"/></svg>`,
    folder: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="1.7" stroke-linecap="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/></svg>`,
    spotify: `<svg width="14" height="14" viewBox="0 0 24 24" fill="#1ed760"><circle cx="12" cy="12" r="11"/><path d="M7 9.8c3.6-1 7.6-.8 10.5.7M7.7 13.1c2.9-.8 6.2-.6 8.6.6M8.3 16.2c2.3-.6 4.9-.5 6.8.5" fill="none" stroke="#07080b" stroke-width="2" stroke-linecap="round"/></svg>`,
    apple_music: `<svg width="14" height="14" viewBox="0 0 24 24" fill="#fc3c44"><rect width="24" height="24" rx="6"/><path d="M16 7v7.5a2 2 0 1 1-1.5-1.9V9.3l-5 1.1v5.6a2 2 0 1 1-1.5-1.9V8.5L16 7Z" fill="#fff"/></svg>`,
    youtube_music: `<svg width="14" height="14" viewBox="0 0 24 24" fill="#ff0033"><circle cx="12" cy="12" r="11"/><circle cx="12" cy="12" r="6.5" fill="none" stroke="#fff" stroke-width="1.6"/><polygon points="10.2,9 15.5,12 10.2,15" fill="#fff"/></svg>`,
    youtube: `<svg width="14" height="14" viewBox="0 0 24 24" fill="#ff0033"><rect x="1.5" y="4.5" width="21" height="15" rx="4.5"/><polygon points="10,8.5 16,12 10,15.5" fill="#fff"/></svg>`,
    soundcloud: `<svg width="14" height="14" viewBox="0 0 24 24" fill="#ff5500"><path d="M10.5 17h7.3a3.2 3.2 0 0 0 .3-6.4 4.8 4.8 0 0 0-9.1-1.2V17h1.5ZM6.5 10.8V17M4 12.2V17" stroke="#ff5500" stroke-width="2" stroke-linecap="round"/></svg>`,
  };

  function ipc(obj) {
    try { window.ipc.postMessage(JSON.stringify(obj)); } catch (_) {}
  }

  async function apiPost(path, body = {}) {
    try {
      const r = await fetch(`${API}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      return await r.json();
    } catch (_) {
      return {};
    }
  }

  // ================= STATE =================
  let state = "idle";
  let curW = 64, curH = 0;
  let velW = 0, velH = 0;
  let targetW = 64, targetH = 0;
  let lastAnimTs = performance.now();
  let lastDashboardKey = "";
  let pinned = false;
  let musicDrawer = null; // null (compact music-only) | "cal" | "tasks"
  let hasMessages = false;
  let chatWithScreen = false;
  let chatBusy = false;
  let activeToolTab = 0;
  let activeHubTab = 0;
  let activeVoiceTab = 0;
  let voiceosSettings = { polish_style: "light", duck_audio: true, screen_ctx: "auto", speak_reply: true, wake_word: true };
  let preDictVol = null;
  let wakeDucked = false;
  let lastVosHistSig = "";
  let smartStackIdx = Math.max(0, Math.min(3, Number(localStorage.getItem("jarvis_ss_idx") || 0)));
  let lastSsWheel = 0;
  let wheelVals = [0, 15, 0];
  let parkedFiles = [];
  let mirrorStream = null;
  let mirrorLightOn = false;

  // Live hardware & backend state
  let hw = { spk: 0, mic: 0, vol: 0.5, muted: false, mx: -100, my: -100, inside: false, topStrip: false, cpu: 0, ram: 0, disk: 0, callActive: false, callMuted: false };
  let be = null;
  let lastCoverSeq = 0;
  let lastToastSeq = 0;
  let lastUiCmdSeq = 0;
  let lastIncomingSeq = 0;
  let lastAirdropSeq = 0;
  let liveActIdx = 0;
  let lastVol = -1, lastMuted = null;
  let callStartTs = 0;

  // Transient HUD timers (ms timestamps)
  let hudUntil = 0, hudKind = "vol", hudPct = 50, hudMuted = false;
  let lockUntil = 0, lockTxt = "";
  let colorUntil = 0, colorHex = "#38BDF8";
  let battUntil = 0, battPct = 100, battChg = false;
  let netUntil = 0, netOnline = true;
  let btUntil = 0, btName = "", btConn = true;
  let toastTimer = null;
  let chimeTimer = null;
  let hoverGraceUntil = 0;
  let prevDictHold = false;
  let dictLocalActive = false;
  let dictLocalPhase = "idle";
  let dictLocalMode = "dictate";
  const dictBars = [0.16, 0.22, 0.28, 0.24, 0.20, 0.16];
  let dictPhase = 0;

  // 60fps Audio Visualizer smoothing arrays, 3-band DSP (Bass/Mid/Treble), living album gradient & scrolling lyrics reel
  const visBars = [0.16, 0.22, 0.26, 0.23, 0.19, 0.15];
  const callBars = [0.12, 0.12, 0.12, 0.12, 0.12, 0.12];
  let smoothSpk = 0, avgSpk = 0, smoothMic = 0;
  let smBass = 0, smMid = 0, smTreble = 0, avgBass = 0, avgTreble = 0;
  let gBass = 0, gMid = 0, gTreb = 0;
  let curPal = [[56, 189, 248], [168, 85, 247], [52, 211, 153]];
  let tgtPal = [[56, 189, 248], [168, 85, 247], [52, 211, 153]];
  let visPhase = 0, callPhase = 0, orbPhase = 0;
  let bassPhase = 0, midPhase = 0, trebPhase = 0;
  let lastReelKey = "", lastReelIdx = -99;
  let reelLineEls = [];

  // DOM refs
  const bgPath = document.getElementById("island-bg-path");
  const clipPathEl = document.getElementById("island-clip-path");
  const rimPath = document.getElementById("island-rim-path");
  const ambientGroup = document.getElementById("ambient-group");
  let lastSpkTier = "";

  function volumeIconTier(pct, muted) {
    if (muted || pct <= 0) return "muted";
    if (pct <= 33) return "speakerLow";
    if (pct <= 66) return "speakerMid";
    return "speaker";
  }
  const glow1 = document.getElementById("ambient-glow-1");
  const glow2 = document.getElementById("ambient-glow-2");
  const glow3 = document.getElementById("ambient-glow-3");
  const shell = document.getElementById("notch-shell");
  const pillLayer = document.getElementById("pill-layer");
  const pagesLayer = document.getElementById("pages-layer");

  function fmtMMSS(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  // ================= SILKY ZERO-BOUNCE CRITICALLY DAMPED SPRING ENGINE =================
  function stepCriticalSpring(cur, vel, tgt, dt, omega) {
    // Exact closed-form critically damped spring (ζ = 1.0): zero overshoot, zero bounce, C1 velocity-continuous!
    const x = cur - tgt;
    const exp = Math.exp(-omega * dt);
    const c2 = vel + omega * x;
    const nextVal = tgt + (x + c2 * dt) * exp;
    const nextVel = (vel - c2 * omega * dt) * exp;
    if (Math.abs(nextVal - tgt) < 0.08 && Math.abs(nextVel) < 0.6) {
      return [tgt, 0];
    }
    return [nextVal, nextVel];
  }

  function isMusicActive() {
    const m = be && be.media;
    return Boolean(m && (m.playing || m.paused_grace));
  }

  function resolveSizeKey(st) {
    if (st === "chat" && hasMessages) return "chat_active";
    if (st === "dashboard") {
      if (isMusicActive()) {
        if (musicDrawer === "cal") return "dashboard_music_cal";
        if (musicDrawer === "tasks") return "dashboard_music_tasks";
        return "dashboard_music";
      }
      return "dashboard";
    }
    return st;
  }

  function syncDashboardLayout() {
    const hasMusic = isMusicActive();
    const dashEl = document.getElementById("page-dashboard");
    const musicSec = document.getElementById("dash-music-sec");
    const calSec = document.getElementById("dash-cal-sec");
    const calDiv = document.getElementById("dash-cal-div");
    const ssSec = document.getElementById("smart-stack");
    const railEl = document.getElementById("dash-rail");
    const btnCal = document.getElementById("btn-dash-cal");
    const btnTasks = document.getElementById("btn-dash-tasks");

    if (!hasMusic) {
      musicDrawer = null;
      musicSec.classList.add("hidden");
      calSec.classList.remove("hidden");
      calDiv.classList.remove("hidden");
      ssSec.classList.remove("hidden");
      railEl.classList.remove("music-compact");
      dashEl.classList.remove("dash-music-only");
      btnCal.classList.add("hidden");
      btnTasks.classList.add("hidden");
      btnCal.classList.remove("active");
      btnTasks.classList.remove("active");
    } else {
      musicSec.classList.remove("hidden");
      railEl.classList.add("music-compact");
      btnCal.classList.remove("hidden");
      btnTasks.classList.remove("hidden");
      const showCal = musicDrawer === "cal";
      const showTasks = musicDrawer === "tasks";
      calSec.classList.toggle("hidden", !showCal);
      calDiv.classList.add("hidden");
      ssSec.classList.toggle("hidden", !showTasks);
      dashEl.classList.toggle("dash-music-only", !showCal && !showTasks);
      btnCal.classList.toggle("active", showCal);
      btnTasks.classList.toggle("active", showTasks);
    }
  }

  function setState(next, durMs = 520) {
    if (state === next && next !== "dashboard" && next !== "chat") return;
    const prev = state;
    if (prev === "dashboard" && next !== "dashboard") musicDrawer = null;
    if (prev === "tools" && next !== "tools") stopMirrorCamera();
    if (prev === "timer_done" && next !== "timer_done") stopChimeLoop();
    if (prev === "toast" && next !== "toast" && toastTimer) { clearTimeout(toastTimer); toastTimer = null; }

    state = next;
    const key = resolveSizeKey(next);
    let [tw, th] = SIZES[key] || SIZES.idle;
    // Extra room for privacy dots on compact pills
    const priv = be && be.privacy;
    if (!EXPANDED.has(next) && key !== "idle" && key !== "tucked" && priv && (priv.mic || priv.cam)) {
      tw += 18;
    }

    if (Math.abs(tw - targetW) > 0.5 || Math.abs(th - targetH) > 0.5) {
      targetW = tw;
      targetH = th;
      const isExp = EXPANDED.has(next);
      ipc({ cmd: "bounds", w: tw, h: th, expanded: isExp, pinned });
    }
    if (next === "dashboard") lastDashboardKey = key;

    syncVisibleLayers(prev !== next);
  }

  function updateIslandSVG(nw, nh) {
    if (nh <= 0.25) {
      bgPath.setAttribute("d", "");
      clipPathEl.setAttribute("d", "");
      if (rimPath) rimPath.setAttribute("d", "");
      shell.style.width = "0px";
      shell.style.height = "0px";
      shell.style.opacity = "0";
      shell.style.visibility = "hidden";
      return;
    }
    const cx = CANVAS_W * 0.5;
    const left = cx - nw * 0.5;
    const right = cx + nw * 0.5;
    // Continuous Apple concave outer ear fillets & smooth squircle corner radius (zero jumps)
    const ear = Math.min(18, nh * 0.56);
    const r = nh <= 31 ? nh * 0.58 : Math.min(30, 18 + (nh - 31) * (12 / 48));
    const yBot = Math.max(ear, nh - r);
    const d = `M ${left - ear} 0 Q ${left} 0 ${left} ${ear} L ${left} ${yBot} Q ${left} ${nh} ${left + r} ${nh} L ${right - r} ${nh} Q ${right} ${nh} ${right} ${yBot} L ${right} ${ear} Q ${right} 0 ${right + ear} 0 Z`;
    bgPath.setAttribute("d", d);
    clipPathEl.setAttribute("d", d);
    if (rimPath) rimPath.setAttribute("d", d);
    shell.style.width = `${nw.toFixed(1)}px`;
    shell.style.height = `${nh.toFixed(1)}px`;
    shell.style.borderBottomLeftRadius = `${r.toFixed(1)}px`;
    shell.style.borderBottomRightRadius = `${r.toFixed(1)}px`;
    shell.style.opacity = nh < 10 ? Math.min(1, nh / 10).toFixed(3) : "1";
    shell.style.visibility = "visible";
  }

  function syncVisibleLayers(stateChanged = true) {
    const isExp = EXPANDED.has(state);
    pillLayer.classList.toggle("is-expanded", isExp);
    pagesLayer.classList.toggle("hidden", !isExp);
    if (isExp) {
      const map = {
        dashboard: "page-dashboard",
        tools: "page-tools",
        lyrics: "page-lyrics",
        chat: "page-chat",
        voice: "page-voice",
        suggestions: "page-suggestions",
        toast: "page-toast",
        timer_done: "page-timer-done",
        spotlight: "page-spotlight",
        settings: "page-settings",
        incoming_call: "page-incoming-call",
      };
      const targetId = map[state];
      document.querySelectorAll(".page").forEach((el) => {
        el.classList.toggle("hidden", el.id !== targetId);
      });
      if (state === "dashboard") syncDashboardLayout();
      if (stateChanged) {
        pagesLayer.classList.remove("visible");
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            if (EXPANDED.has(state)) pagesLayer.classList.add("visible");
          });
        });
      } else if (!pagesLayer.classList.contains("visible")) {
        requestAnimationFrame(() => pagesLayer.classList.add("visible"));
      }
      if (state === "chat" && stateChanged) {
        ipc({ cmd: "focus_window" });
        setTimeout(() => document.getElementById("chat-input").focus(), 60);
      }
      if (state === "spotlight" && stateChanged) {
        ipc({ cmd: "focus_window" });
        const inp = document.getElementById("spot-input");
        if (inp) { inp.value = ""; setTimeout(() => inp.focus(), 50); }
        runSpotlightSearch("");
      }
      if (state === "settings" && stateChanged) {
        loadSettingsPage();
      }
      if (state === "tools" && activeToolTab === 2) startMirrorCamera();
      if (state === "lyrics" && stateChanged) requestAnimationFrame(recenterLyricsReel);
    } else {
      pagesLayer.classList.remove("visible");
      const activePill =
        state === "hover" ? "pill-hover" :
        state === "idle_dictate" ? "pill-dictate" :
        state === "idle_done" ? "pill-done" :
        state === "idle_otp" ? "pill-otp" :
        state === "idle_activity" ? "pill-activity" :
        state === "idle_privacy" ? "pill-privacy" :
        state === "idle_hud" ? "pill-hud" :
        state === "idle_lock" ? "pill-lock" :
        state === "idle_color" ? "pill-color" :
        state === "idle_battery" ? "pill-battery" :
        state === "idle_net" ? "pill-net" :
        state === "idle_bt" ? "pill-bt" :
        state === "idle_download" ? "pill-download" :
        (state === "idle_call" || state === "hover_call" || state === "idle_call_clock" || state === "hover_call_clock") ? "pill-call" :
        (state === "idle_clock" || state === "hover_clock") ? "pill-clock" :
        (state.startsWith("idle_music") || state.startsWith("hover_music")) ? "pill-music" :
        "";
      document.querySelectorAll(".pill-view").forEach((el) => {
        el.classList.toggle("hidden", el.id !== activePill);
      });
      if (activePill === "pill-done" && stateChanged) {
        const svg = document.getElementById("done-tick-svg");
        if (svg) {
          svg.classList.remove("animate");
          void svg.getBoundingClientRect();
          svg.classList.add("animate");
        }
      } else if (activePill === "pill-call") {
        const isHov = state === "hover_call" || state === "hover_call_clock";
        const hasClk = state === "idle_call_clock" || state === "hover_call_clock";
        document.getElementById("call-mute-btn").classList.toggle("hidden", !isHov);
        document.getElementById("call-clock-ext").classList.toggle("hidden", !hasClk);
        document.getElementById("cc-cancel-btn").classList.toggle("hidden", !(hasClk && isHov));
      } else if (activePill === "pill-clock") {
        document.getElementById("clk-hover-lbl").classList.toggle("hidden", state !== "hover_clock");
        document.getElementById("clk-cancel-btn").classList.toggle("hidden", state !== "hover_clock");
      } else if (activePill === "pill-music") {
        const isHov = state.startsWith("hover_music");
        const hasCall = state.includes("_call");
        const hasClk = state.includes("_clock");
        document.getElementById("mini-marquee-wrap").classList.toggle("hidden", isHov);
        document.getElementById("mini-controls").classList.toggle("hidden", !isHov);
        document.getElementById("music-call-ext").classList.toggle("hidden", !hasCall);
        document.getElementById("mc-call-mute-btn").classList.toggle("hidden", !(hasCall && isHov));
        document.getElementById("music-clock-ext").classList.toggle("hidden", !hasClk);
        document.getElementById("mc-cancel-btn").classList.toggle("hidden", !(hasClk && isHov));
      }
    }

    // Smooth living interior album gradient visibility (colors auto-crossfade at 60fps in animLoop!)
    const isMusicPill = state.startsWith("idle_music") || state.startsWith("hover_music");
    const isDashMusic = state === "dashboard" && resolveSizeKey("dashboard").startsWith("dashboard_music");
    const isLyrics = state === "lyrics";
    const hasMusic = isMusicActive();
    if (hasMusic && (isLyrics || isDashMusic || isMusicPill)) {
      ambientGroup.setAttribute("opacity", isLyrics ? "0.58" : (isDashMusic ? "0.38" : "0.26"));
    } else {
      ambientGroup.setAttribute("opacity", "0");
    }
  }

  // ================= 60FPS CANVAS VISUALIZERS =================
  function draw6Bars(canvasId, bars, colors) {
    const cv = document.getElementById(canvasId);
    if (!cv) return;
    const ctx = cv.getContext("2d");
    const w = cv.width, h = cv.height;
    ctx.clearRect(0, 0, w, h);
    const bw = 3, gap = 2.6;
    const startX = (w - (6 * bw + 5 * gap)) * 0.5;
    for (let i = 0; i < 6; i++) {
      const bh = Math.max(2.6, Math.min(h - 3, bars[i] * (h - 2)));
      const bx = startX + i * (bw + gap);
      const by = (h - bh) * 0.5;
      const c = colors[i];
      ctx.save();
      ctx.shadowColor = `rgba(${c[0]},${c[1]},${c[2]},0.75)`;
      ctx.shadowBlur = 5;
      ctx.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      ctx.beginPath();
      ctx.roundRect(bx, by, bw, bh, 1.5);
      ctx.fill();
      ctx.restore();
    }
  }

  function drawVoiceOrb() {
    const cv = document.getElementById("voice-orb");
    if (!cv || state !== "voice") return;
    const ctx = cv.getContext("2d");
    const w = cv.width, h = cv.height, cx = w / 2, cy = h / 2;
    ctx.clearRect(0, 0, w, h);
    const recording = be && be.voice && be.voice.recording;
    const energy = Math.min(1, (hw.mic * 2.2) + (hw.spk * 1.4));
    orbPhase += 0.045 + energy * 0.08;
    const baseR = 38 + energy * 14 + Math.sin(orbPhase) * 3;
    const grad = ctx.createRadialGradient(
      cx + Math.cos(orbPhase) * 8, cy + Math.sin(orbPhase * 1.3) * 8, 6,
      cx, cy, baseR + 18
    );
    if (recording) {
      grad.addColorStop(0, "rgba(56, 189, 248, 0.95)");
      grad.addColorStop(0.5, "rgba(168, 85, 247, 0.72)");
      grad.addColorStop(1, "rgba(56, 189, 248, 0)");
    } else {
      grad.addColorStop(0, "rgba(96, 165, 250, 0.85)");
      grad.addColorStop(0.55, "rgba(56, 189, 248, 0.35)");
      grad.addColorStop(1, "rgba(56, 189, 248, 0)");
    }
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(cx, cy, baseR + 18, 0, Math.PI * 2);
    ctx.fill();
  }

  // Main 60fps animation frame
  function animLoop(now) {
    const dt = Math.min(0.035, Math.max(0.001, (now - lastAnimTs) / 1000));
    lastAnimTs = now;
    // Distinct Apple expansion (lush, silky) vs brisk retraction (clean bezel tuck) spring constants
    const expanding = (targetH > curH + 0.5) || (targetW > curW + 0.5);
    const omega = expanding ? 13.6 : 16.0;
    [curW, velW] = stepCriticalSpring(curW, velW, targetW, dt, omega);
    [curH, velH] = stepCriticalSpring(curH, velH, targetH, dt, omega);
    updateIslandSVG(curW, curH);

    // Volume-compensated live WASAPI peak + real 3-band WASAPI Loopback DSP (Bass / Mids / Treble)
    const volComp = Math.max(0.16, hw.vol || 0.5);
    const compSpk = hw.muted ? 0 : (hw.spk / volComp);
    const rawSpk = compSpk > 1.5e-4 ? Math.max(0, Math.min(1, (20 * Math.log10(compSpk) + 54) / 53)) : 0;
    const rawMic = hw.mic > 1.5e-4 ? Math.max(0, Math.min(1, (20 * Math.log10(hw.mic) + 48) / 47)) : 0;
    smoothSpk += (rawSpk - smoothSpk) * (rawSpk > smoothSpk ? 0.48 : 0.14);
    avgSpk += (rawSpk - avgSpk) * 0.04;
    const beatPunch = Math.max(0, Math.min(0.45, (rawSpk - avgSpk) * 1.8));
    smoothMic += (rawMic - smoothMic) * (rawMic > smoothMic ? 0.40 : 0.14);

    // Real 3-band perceptual dB loopback energy (Bass / Vocals-Mids / Treble-Air, already dB-calibrated in Rust!)
    const rawB = hw.muted ? 0 : Math.min(1, hw.bass || 0);
    const rawM = hw.muted ? 0 : Math.min(1, hw.mid || 0);
    const rawT = hw.muted ? 0 : Math.min(1, hw.treble || 0);
    const hasLoopback = (rawB + rawM + rawT) > 0.01;
    const tgtB = hasLoopback ? rawB : smoothSpk;
    const tgtM = hasLoopback ? rawM : smoothSpk * 0.90;
    const tgtT = hasLoopback ? rawT : Math.min(1, smoothSpk * 0.72 + beatPunch * 0.9);

    smBass += (tgtB - smBass) * (tgtB > smBass ? 0.42 : 0.11);
    smMid += (tgtM - smMid) * (tgtM > smMid ? 0.34 : 0.12);
    smTreble += (tgtT - smTreble) * (tgtT > smTreble ? 0.52 : 0.16);
    avgBass += (smBass - avgBass) * 0.045;
    avgTreble += (smTreble - avgTreble) * 0.06;
    const kickHit = Math.max(0, Math.min(0.65, (smBass - avgBass) * 2.4));
    const trebSpark = Math.max(0, Math.min(0.65, (smTreble - avgTreble) * 2.6));

    // Ultra-velvet liquid envelopes exclusively for the background orbs (visualizer stays snappy!)
    gBass += (Math.min(1, smBass + kickHit * 0.45) - gBass) * 0.055;
    gMid += (smMid - gMid) * 0.05;
    gTreb += (Math.min(1, smTreble + trebSpark * 0.4) - gTreb) * 0.065;

    // Smooth 60fps RGB color crossfade whenever a new song's album palette arrives (zero touch needed!)
    if (isMusicActive() && be && be.media && be.media.palette && be.media.palette.length >= 3) {
      tgtPal = be.media.palette;
    } else if (!isMusicActive()) {
      tgtPal = [[56, 189, 248], [168, 85, 247], [52, 211, 153]];
    }
    let palMoved = false;
    for (let i = 0; i < 3; i++) {
      for (let c = 0; c < 3; c++) {
        const diff = tgtPal[i][c] - curPal[i][c];
        if (Math.abs(diff) > 0.15) {
          curPal[i][c] += diff * 0.055;
          palMoved = true;
        }
      }
    }
    if (palMoved || ambientGroup.getAttribute("opacity") !== "0") {
      const r0 = Math.round(curPal[0][0]), g0 = Math.round(curPal[0][1]), b0 = Math.round(curPal[0][2]);
      const c0 = `rgb(${r0},${g0},${b0})`;
      const c1 = `rgb(${Math.round(curPal[1][0])},${Math.round(curPal[1][1])},${Math.round(curPal[1][2])})`;
      const c2 = `rgb(${Math.round(curPal[2][0])},${Math.round(curPal[2][1])},${Math.round(curPal[2][2])})`;
      document.documentElement.style.setProperty("--vol-accent", `${r0}, ${g0}, ${b0}`);
      document.getElementById("ag1-s0").setAttribute("stop-color", c0);
      document.getElementById("ag1-s1").setAttribute("stop-color", c0);
      document.getElementById("ag2-s0").setAttribute("stop-color", c1);
      document.getElementById("ag2-s1").setAttribute("stop-color", c1);
      document.getElementById("ag3-s0").setAttribute("stop-color", c2);
      document.getElementById("ag3-s1").setAttribute("stop-color", c2);
    }

    // Animate 3-orb album mesh gradient as a slow, dreamy liquid aurora flowing smoothly with Bass, Vocals & Treble
    if (ambientGroup.getAttribute("opacity") !== "0") {
      const isLyrics = state === "lyrics";
      const isDash = state === "dashboard";
      const boost = isLyrics ? 1.15 : (isDash ? 0.9 : 0.7);

      // Slow, silky orbital drift (~5x gentler) that accelerates gracefully with the music
      bassPhase += (0.0022 + gBass * 0.0055) * boost;
      midPhase += (0.0026 + gMid * 0.0062) * boost;
      trebPhase += (0.0034 + gTreb * 0.0075) * boost;

      const cx = CANVAS_W * 0.5;
      const spreadX = isLyrics ? curW * 0.34 : (isDash ? curW * 0.25 : curW * 0.30);
      const baseY = curH * 0.52;
      const spreadY = Math.max(12, curH * 0.26);
      const anchorX = (isDash && musicDrawer !== null) ? (cx - curW * 0.16) : cx;

      // Orb 1 (Primary Album Color — Bass): slow hypnotic drift + warm swell on kicks
      glow1.setAttribute("cx", (anchorX - spreadX * 0.45 + Math.cos(bassPhase) * spreadX * 0.48).toFixed(1));
      glow1.setAttribute("cy", (baseY + Math.sin(bassPhase * 0.78) * spreadY * 0.85).toFixed(1));
      glow1.setAttribute("rx", ((isLyrics ? 240 : Math.max(108, curW * 0.32)) * (1 + gBass * 0.28)).toFixed(1));
      glow1.setAttribute("ry", ((isLyrics ? 155 : Math.max(54, curH * 1.12)) * (1 + gBass * 0.30)).toFixed(1));

      // Orb 2 (Secondary Album Color — Vocals/Mids): glides & breathes smoothly with the singer
      glow2.setAttribute("cx", (anchorX + spreadX * 0.30 + Math.sin(midPhase * 0.85 + 1.6) * spreadX * 0.52).toFixed(1));
      glow2.setAttribute("cy", (baseY + Math.cos(midPhase * 0.92 + 0.7) * spreadY * 0.85).toFixed(1));
      glow2.setAttribute("rx", ((isLyrics ? 250 : Math.max(114, curW * 0.34)) * (1 + gMid * 0.24)).toFixed(1));
      glow2.setAttribute("ry", ((isLyrics ? 162 : Math.max(56, curH * 1.15)) * (1 + gMid * 0.26)).toFixed(1));

      // Orb 3 (Accent Album Color — Treble/Air): gentle airy shimmer on cymbals & high notes
      glow3.setAttribute("cx", (cx + Math.cos(trebPhase * 0.95 + 3.2) * spreadX * 0.62).toFixed(1));
      glow3.setAttribute("cy", (baseY + Math.sin(trebPhase * 1.02 + 2.1) * spreadY * 0.78).toFixed(1));
      glow3.setAttribute("rx", ((isLyrics ? 215 : Math.max(94, curW * 0.27)) * (1 + gTreb * 0.28)).toFixed(1));
      glow3.setAttribute("ry", ((isLyrics ? 138 : Math.max(48, curH * 1.02)) * (1 + gTreb * 0.28)).toFixed(1));

      // Silky luminosity breathe with overall song energy
      const baseOp = isLyrics ? 0.54 : (isDash ? 0.36 : 0.24);
      const dynOp = Math.min(0.80, baseOp + gBass * 0.12 + gMid * 0.08 + gTreb * 0.07);
      ambientGroup.setAttribute("opacity", dynOp.toFixed(3));
    }

    // Real 3-Band 6-Bar Spectrum Visualizer (Bars 0-1: Bass, Bars 2-3: Vocals/Mids, Bars 4-5: Treble/Hi-Hats!)
    visPhase += 0.05 + smoothSpk * 0.10;
    const bandDrives = [
      Math.min(1, smBass * 0.95 + kickHit * 0.55),
      Math.min(1, smBass * 0.72 + smMid * 0.45 + kickHit * 0.35),
      Math.min(1, smMid * 1.08 + beatPunch * 0.35),
      Math.min(1, smMid * 0.85 + smTreble * 0.40),
      Math.min(1, smTreble * 1.05 + trebSpark * 0.45),
      Math.min(1, smTreble * 0.82 + trebSpark * 0.55),
    ];
    const offs = [0.0, 1.15, 2.35, 3.55, 4.75, 5.85];
    for (let i = 0; i < 6; i++) {
      const wave = 0.76 + 0.24 * (0.5 + 0.5 * Math.sin(visPhase + offs[i]));
      const driven = bandDrives[i] > 0.02 ? Math.min(1.0, bandDrives[i] * wave) : 0.0;
      const target = Math.max(0.14, driven);
      visBars[i] += (target - visBars[i]) * (target > visBars[i] ? 0.46 : 0.15);
    }
    if (state.startsWith("idle_music") || state.startsWith("hover_music")) {
      const p0 = [Math.round(curPal[0][0]), Math.round(curPal[0][1]), Math.round(curPal[0][2])];
      const p1 = [Math.round(curPal[1][0]), Math.round(curPal[1][1]), Math.round(curPal[1][2])];
      const p2 = [Math.round(curPal[2][0]), Math.round(curPal[2][1]), Math.round(curPal[2][2])];
      draw6Bars("music-vis", visBars, [p0, p0, p1, p1, p2, p2]);
    }

    if (state === "idle_dictate") {
      dictPhase += 0.10 + smoothMic * 0.12;
      const dPhase = (be && be.dictate && be.dictate.phase) || dictLocalPhase;
      const dMode = (be && be.dictate && be.dictate.mode) || dictLocalMode;
      for (let i = 0; i < 6; i++) {
        const wave = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(dictPhase + i * 1.05));
        const lvl = dPhase === "listening" ? Math.max(0.22, smoothMic * 1.35) : (dPhase === "polishing" ? 0.45 : 0.16);
        const tgt = Math.min(1.0, Math.max(0.14, lvl * wave));
        dictBars[i] += (tgt - dictBars[i]) * 0.32;
      }
      const cA = dPhase === "done" ? [48, 209, 88] : (dPhase === "polishing" ? [168, 85, 247] : (dMode === "rewrite" ? [255, 159, 10] : [56, 189, 248]));
      const cB = dPhase === "done" ? [52, 211, 153] : (dPhase === "polishing" ? [192, 132, 252] : (dMode === "rewrite" ? [251, 191, 36] : [125, 211, 252]));
      draw6Bars("dict-vis", dictBars, [cA, cB, cA, cB, cA, cB]);
    }

    if (hw.callActive) {
      callPhase += 0.05;
      const myLvl = hw.callMuted ? 0 : smoothMic;
      for (let i = 0; i < 6; i++) {
        const lvl = i < 3 ? myLvl : smoothSpk;
        const w = 0.42 + 0.58 * (0.5 + 0.5 * Math.sin(callPhase + i * 1.05));
        const tgt = Math.max(0.14, lvl * w);
        callBars[i] += (tgt - callBars[i]) * 0.20;
      }
      const callDurTxt = fmtMMSS((Date.now() - callStartTs) / 1000);
      if (state === "idle_call" || state === "hover_call" || state === "idle_call_clock" || state === "hover_call_clock") {
        const myC = hw.callMuted ? [255, 69, 58] : [48, 209, 88];
        const otC = [255, 159, 10];
        draw6Bars("call-vis", callBars, [myC, myC, myC, otC, otC, otC]);
        document.getElementById("call-dur").textContent = callDurTxt;
      } else if (state.includes("_call")) {
        document.getElementById("mc-call-dur").textContent = callDurTxt;
      }
    }

    // Subtle vocal-energy glow on the active scrolling lyric line
    if (state === "lyrics" && lastReelIdx >= 0 && lastReelIdx < reelLineEls.length) {
      const pal0 = (be && be.media && be.media.palette && be.media.palette[0]) || [56, 189, 248];
      const glowPx = Math.round(10 + smoothSpk * 16);
      reelLineEls[lastReelIdx].style.setProperty(
        "--lyr-glow",
        `0 0 ${glowPx}px rgba(${pal0[0]},${pal0[1]},${pal0[2]},${(0.32 + smoothSpk * 0.42).toFixed(2)})`
      );
    }

    drawVoiceOrb();
    requestAnimationFrame(animLoop);
  }

  function duckAudioForDictation() {
    if (voiceosSettings.duck_audio !== false && !hw.muted && hw.vol > 0.08 && preDictVol === null) {
      preDictVol = hw.vol;
      ipc({ cmd: "set_volume", val: 0.04 });
    }
  }
  function restoreAudioAfterDictation() {
    if (preDictVol !== null) {
      const restore = preDictVol;
      preDictVol = null;
      ipc({ cmd: "set_volume", val: restore });
    }
  }
  function startNativeDictation() {
    dictLocalActive = true;
    dictLocalPhase = "listening";
    dictLocalMode = "dictate";
    duckAudioForDictation();
    apiPost("/dictate-start").then((res) => {
      if (res && res.mode) dictLocalMode = res.mode;
      pollBackend();
    });
  }
  function stopNativeDictation() {
    dictLocalActive = false;
    dictLocalPhase = "polishing";
    restoreAudioAfterDictation();
    apiPost("/dictate-stop").then(() => pollBackend());
  }
  function cancelNativeDictation() {
    dictLocalActive = false;
    dictLocalPhase = "idle";
    restoreAudioAfterDictation();
    apiPost("/dictate-cancel").then(() => pollBackend());
  }
  function selectVoiceTab(idx) {
    activeVoiceTab = idx;
    document.querySelectorAll("#voice-tabs .seg-btn").forEach((b) =>
      b.classList.toggle("active", Number(b.dataset.vtab) === idx)
    );
    for (let i = 0; i < 3; i++) {
      const el = document.getElementById(`voice-tab-${i}`);
      if (el) el.classList.toggle("hidden", i !== idx);
    }
  }

  // ================= 60FPS RUST TELEMETRY RECEIVER =================
  window.__jarvisTick = (d) => {
    hw = d;
    const nowMs = Date.now();

    // Native VoiceOS Global Hold-to-Dictate (Right Alt), Hands-Free Toggle (Ctrl+Shift+D), & Re-paste (Alt+Shift+Z)
    const holdNow = Boolean(d.dictHold);
    if (holdNow && !prevDictHold) {
      startNativeDictation();
    } else if (!holdNow && prevDictHold && dictLocalActive) {
      stopNativeDictation();
    }
    prevDictHold = holdNow;

    if (d.hkDictToggle) {
      if (dictLocalActive || (be && be.dictate && be.dictate.phase === "listening")) {
        stopNativeDictation();
      } else {
        startNativeDictation();
      }
    }
    if (d.hkRepaste) {
      apiPost("/voiceos-paste-last").then(() => pollBackend());
    }
    if (d.hkEsc && (dictLocalActive || (be && be.dictate && be.dictate.phase === "listening"))) {
      cancelNativeDictation();
    }

    // Hotkeys
    if (d.hkDash) {
      if (EXPANDED.has(state)) setState("idle", 340);
      else setState("dashboard", 360);
    }
    if (d.hkVoice) {
      if (state === "voice") setState("idle", 340);
      else {
        selectVoiceTab(1);
        setState("voice", 360);
      }
    }
    if (d.hkSpotlight) {
      if (state === "spotlight") setState("idle", 300);
      else setState("spotlight", 320);
    }
    if (d.hkEsc && EXPANDED.has(state) && state !== "timer_done") {
      setState("idle", 300);
    }
    if (d.clickOut && EXPANDED.has(state) && !pinned && state !== "timer_done") {
      document.getElementById("audio-popover").classList.add("hidden");
      setState("idle", 340);
    }

    // Volume HUD change detection
    if (lastVol >= 0 && (Math.abs(d.vol - lastVol) > 0.012 || d.muted !== lastMuted)) {
      hudKind = "vol";
      hudPct = Math.round(d.vol * 100);
      hudMuted = d.muted;
      if (!EXPANDED.has(state)) hudUntil = nowMs + 1750;
    }
    lastVol = d.vol; lastMuted = d.muted;

    // Update Dashboard Volume Capsule (with 3-stage dynamic speaker icon morph) & System Monitor live
    const volPct = Math.round(d.vol * 100);
    const vf = document.getElementById("vol-fill");
    vf.style.height = `${volPct}%`;
    vf.classList.toggle("muted", d.muted);
    const vcap = vf.querySelector(".vol-cap");
    if (vcap) vcap.style.opacity = d.muted || volPct < 6 ? "0" : Math.min(0.65, volPct / 50).toFixed(2);
    document.getElementById("vol-pct-tip").textContent = d.muted ? "Mute" : `${volPct}%`;
    const spkTier = volumeIconTier(volPct, d.muted);
    if (spkTier !== lastSpkTier) {
      lastSpkTier = spkTier;
      document.getElementById("vol-spk-btn").innerHTML = ICONS[spkTier];
    }

    document.getElementById("cpu-fill").style.width = `${d.cpu}%`;
    document.getElementById("cpu-val").textContent = `${d.cpu}%`;
    document.getElementById("ram-fill").style.width = `${d.ram}%`;
    document.getElementById("ram-val").textContent = `${d.ram}%`;
    document.getElementById("disk-fill").style.width = `${d.disk}%`;
    document.getElementById("disk-val").textContent = `${d.disk}%`;

    // Sync Smart Stack Control Center Mic tile & Battery footer live
    const ccMic = document.getElementById("cc-mic");
    const ccMicIco = document.getElementById("cc-mic-ico");
    const ccMicLbl = document.getElementById("cc-mic-lbl");
    if (ccMic && ccMicIco && ccMicLbl) {
      ccMic.classList.toggle("active-red", Boolean(d.callMuted));
      ccMic.classList.toggle("active-green", !d.callMuted && Boolean(d.callActive));
      ccMicIco.innerHTML = d.callMuted ? ICONS.micOff : ICONS.mic;
      ccMicLbl.textContent = d.callMuted ? "Muted" : "Mic On";
    }
    const battFoot = document.getElementById("ss-batt-foot");
    if (battFoot) {
      battFoot.textContent = d.battChg ? `Charging · ${d.battPct}%` : `Battery · ${d.battPct}%`;
    }

    // Lock / Battery / Network / Bluetooth events
    if (d.lockEv) {
      lockTxt = `${d.lockEv[0]} ${d.lockEv[1] ? "ON" : "OFF"}`;
      document.getElementById("lock-txt").textContent = lockTxt;
      document.getElementById("lock-dot").className = `status-dot ${d.lockEv[1] ? "cyan" : "amber"}`;
      lockUntil = nowMs + 1300;
    }
    if (d.battEv) {
      battPct = d.battEv[0]; battChg = d.battEv[1];
      document.getElementById("batt-txt").textContent = battChg ? "Charging" : "Low Battery";
      document.getElementById("batt-pct").textContent = `${battPct}%`;
      document.getElementById("batt-icon").className = `pill-svg ${battChg ? "green" : "amber"}`;
      battUntil = nowMs + 2800;
    }
    if (d.netEv !== null && d.netEv !== undefined) {
      netOnline = d.netEv;
      document.getElementById("net-dot").className = `status-dot ${netOnline ? "green" : "amber"}`;
      document.getElementById("net-txt").textContent = netOnline ? "Wi-Fi Reconnected" : "No Internet";
      netUntil = nowMs + 2500;
    }
    if (d.btEv) {
      btName = d.btEv[0]; btConn = d.btEv[1];
      document.getElementById("bt-name").textContent = btName;
      document.getElementById("bt-status").textContent = btConn ? "Connected" : "Disconnected";
      document.getElementById("bt-status").className = `pill-sub ${btConn ? "cyan" : ""}`;
      btUntil = nowMs + 3200;
    }

    // Active Call tracking
    if (d.callActive && callStartTs === 0) callStartTs = nowMs;
    if (!d.callActive) callStartTs = 0;
    const callColor = d.callMuted ? "red" : "green";
    document.getElementById("call-phone-svg").className = `pill-svg ${callColor}`;
    document.getElementById("call-dur").className = `pill-val ${callColor}`;
    document.getElementById("call-mute-btn").innerHTML = d.callMuted ? ICONS.micOff : ICONS.mic;
    document.getElementById("mc-call-phone").className = `pill-svg ${callColor}`;
    document.getElementById("mc-call-dur").className = `pill-val ${callColor}`;
    document.getElementById("mc-call-mute-btn").innerHTML = d.callMuted ? ICONS.micOff : ICONS.mic;

    // Resolve Idle / Hover Micro-Pill State Machine with silky hysteresis (zero jitter/slamming)
    if (!EXPANDED.has(state)) {
      const cx = CANVAS_W * 0.5;
      const dx = Math.abs(d.mx - cx);
      const inCenter = dx <= Math.max(165, curW * 0.5 + 24);
      const topWake = inCenter && d.my <= 2 && d.my >= -2;
      const activePillHover = curH > 4 && d.inside;

      if (topWake || activePillHover) {
        hoverGraceUntil = nowMs + 170;
      }
      const hovered = topWake || activePillHover || (nowMs < hoverGraceUntil);
      const mActive = Boolean(be && be.media && be.media.playing);
      const clkActive = Boolean(be && be.clock && be.clock.active);
      const dlActive = Boolean(be && be.download && (be.download.active || be.download.completed));
      const priv = be && be.privacy;
      const privActive = Boolean(priv && (priv.mic || priv.cam));

      const dictBe = be && be.dictate;
      const dictShow = Boolean(dictLocalActive || (dictBe && dictBe.active));
      let desired = "idle";
      const otpBe = be && be.otp;
      const liveActs = (be && Array.isArray(be.live_activities)) ? be.live_activities : [];

      if (dictShow) {
        const ph = (dictBe && dictBe.active && dictBe.phase) ? dictBe.phase : dictLocalPhase;
        const md = (dictBe && dictBe.active && dictBe.mode) ? dictBe.mode : dictLocalMode;
        if (ph === "done") {
          desired = "idle_done";
        } else {
          desired = "idle_dictate";
          const pv = (dictBe && dictBe.active && dictBe.preview) ? dictBe.preview : (md === "rewrite" ? "Rewrite selection..." : "Listening...");
          const dDot = document.getElementById("dict-dot");
          const dTxt = document.getElementById("dict-txt");
          const dTag = document.getElementById("dict-tag");
          if (dDot) dDot.className = `dict-dot ${ph === "listening" && md === "rewrite" ? "rewrite" : ph}`;
          if (dTxt) dTxt.textContent = pv;
          if (dTag) {
            if (md === "command") {
              dTag.textContent = ph === "polishing" ? "Running" : "JARVIS";
              dTag.className = `dict-tag ${ph === "polishing" ? "polishing" : ""}`;
            } else {
              dTag.textContent = ph === "polishing" ? "AI Polish" : (md === "rewrite" ? "Rewrite" : "VoiceOS");
              dTag.className = `dict-tag ${ph === "polishing" ? "polishing" : (md === "rewrite" ? "rewrite" : "")}`;
            }
          }
        }
      } else if (otpBe && otpBe.active && otpBe.code) {
        desired = "idle_otp";
        const codeStr = String(otpBe.code);
        const fmtCode = codeStr.length === 6 ? `${codeStr.slice(0, 3)} ${codeStr.slice(3)}` : codeStr;
        const srcEl = document.getElementById("otp-src");
        const codeEl = document.getElementById("otp-code");
        if (srcEl) srcEl.textContent = otpBe.source || "Code";
        if (codeEl) codeEl.textContent = fmtCode;
      } else if (nowMs < hudUntil) {
        desired = "idle_hud";
        document.getElementById("hud-icon").innerHTML = hudKind === "bright" ? ICONS.sun : ICONS[volumeIconTier(hudPct, hudMuted)];
        const hf = document.getElementById("hud-fill");
        hf.style.width = `${hudMuted && hudKind === "vol" ? 0 : hudPct}%`;
        if (hudKind === "bright") {
          hf.style.background = "#fbbf24";
          hf.style.backgroundSize = "";
        } else if (hudMuted) {
          hf.style.background = "#f87171";
          hf.style.backgroundSize = "";
        } else {
          const r0 = Math.round(curPal[0][0]), g0 = Math.round(curPal[0][1]), b0 = Math.round(curPal[0][2]);
          hf.style.background = `linear-gradient(90deg, #000000 0%, rgba(${r0},${g0},${b0},0.42) 40%, rgb(${r0},${g0},${b0}) 100%)`;
          hf.style.backgroundSize = "110px 100%";
          hf.style.backgroundPosition = "left";
        }
        document.getElementById("hud-val").textContent = (hudMuted && hudKind === "vol") ? "Mute" : `${hudPct}%`;
      } else if (nowMs < lockUntil) desired = "idle_lock";
      else if (nowMs < colorUntil) desired = "idle_color";
      else if (nowMs < btUntil) desired = "idle_bt";
      else if (nowMs < netUntil) desired = "idle_net";
      else if (nowMs < battUntil) desired = "idle_battery";
      else if (dlActive) desired = "idle_download";
      else if (liveActs.length > 0 && !d.callActive && !mActive && !clkActive) {
        desired = "idle_activity";
        const act = liveActs[((liveActIdx % liveActs.length) + liveActs.length) % liveActs.length];
        const laDot = document.getElementById("la-dot");
        const laL = document.getElementById("la-left");
        const laR = document.getElementById("la-right");
        const laTr = document.getElementById("la-prog-track");
        const laFl = document.getElementById("la-prog-fill");
        const col = act.color || "#38bdf8";
        if (laDot) laDot.style.background = col;
        if (laL) laL.textContent = act.left_text || act.app || "Live";
        if (laR) { laR.textContent = act.right_text || ""; laR.style.color = col; }
        if (laTr && laFl) {
          const hasP = typeof act.progress === "number";
          laTr.classList.toggle("hidden", !hasP);
          if (hasP) {
            laFl.style.width = `${Math.max(0, Math.min(100, act.progress * 100)).toFixed(1)}%`;
            laFl.style.background = col;
          }
        }
      }
      else if (mActive && d.callActive && clkActive) desired = hovered ? "hover_music_call_clock" : "idle_music_call_clock";
      else if (mActive && d.callActive) desired = hovered ? "hover_music_call" : "idle_music_call";
      else if (d.callActive && clkActive) desired = hovered ? "hover_call_clock" : "idle_call_clock";
      else if (d.callActive) desired = hovered ? "hover_call" : "idle_call";
      else if (mActive && clkActive) desired = hovered ? "hover_music_clock" : "idle_music_clock";
      else if (clkActive) desired = hovered ? "hover_clock" : "idle_clock";
      else if (mActive) desired = hovered ? "hover_music" : "idle_music";
      else if (hovered) desired = "hover";
      else if (privActive) desired = "idle_privacy";

      if (desired !== state) setState(desired);
    }
  };

  // ================= PYTHON BACKEND POLLING (550ms) =================
  async function pollBackend() {
    try {
      const r = await fetch(`${API}/state`);
      if (!r.ok) return;
      be = await r.json();
      applyBackendState();
    } catch (_) {}
  }

  function applyBackendState() {
    if (!be) return;
    if (be.dictate && !be.dictate.active && !dictLocalActive) dictLocalPhase = "idle";

    // Auto-duck audio during hands-free "Hey JARVIS" command capture
    const wakeListening = Boolean(
      be.dictate && be.dictate.active && be.dictate.mode === "command" && be.dictate.phase === "listening"
    );
    if (wakeListening && !wakeDucked) {
      wakeDucked = true;
      duckAudioForDictation();
    } else if (!wakeListening && wakeDucked) {
      wakeDucked = false;
      restoreAudioAfterDictation();
    }

    // Dispatch instant UI/hardware commands from hands-free voice fast-path
    if (be.ui_cmd_seq && be.ui_cmd_seq !== lastUiCmdSeq) {
      lastUiCmdSeq = be.ui_cmd_seq;
      const c = be.ui_cmd || {};
      if (c.cmd === "media" && c.action) {
        ipc({ cmd: "media", action: c.action });
      } else if (c.cmd === "toggle_mute") {
        ipc({ cmd: "toggle_mute" });
      } else if (c.cmd === "set_volume" && typeof c.val === "number") {
        ipc({ cmd: "set_volume", val: Math.max(0, Math.min(1, c.val)) });
      } else if (c.cmd === "volume_delta" && typeof c.delta === "number") {
        ipc({ cmd: "set_volume", val: Math.max(0, Math.min(1, hw.vol + c.delta)) });
      } else if (c.cmd === "play_wav" && c.name) {
        ipc({ cmd: "play_wav", name: c.name });
      } else if (c.cmd === "nav" && c.page) {
        setState(c.page, 360);
      }
    }

    const m = be.media || {};
    const clk = be.clock || {};
    const priv = be.privacy || {};
    const dl = be.download || {};
    const w = be.weather || {};
    const lyr = be.lyrics || {};

    // Brightness HUD trigger
    if (be.brightness !== null && be.brightness !== undefined) {
      hudKind = "bright"; hudPct = be.brightness; hudMuted = false;
      if (!EXPANDED.has(state)) hudUntil = Date.now() + 1800;
    }

    // Cover Art Refresh
    if (m.cover_seq && m.cover_seq !== lastCoverSeq) {
      lastCoverSeq = m.cover_seq;
      const url = `${API}/cover.png?v=${m.cover_seq}`;
      for (const [imgId, fbId] of [["mini-cover", "mini-cover-fb"], ["dash-cover", "dash-cover-fb"], ["lyr-cover", null]]) {
        const img = document.getElementById(imgId);
        img.onload = () => {
          img.classList.remove("hidden");
          if (fbId) document.getElementById(fbId).classList.add("hidden");
        };
        img.src = url;
      }
    }

    // Media info + song-only idle marquee (no artist name in idle pill) + progress + player badge
    const pal0 = (m.palette && m.palette[0]) || [56, 189, 248];
    const accent = `rgb(${pal0[0]},${pal0[1]},${pal0[2]})`;
    const miniTrack = document.getElementById("mini-track");
    const trackText = (m.song || m.track || "Now Playing").trim();
    if (miniTrack.textContent !== trackText) {
      miniTrack.textContent = trackText;
      const wrapW = document.getElementById("mini-marquee-wrap").clientWidth || 150;
      const over = miniTrack.scrollWidth - wrapW;
      if (over > 6) {
        miniTrack.style.setProperty("--marq-dist", `-${over + 12}px`);
        miniTrack.classList.add("scrolling");
      } else {
        miniTrack.classList.remove("scrolling");
      }
    }
    const prog = m.dur_sec > 0 ? Math.max(0, Math.min(100, (m.pos_sec / m.dur_sec) * 100)) : 0;
    document.getElementById("mini-prog-fill").style.width = `${prog}%`;
    document.getElementById("mini-prog-fill").style.background = accent;
    document.getElementById("dash-seek-fill").style.width = `${prog}%`;
    document.getElementById("dash-seek-fill").style.background = accent;
    document.getElementById("lyr-seek-fill").style.width = `${prog}%`;
    document.getElementById("lyr-seek-fill").style.background = accent;
    document.getElementById("dash-song").textContent = m.song || m.track || "Not Playing";
    document.getElementById("dash-artist").textContent = m.artist || m.source || "";
    document.getElementById("dash-pos").textContent = fmtMMSS(m.pos_sec);
    document.getElementById("dash-dur").textContent = fmtMMSS(m.dur_sec);
    document.getElementById("dash-play-btn").innerHTML = m.playing ? ICONS.pause : ICONS.play;
    document.getElementById("lyr-play-btn").innerHTML = m.playing ? ICONS.pause : ICONS.play;
    const badgeIcon = ICONS[m.source_app] || ICONS.spotify;
    document.getElementById("dash-player-badge").innerHTML = badgeIcon;

    syncDashboardLayout();
    if (state === "dashboard" && resolveSizeKey("dashboard") !== lastDashboardKey) {
      setState("dashboard", 360);
    }

    // Timer / Clock dial sync
    if (clk.active) {
      const f = Math.max(0, Math.min(1, clk.frac || 0));
      document.getElementById("clk-time").textContent = clk.formatted || "00:00";
      document.getElementById("mc-time").textContent = clk.formatted || "00:00";
      document.getElementById("cc-time").textContent = clk.formatted || "00:00";
      const circ = 42.7;
      document.getElementById("clk-arc").setAttribute("stroke-dashoffset", String((1 - f) * circ));
      const ang = -Math.PI * 0.5 + 2 * Math.PI * f;
      document.getElementById("clk-hand").setAttribute("x2", String(10 + Math.cos(ang) * 4.8));
      document.getElementById("clk-hand").setAttribute("y2", String(11 + Math.sin(ang) * 4.8));
      document.getElementById("qp-focus").classList.add("active");
    } else {
      document.getElementById("qp-focus").classList.remove("active");
    }

    // Timer Finished Takeover!
    if (clk.finished_label) {
      document.getElementById("td-label").textContent = clk.finished_label;
      setState("timer_done", 380);
      startChimeLoop();
    }

    // Privacy indicators
    const showCornerPriv = !EXPANDED.has(state) && state !== "idle" && state !== "tucked" && state !== "idle_privacy";
    document.getElementById("dot-mic").classList.toggle("hidden", !(showCornerPriv && priv.mic && !hw.callActive));
    document.getElementById("dot-cam").classList.toggle("hidden", !(showCornerPriv && priv.cam));
    if (priv.mic || priv.cam) {
      document.getElementById("priv-pill-dot").className = `priv-dot ${priv.cam ? "cam" : "mic"}`;
      document.getElementById("priv-pill-txt").textContent = priv.cam ? "Camera Active" : "Mic Active";
    }

    // Downloads pill
    if (dl.active || dl.completed) {
      document.getElementById("dl-name").textContent = dl.filename || "Download";
      document.getElementById("dl-detail").textContent = dl.completed ? "Done" : (dl.detail || "");
      document.getElementById("dl-arc").setAttribute("stroke", dl.completed ? "#30d158" : "#38bdf8");
      document.getElementById("dl-arc").setAttribute("stroke-dashoffset", dl.completed ? "0" : "14");
    }

    // Weather & Event
    const wBox = document.getElementById("cal-weather");
    if (w.ok && w.label) {
      wBox.classList.remove("hidden");
      document.getElementById("cal-w-temp").textContent = w.label;
      const wMap = { clear_day: ICONS.sun, clear_night: ICONS.moon, rain: ICONS.rain };
      document.getElementById("cal-w-icon").innerHTML = wMap[w.condition] || ICONS.cloud;
    } else {
      wBox.classList.add("hidden");
    }
    document.getElementById("cal-ev-text").textContent = be.event_label || "No urgent events today";

    // Smooth Apple Music Vertical Scrolling Lyrics Reel
    document.getElementById("lyr-title").textContent = lyr.header || "Live Synced Lyrics";
    document.getElementById("lyr-off-val").textContent = `${lyr.offset_sec >= 0 ? "+" : ""}${Number(lyr.offset_sec || 0).toFixed(1)}s`;
    const reel = Array.isArray(lyr.reel) ? lyr.reel : [];
    const reelEl = document.getElementById("lyr-reel");
    const emptyEl = document.getElementById("lyr-empty");
    const stageEl = document.getElementById("lyr-stage");

    if (!reel.length) {
      reelEl.innerHTML = "";
      reelLineEls = [];
      lastReelKey = "";
      lastReelIdx = -99;
      emptyEl.classList.remove("hidden");
      emptyEl.textContent = lyr.status === "loading"
        ? "Searching synced lyrics..."
        : (m.playing ? "No synced lyrics found for this track" : "Play a track to see live lyrics");
    } else {
      emptyEl.classList.add("hidden");
      const rKey = `${lyr.header}|${reel.length}|${reel[0].text}`;
      if (rKey !== lastReelKey) {
        lastReelKey = rKey;
        lastReelIdx = -99;
        reelEl.innerHTML = "";
        reelLineEls = [];
        for (let i = 0; i < reel.length; i++) {
          const item = reel[i];
          const div = document.createElement("div");
          div.className = "lyr-line";
          div.textContent = item.text;
          if (item.t >= 0) {
            div.onclick = () => apiPost("/seek", { seconds: item.t });
          }
          reelEl.appendChild(div);
          reelLineEls.push(div);
        }
      }

      const targetIdx = Math.max(0, Math.min(reelLineEls.length - 1, Number(lyr.active_idx ?? 0)));
      if (targetIdx !== lastReelIdx) {
        lastReelIdx = targetIdx;
        for (let i = 0; i < reelLineEls.length; i++) {
          const el = reelLineEls[i];
          if (i === targetIdx) el.className = "lyr-line active";
          else if (i < targetIdx) el.className = "lyr-line past";
          else if (i === targetIdx + 1) el.className = "lyr-line near";
          else el.className = "lyr-line";
        }
      }

      // Smoothly center the active line vertically inside the lyrics stage
      recenterLyricsReel();
    }

    // Model Switcher Label & Interactive Dropdown
    if (be.model_label) document.getElementById("chat-model-lbl").textContent = be.model_label;
    renderModelDropdown(be.model_presets || [], be.model_id || "");

    // Audio Output Devices + Smart Stack Audio label
    renderAudioDevices(be.audio_devices || []);
    const defDev = (be.audio_devices || []).find((x) => x.is_default);
    const ccAudLbl = document.getElementById("cc-audio-lbl");
    if (ccAudLbl && defDev && defDev.name) {
      ccAudLbl.textContent = defDev.name.split("(")[0].trim().slice(0, 12) || "Audio";
    }

    // Smart Stack Tasks & Live Network Speed
    renderSmartTasks(be.tasks || []);
    if (be.network) {
      document.getElementById("ss-net-down").textContent = be.network.down || "0 B/s";
      document.getElementById("ss-net-up").textContent = be.network.up || "0 B/s";
      document.getElementById("ss-net-pill").classList.toggle("online", Boolean(be.network.online));
    }

    // Clipboard History
    renderClipboard(be.clipboard || []);

    // Suggestions & Composio Hub
    renderHub(be.suggestions || [], be.composio || []);

    // Voice Orb & Native VoiceOS Studio sync
    if (be.voice) {
      document.getElementById("voice-status").textContent = be.voice.status || "Ready";
      if (be.voice.last_text) document.getElementById("voice-reply").textContent = be.voice.last_text;
      document.getElementById("btn-voice-toggle").textContent = be.voice.recording ? "Stop & Send" : "Start Listening";
    }
    if (be.voiceos) {
      const vs = be.voiceos.settings || {};
      voiceosSettings = { ...voiceosSettings, ...vs };
      const curStyle = voiceosSettings.polish_style || "light";
      document.querySelectorAll("#vos-styles .vos-style-btn").forEach((b) =>
        b.classList.toggle("active", b.dataset.style === curStyle)
      );
      const duckBtn = document.getElementById("vos-duck-btn");
      if (duckBtn) duckBtn.classList.toggle("active", voiceosSettings.duck_audio !== false);
      const scBtn = document.getElementById("vos-sc-btn");
      if (scBtn) {
        const sc = voiceosSettings.screen_ctx || "auto";
        scBtn.textContent = sc === "on" ? "Screen: Always" : (sc === "off" ? "Screen: Off" : "Screen: Auto");
        scBtn.classList.toggle("active", sc !== "off");
      }
      const wakeBtn = document.getElementById("vos-wake-btn");
      if (wakeBtn) {
        const on = voiceosSettings.wake_word !== false;
        wakeBtn.textContent = on ? "Hey JARVIS: On" : "Hey JARVIS: Off";
        wakeBtn.classList.toggle("active", on);
      }
      const ttsBtn = document.getElementById("vos-tts-btn");
      if (ttsBtn) {
        const on = voiceosSettings.speak_reply !== false;
        ttsBtn.textContent = on ? "Voice Reply: On" : "Voice Reply: Off";
        ttsBtn.classList.toggle("active", on);
      }
      const dictFab = document.getElementById("vos-dict-btn");
      const dictTitle = document.getElementById("vos-dict-title");
      const isRec = Boolean(dictLocalActive || (be.dictate && be.dictate.phase === "listening"));
      if (dictFab) dictFab.classList.toggle("recording", isRec);
      if (dictTitle) {
        const dm = be.dictate && be.dictate.mode;
        dictTitle.textContent = isRec
          ? (dm === "command" ? "Listening — speak your command..." : (dm === "rewrite" ? "Listening — speak rewrite instruction..." : "Listening — speak to dictate..."))
          : 'Say "Hey JARVIS" or hold Right Alt';
      }
      renderVoiceOSHistory(be.voiceos.history || []);
    }

    // Incoming Call Takeover (iPhone Dynamic Island style: caller name + grey 'incoming call' + Decline/Answer)
    const ic = be.incoming_call;
    if (ic && ic.active && ic.seq && ic.seq !== lastIncomingSeq) {
      lastIncomingSeq = ic.seq;
      const caller = String(ic.caller || "Unknown");
      const av = document.getElementById("ic-avatar");
      const nm = document.getElementById("ic-caller");
      const sb = document.getElementById("ic-sub");
      if (av) av.textContent = caller.slice(0, 1).toUpperCase();
      if (nm) nm.textContent = caller;
      if (sb) sb.textContent = ic.subtitle || "incoming call";
      setState("incoming_call", 380);
    } else if (state === "incoming_call" && ic && !ic.active) {
      setState("idle", 340);
    }

    // Two-Way AirDrop: auto-park files uploaded from Phone / iPad straight into File Shelf
    if (be.airdrop_seq && be.airdrop_seq !== lastAirdropSeq) {
      lastAirdropSeq = be.airdrop_seq;
      for (const fp of (be.airdrop_files || [])) {
        if (fp && !parkedFiles.includes(fp)) parkedFiles.unshift(fp);
      }
      parkedFiles = parkedFiles.slice(0, 12);
      renderShelf();
      showShelfToast("Received from Phone/iPad!");
    }

    // Live Notification Toast (with app color badge + contextual JARVIS reply!)
    if (be.toast_seq && be.toast_seq !== lastToastSeq) {
      lastToastSeq = be.toast_seq;
      const srcName = String(be.toast_source || "JARVIS");
      const srcLow = srcName.toLowerCase();
      const badge = document.getElementById("toast-source");
      badge.textContent = srcName.slice(0, 1).toUpperCase();
      const cls = srcLow.includes("discord") ? "discord"
        : (srcLow.includes("whatsapp") ? "whatsapp"
        : (srcLow.includes("slack") ? "slack"
        : (srcLow.includes("telegram") ? "telegram"
        : ((srcLow.includes("mail") || srcLow.includes("outlook")) ? "mail" : ""))));
      badge.className = `toast-badge${cls ? " " + cls : ""}`;
      document.getElementById("toast-title").textContent = be.toast_title || srcName;
      document.getElementById("toast-text").textContent = be.toast_body || "";
      setState("toast", 340);
      toastTimer = setTimeout(() => { if (state === "toast") setState("idle", 360); }, 5500);
    }
  }

  function recenterLyricsReel() {
    const stageEl = document.getElementById("lyr-stage");
    const reelEl = document.getElementById("lyr-reel");
    const actEl = reelLineEls[lastReelIdx];
    if (actEl && stageEl && stageEl.clientHeight > 20) {
      const stageMid = stageEl.clientHeight * 0.5;
      const lineMid = actEl.offsetTop + actEl.offsetHeight * 0.5;
      reelEl.style.transform = `translateY(${(stageMid - lineMid).toFixed(1)}px)`;
    }
  }

  // ================= CALENDAR & CLOCK RENDERING =================
  function updateCalendarClock() {
    const now = new Date();
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    document.getElementById("cal-month").textContent = months[now.getMonth()];
    let hr = now.getHours() % 12; if (hr === 0) hr = 12;
    const ampm = now.getHours() >= 12 ? "PM" : "AM";
    document.getElementById("cal-clock").textContent = `${hr}:${String(now.getMinutes()).padStart(2, "0")} ${ampm}`;

    const strip = document.getElementById("cal-strip");
    const shortD = ["M", "T", "W", "T", "F", "S", "S"];
    const longD = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
    const wd = (now.getDay() + 6) % 7; // 0=Mon..6=Sun
    let html = "";
    for (let i = 0; i < 7; i++) {
      const dt = new Date(now);
      dt.setDate(now.getDate() + (i - wd));
      const isToday = i === wd;
      const cls = `cal-day-col${isToday ? " today" : ""}${i === 5 ? " sat" : ""}`;
      html += `<div class="${cls}"><span class="cal-dow">${isToday ? longD[i] : shortD[i]}</span><span class="cal-num">${dt.getDate()}</span></div>`;
    }
    strip.innerHTML = html;
  }

  // ================= macOS SMART STACK ENGINE =================
  function setSmartStack(idx) {
    smartStackIdx = ((idx % 4) + 4) % 4;
    try { localStorage.setItem("jarvis_ss_idx", String(smartStackIdx)); } catch (_) {}
    const track = document.getElementById("ss-track");
    if (track) track.style.transform = `translateY(${-smartStackIdx * 112}px)`;
    document.querySelectorAll("#ss-dots .ss-dot").forEach((d) => {
      d.classList.toggle("active", Number(d.dataset.ss) === smartStackIdx);
    });
  }

  let lastTasksSig = "";
  function renderSmartTasks(tasks) {
    const sig = JSON.stringify(tasks);
    if (sig === lastTasksSig) return;
    lastTasksSig = sig;
    document.getElementById("ss-task-cnt").textContent = String(tasks.length);
    const taskDot = document.getElementById("tasks-rail-dot");
    if (taskDot) taskDot.classList.toggle("hidden", tasks.length === 0);
    const box = document.getElementById("ss-task-list");
    box.innerHTML = "";
    if (!tasks.length) {
      box.innerHTML = `<div class="ss-empty"><span>All clear, Sir</span><span class="ss-empty-sub">Click + to add a task</span></div>`;
      return;
    }
    for (const t of tasks.slice(0, 3)) {
      const row = document.createElement("div");
      row.className = "ss-task-row";
      row.innerHTML = `<span class="ss-chk"></span><span class="ss-task-txt ellipsis">${escapeHtml(t.title)}</span>`;
      row.onclick = async () => {
        row.classList.add("done");
        row.querySelector(".ss-chk").innerHTML = ICONS.check;
        await apiPost("/task-done", { id: t.id });
        setTimeout(() => { lastTasksSig = ""; pollBackend(); }, 280);
      };
      box.appendChild(row);
    }
  }

  // ================= SUB-WIDGET RENDERERS =================
  let lastAudioSig = "";
  function renderAudioDevices(devs) {
    const sig = JSON.stringify(devs);
    if (sig === lastAudioSig) return;
    lastAudioSig = sig;
    const list = document.getElementById("audio-dev-list");
    if (!devs.length) { list.innerHTML = `<div class="ap-item">Default Audio</div>`; return; }
    list.innerHTML = "";
    for (const d of devs) {
      const b = document.createElement("button");
      b.className = `ap-item${d.is_default ? " active" : ""}`;
      b.textContent = d.name || d.id;
      b.onclick = async () => {
        await apiPost("/audio-device", { device_id: d.id });
        document.getElementById("audio-popover").classList.add("hidden");
        pollBackend();
      };
      list.appendChild(b);
    }
  }

  function renderVoiceOSHistory(items) {
    const lastTxt = document.getElementById("vos-last-txt");
    if (lastTxt) {
      lastTxt.textContent = items.length
        ? items[0].text
        : "Hold Right Alt in any app to dictate or rewrite highlighted text.";
    }
    const cnt = document.getElementById("vos-hist-count");
    if (cnt) cnt.textContent = `${items.length} transcript${items.length === 1 ? "" : "s"}`;
    const sig = JSON.stringify(items);
    if (sig === lastVosHistSig) return;
    lastVosHistSig = sig;
    const list = document.getElementById("vos-hist-list");
    if (!list) return;
    if (!items.length) {
      list.innerHTML = `<div class="shelf-empty" style="margin:auto"><div class="shelf-title">No transcripts yet</div><div class="shelf-sub">Hold Right Alt anywhere to dictate or rewrite highlighted text</div></div>`;
      return;
    }
    list.innerHTML = "";
    for (const item of items) {
      const row = document.createElement("div");
      row.className = "vos-hist-row";
      const meta = document.createElement("div");
      meta.className = "vos-hist-meta";
      const txt = document.createElement("div");
      txt.className = "vos-hist-txt ellipsis";
      txt.textContent = (item.text || "").replace(/\s+/g, " ");
      const sub = document.createElement("div");
      sub.className = "vos-hist-sub";
      sub.innerHTML = `<span>${escapeHtml(item.ts || "")}</span><span>·</span><span>${escapeHtml(item.mode || "dictate")}</span><span>·</span><span>${escapeHtml(item.style || "light")}</span>`;
      meta.append(txt, sub);

      const acts = document.createElement("div");
      acts.className = "vos-hist-acts";
      const bPaste = document.createElement("button");
      bPaste.className = "pill-action cyan sm";
      bPaste.textContent = "Paste";
      bPaste.onclick = async () => {
        setState("idle", 220);
        setTimeout(() => apiPost("/voiceos-paste-last", { text: item.text }), 120);
      };
      const bCopy = document.createElement("button");
      bCopy.className = "pill-action sm";
      bCopy.textContent = "Copy";
      bCopy.onclick = async () => {
        await apiPost("/clipboard-copy", { text: item.text });
        bCopy.textContent = "Copied";
        setTimeout(() => (bCopy.textContent = "Copy"), 1000);
      };
      acts.append(bPaste, bCopy);
      row.append(meta, acts);
      list.appendChild(row);
    }
  }

  let lastClipSig = "";
  function renderClipboard(items) {
    const sig = JSON.stringify(items);
    if (sig === lastClipSig) return;
    lastClipSig = sig;
    const list = document.getElementById("clip-list");
    if (!items.length) {
      list.innerHTML = `<div class="shelf-empty" style="margin:auto"><div class="shelf-title">Clipboard history is empty</div><div class="shelf-sub">Copy text anywhere on Windows and it appears here automatically</div></div>`;
      return;
    }
    list.innerHTML = "";
    for (const txt of items) {
      const row = document.createElement("div");
      row.className = "clip-row";
      const sp = document.createElement("span");
      sp.className = "clip-text ellipsis";
      sp.textContent = txt.replace(/\s+/g, " ");
      const bCopy = document.createElement("button");
      bCopy.className = "pill-action sm";
      bCopy.textContent = "Copy";
      bCopy.onclick = async () => {
        await apiPost("/clipboard-copy", { text: txt });
        bCopy.textContent = "Copied!";
        setTimeout(() => (bCopy.textContent = "Copy"), 1100);
      };
      const bAsk = document.createElement("button");
      bAsk.className = "pill-action cyan sm";
      bAsk.textContent = "Ask AI";
      bAsk.onclick = () => sendChatMessage(`Explain or help with this snippet:\n${txt.slice(0, 800)}`);
      row.append(sp, bCopy, bAsk);
      list.appendChild(row);
    }
  }

  let lastHubSig = "";
  function renderHub(suggs, comps) {
    const sig = JSON.stringify({ suggs, comps });
    if (sig === lastHubSig) return;
    lastHubSig = sig;

    const sEl = document.getElementById("hub-sugg-list");
    sEl.innerHTML = "";
    if (!suggs.length) {
      sEl.innerHTML = `<div class="shelf-empty" style="margin:auto"><div class="shelf-title">All caught up, Sir!</div><div class="shelf-sub">Switch to Connections Hub to link Gmail, Calendar, Drive, or GitHub.</div></div>`;
    } else {
      for (const s of suggs) {
        const card = document.createElement("div");
        card.className = "hub-card";
        card.innerHTML = `<div class="hub-card-info"><div class="hub-card-title">${s.title}</div><div class="hub-card-meta">${s.meta}</div><div class="hub-card-body">${s.body}</div></div>`;
        const acts = document.createElement("div");
        acts.className = "hub-card-acts";
        const bRun = document.createElement("button");
        bRun.className = "pill-action cyan sm";
        bRun.textContent = s.btn || "Run";
        bRun.onclick = () => sendChatMessage(s.prompt, s.auto_see === "true");
        const bDone = document.createElement("button");
        bDone.className = "pill-action sm";
        bDone.textContent = "Done";
        bDone.onclick = async () => { await apiPost("/suggestion-done", { id: s.id }); pollBackend(); };
        acts.append(bRun, bDone);
        card.appendChild(acts);
        sEl.appendChild(card);
      }
    }

    const cEl = document.getElementById("hub-comp-list");
    cEl.innerHTML = "";
    for (const c of comps) {
      const card = document.createElement("div");
      card.className = "hub-card";
      card.innerHTML = `<div class="hub-card-info"><div class="hub-card-title">${c.name}</div><div class="hub-card-body">${c.desc || c.toolkit}</div></div>`;
      const btn = document.createElement("button");
      btn.className = `pill-action sm ${c.connected ? "green" : "cyan"}`;
      btn.textContent = c.connected ? "Connected" : "Connect";
      if (!c.connected) {
        btn.onclick = async () => {
          btn.textContent = "Opening...";
          await apiPost("/composio-connect", { toolkit: c.toolkit });
          setTimeout(() => (btn.textContent = "Connect"), 2500);
        };
      }
      card.appendChild(btn);
      cEl.appendChild(card);
    }
  }

  let lastQrUrl = "";
  let shelfToastTimer = null;
  function showShelfToast(msg) {
    const el = document.getElementById("shelf-toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(shelfToastTimer);
    shelfToastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  function renderShelf() {
    const empty = document.getElementById("shelf-empty");
    const chips = document.getElementById("shelf-chips");
    empty.classList.toggle("hidden", parkedFiles.length > 0);
    chips.innerHTML = "";
    parkedFiles.forEach((fp, idx) => {
      const name = fp.split(/[\\/]/).pop() || fp;
      const isImg = /\.(png|jpe?g|webp|bmp|gif)$/i.test(name);
      const chip = document.createElement("div");
      chip.className = "file-chip";
      const sp = document.createElement("span");
      sp.className = "file-chip-name ellipsis";
      sp.textContent = name;
      sp.title = "Click to open file";
      sp.onclick = () => apiPost("/open-file", { path: fp });
      const btns = document.createElement("div");
      btns.className = "file-chip-btns";

      // 1-Click Local Wi-Fi QR Phone Drop
      const bQr = document.createElement("button");
      bQr.className = "pill-action sm";
      bQr.textContent = "QR";
      bQr.title = "Send to phone via local Wi-Fi QR code";
      bQr.onclick = async () => {
        const res = await apiPost("/file-qr", { path: fp });
        if (res && res.ok) {
          lastQrUrl = res.url || "";
          document.getElementById("qr-svg-wrap").innerHTML = res.svg || "";
          document.getElementById("qr-fname").textContent = `${res.filename} (${res.size_kb} KB)`;
          document.getElementById("qr-sub").textContent = `Scan on phone · ${res.expires_min}m link`;
          document.getElementById("ask-jarvis-card").classList.add("hidden");
          document.getElementById("qr-drop-card").classList.remove("hidden");
        } else {
          showShelfToast(res.error || "QR failed");
        }
      };

      // Smart Local File Action: Compress (images) or Zip (any file)
      const bAct = document.createElement("button");
      bAct.className = "pill-action sm";
      bAct.textContent = isImg ? "Min" : "Zip";
      bAct.title = isImg ? "Compress image locally" : "Compress into .zip archive";
      bAct.onclick = async () => {
        bAct.textContent = "...";
        const res = await apiPost("/file-action", { path: fp, action: isImg ? "compress" : "zip" });
        bAct.textContent = isImg ? "Min" : "Zip";
        if (res && res.ok) {
          showShelfToast(res.label || "Done!");
          if (res.out_path && !parkedFiles.includes(res.out_path)) {
            parkedFiles.unshift(res.out_path);
            renderShelf();
          }
        } else {
          showShelfToast(res.error || "Action failed");
        }
      };

      const bAi = document.createElement("button");
      bAi.className = "pill-action cyan sm";
      bAi.textContent = "AI";
      bAi.title = "Analyze or summarize with J.A.R.V.I.S";
      bAi.onclick = () => sendChatMessage(`Analyze this file (${name}) concisely, Sir.`, false, fp);
      const bDel = document.createElement("button");
      bDel.className = "mini-round-btn danger";
      bDel.innerHTML = ICONS.close;
      bDel.onclick = () => { parkedFiles.splice(idx, 1); renderShelf(); };
      btns.append(bQr, bAct, bAi, bDel);
      chip.append(sp, btns);
      chips.appendChild(chip);
    });
  }

  // ================= SPOTLIGHT COMMAND BAR (Alt+Space) =================
  let spotItems = [];
  let spotSel = 0;
  let spotDebounce = null;
  async function runSpotlightSearch(q) {
    const res = await apiPost("/spotlight", { query: q || "" });
    spotItems = (res && res.items) || [];
    spotSel = 0;
    renderSpotlightList();
  }
  function renderSpotlightList() {
    const box = document.getElementById("spot-list");
    if (!box) return;
    box.innerHTML = "";
    spotItems.forEach((it, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `spot-row${idx === spotSel ? " active" : ""}${it.kind === "calc" ? " calc" : ""}`;
      btn.innerHTML = `<div class="spot-row-l"><span class="spot-row-title ellipsis">${escapeHtml(it.title)}</span><span class="spot-row-sub ellipsis">${escapeHtml(it.sub || "")}</span></div><span class="spot-pill">${escapeHtml(it.kind || "go")}</span>`;
      btn.onmouseenter = () => { spotSel = idx; highlightSpotlight(); };
      btn.onclick = () => executeSpotlightItem(it);
      box.appendChild(btn);
    });
  }
  function highlightSpotlight() {
    document.querySelectorAll("#spot-list .spot-row").forEach((el, i) => {
      el.classList.toggle("active", i === spotSel);
    });
  }
  async function executeSpotlightItem(it) {
    if (!it) return;
    if (it.id === "ask") {
      sendChatMessage(it.payload || "");
      return;
    }
    if (String(it.payload || "").startsWith("nav:")) {
      const page = String(it.payload).slice(4);
      setState(page, 360);
      return;
    }
    setState("idle", 260);
    await apiPost("/spotlight-run", { id: it.id, payload: it.payload });
    pollBackend();
  }

  // ================= IN-NOTCH SETTINGS PAGE =================
  let curNotchSettings = {};
  async function loadSettingsPage() {
    try {
      const r = await fetch(`${API}/settings`);
      if (!r.ok) return;
      curNotchSettings = await r.json();
      syncSettingsUI(curNotchSettings);
    } catch (_) {}
  }
  function syncSettingsUI(s) {
    const verEl = document.getElementById("set-ver-badge");
    if (verEl && s.version) verEl.textContent = s.version;
    const nameEl = document.getElementById("set-name");
    const locEl = document.getElementById("set-loc");
    if (nameEl) nameEl.value = s.user_name || "Sir";
    if (locEl) locEl.value = s.location || "Dhaka";
    const gSt = document.getElementById("set-gem-status");
    if (gSt) {
      gSt.textContent = s.has_gemini_key ? (s.gemini_masked || "Configured") : "Not set";
      gSt.classList.toggle("ok", Boolean(s.has_gemini_key));
    }
    const qSt = document.getElementById("set-groq-status");
    if (qSt) {
      qSt.textContent = s.has_groq_key ? (s.groq_masked || "Configured") : "Not set";
      qSt.classList.toggle("ok", Boolean(s.has_groq_key));
    }
    for (const k of ["wake_word", "live_notifs", "duck_audio", "speak_reply", "auto_update", "startup_boot"]) {
      const sw = document.getElementById(`tog-${k}`);
      if (sw) sw.classList.toggle("on", Boolean(s[k]));
    }
  }

  // ================= WEBCAM MIRROR =================
  async function startMirrorCamera() {
    if (mirrorStream) return;
    const stEl = document.getElementById("mirror-status");
    const vid = document.getElementById("mirror-video");
    stEl.textContent = "Starting camera...";
    stEl.classList.remove("hidden");
    try {
      mirrorStream = await navigator.mediaDevices.getUserMedia({ video: { width: 480, height: 480, facingMode: "user" }, audio: false });
      vid.srcObject = mirrorStream;
      stEl.classList.add("hidden");
    } catch (e) {
      stEl.textContent = "Camera unavailable or permission denied.";
    }
  }

  function stopMirrorCamera() {
    if (mirrorStream) {
      mirrorStream.getTracks().forEach((t) => t.stop());
      mirrorStream = null;
      document.getElementById("mirror-video").srcObject = null;
    }
  }

  // ================= CHIME LOOP =================
  function startChimeLoop() {
    stopChimeLoop();
    ipc({ cmd: "play_wav", name: "ios_timer_chime.wav" });
    chimeTimer = setInterval(() => {
      if (state === "timer_done") ipc({ cmd: "play_wav", name: "ios_timer_chime.wav" });
      else stopChimeLoop();
    }, 3200);
  }
  function stopChimeLoop() {
    if (chimeTimer) { clearInterval(chimeTimer); chimeTimer = null; }
  }

  // ================= CHAT ENGINE (RICH MARKDOWN + COPY + MODEL DROPDOWN) =================
  let lastModelSig = "";
  function renderModelDropdown(presets, activeId) {
    const sig = `${activeId}|${presets.length}`;
    if (sig === lastModelSig || !presets.length) return;
    lastModelSig = sig;
    const dd = document.getElementById("model-dropdown");
    dd.innerHTML = "";
    for (const p of presets) {
      const isAct = (p.id || "").toLowerCase() === (activeId || "").toLowerCase();
      const b = document.createElement("button");
      b.type = "button";
      b.className = `model-opt${isAct ? " active" : ""}`;
      b.innerHTML = `<span>${p.label}</span>${isAct ? ICONS.check : ""}`;
      b.onclick = async () => {
        dd.classList.add("hidden");
        document.getElementById("btn-model-menu").classList.remove("open");
        const r = await apiPost("/model-set", { model_id: p.id });
        if (r.model_label) document.getElementById("chat-model-lbl").textContent = r.model_label;
        pollBackend();
      };
      dd.appendChild(b);
    }
  }

  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function renderRichMarkdown(raw) {
    let html = escapeHtml(raw);
    html = html.replace(/```(?:[a-zA-Z0-9_+-]+)?\n([\s\S]*?)```/g, "<pre>$1</pre>");
    html = html.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
    html = html.replace(/\n/g, "<br>");
    return html;
  }

  function appendChatBubble(role, text, { withScreen = false, loading = false } = {}) {
    document.getElementById("chat-hero").classList.add("hidden");
    const box = document.getElementById("chat-messages");
    box.classList.remove("hidden");

    const row = document.createElement("div");
    row.className = `msg-row ${role}`;
    if (role === "assistant") {
      const av = document.createElement("div");
      av.className = "msg-avatar";
      av.innerHTML = ICONS.sparkles;
      row.appendChild(av);
    }

    const div = document.createElement("div");
    div.className = `msg ${role}`;
    const content = document.createElement("div");
    if (loading) {
      content.innerHTML = `<div class="typing-dots"><span></span><span></span><span></span></div>`;
    } else if (role === "user") {
      content.innerHTML = (withScreen ? `<span class="screen-tag">${ICONS.screen}Screen</span>` : "") + escapeHtml(text);
    } else {
      content.innerHTML = renderRichMarkdown(text);
    }
    div.appendChild(content);

    if (role === "assistant") {
      const cbtn = document.createElement("button");
      cbtn.type = "button";
      cbtn.className = "msg-copy-btn";
      cbtn.title = "Copy response";
      cbtn.innerHTML = ICONS.copy;
      cbtn.onclick = async () => {
        await apiPost("/clipboard-copy", { text: div.dataset.raw || content.textContent || "" });
        cbtn.innerHTML = ICONS.check;
        setTimeout(() => (cbtn.innerHTML = ICONS.copy), 1200);
      };
      div.appendChild(cbtn);
    }

    row.appendChild(div);
    box.appendChild(row);
    box.scrollTop = box.scrollHeight;
    return { bubble: div, content };
  }

  async function sendChatMessage(query, withScreen = false, filePath = "") {
    const q = (query || "").trim();
    if (!q || chatBusy) return;
    chatBusy = true;
    hasMessages = true;
    setState("chat", 480);
    appendChatBubble("user", q, { withScreen });
    const pending = appendChatBubble("assistant", "", { loading: true });
    const sendBtn = document.getElementById("chat-send-btn");
    sendBtn.disabled = true;

    const res = await apiPost("/chat", { query: q, with_screen: withScreen, file_path: filePath });
    const reply = res.reply || "No response received, Sir.";
    pending.bubble.dataset.raw = reply;
    pending.content.innerHTML = renderRichMarkdown(reply);
    document.getElementById("chat-messages").scrollTop = 999999;
    sendBtn.disabled = false;
    chatBusy = false;
  }

  // ================= RUST GLOBAL CALLBACKS (DRAG-DROP + COLOR PICKER) =================
  window.__jarvisDragEnter = () => {
    selectToolTab(0);
    setState("tools", 320);
    document.getElementById("shelf-drop-area").classList.add("drag-over");
  };
  window.__jarvisFilesDropped = (paths) => {
    document.getElementById("shelf-drop-area").classList.remove("drag-over");
    for (const p of paths || []) {
      if (!parkedFiles.includes(p)) parkedFiles.unshift(p);
    }
    parkedFiles = parkedFiles.slice(0, 12);
    renderShelf();
    selectToolTab(0);
    setState("tools", 320);
  };
  window.__jarvisColorPicked = async (hex) => {
    colorHex = hex;
    await apiPost("/clipboard-copy", { text: hex });
    document.getElementById("color-swatch").style.background = hex;
    document.getElementById("color-hex").textContent = `Copied ${hex}`;
    colorUntil = Date.now() + 2600;
    setState("idle_color", 280);
  };

  // ================= EVENT BINDINGS =================
  function selectToolTab(idx) {
    activeToolTab = idx;
    document.querySelectorAll("#tools-tabs .seg-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.tab) === idx));
    for (let i = 0; i < 4; i++) {
      document.getElementById(`tool-tab-${i}`).classList.toggle("hidden", i !== idx);
    }
    if (idx === 2 && state === "tools") startMirrorCamera();
    else stopMirrorCamera();
  }

  const DRUM_MAX = [23, 59, 59];
  const DRUM_ROW_H = 30;
  const DRUM_CENTER_Y = 45; // (120px viewport - 30px row) / 2
  const drumItems = [[], [], []];

  function initIosDrums() {
    for (let u = 0; u < 3; u++) {
      const track = document.getElementById(`drum-${u}`);
      track.innerHTML = "";
      drumItems[u] = [];
      for (let v = 0; v <= DRUM_MAX[u]; v++) {
        const div = document.createElement("div");
        div.className = "drum-item";
        div.textContent = String(v).padStart(2, "0");
        div.onclick = () => setDrumValue(u, v, true);
        track.appendChild(div);
        drumItems[u].push(div);
      }
      setDrumValue(u, wheelVals[u], false);
    }
  }

  function setDrumValue(unit, val, withTick = true) {
    const mod = DRUM_MAX[unit] + 1;
    const next = ((val % mod) + mod) % mod;
    const changed = next !== wheelVals[unit];
    wheelVals[unit] = next;
    const track = document.getElementById(`drum-${unit}`);
    const shiftY = DRUM_CENTER_Y - next * DRUM_ROW_H;
    track.style.transform = `translateY(${shiftY}px)`;
    const list = drumItems[unit];
    for (let i = 0; i < list.length; i++) {
      const d = Math.abs(i - next);
      if (d === 0) list[i].className = "drum-item active";
      else if (d === 1) list[i].className = "drum-item near";
      else list[i].className = "drum-item";
    }
    if (withTick && changed) ipc({ cmd: "play_wav", name: "ios_wheel_tick_v2.wav" });
  }

  function stepWheel(unit, dir) {
    setDrumValue(unit, wheelVals[unit] + dir, true);
  }

  function injectStaticIcons() {
    document.querySelectorAll("[data-media='prev_track']").forEach((b) => (b.innerHTML = ICONS.prev));
    document.querySelectorAll("[data-media='next_track']").forEach((b) => (b.innerHTML = ICONS.next));
    document.querySelectorAll("[data-media='play_pause']").forEach((b) => (b.innerHTML = ICONS.pause));
    document.getElementById("dash-lyrics-btn").innerHTML = ICONS.lyrics;
    document.getElementById("cal-ev-icon").innerHTML = ICONS.cal;
    document.getElementById("sys-hdr-icon").innerHTML = ICONS.system;
    document.getElementById("cpu-icon").innerHTML = ICONS.cpu;
    document.getElementById("ram-icon").innerHTML = ICONS.ram;
    document.getElementById("disk-icon").innerHTML = ICONS.disk;
    document.getElementById("btn-dash-cal").innerHTML = ICONS.cal;
    document.getElementById("btn-dash-tasks-ico").innerHTML = ICONS.tasks;
    document.getElementById("btn-open-chat").innerHTML = ICONS.sparkles;
    document.getElementById("btn-open-tools").innerHTML = ICONS.bento;
    document.getElementById("btn-open-hub").innerHTML = ICONS.hub;
    document.getElementById("btn-pin").innerHTML = ICONS.pin;
    document.getElementById("call-phone-svg").innerHTML = ICONS.phone;
    document.getElementById("mc-call-phone").innerHTML = ICONS.phone;
    document.getElementById("bt-svg").innerHTML = ICONS.bt;
    document.getElementById("batt-icon").innerHTML = ICONS.battery;
    document.getElementById("clk-cancel-btn").innerHTML = ICONS.close;
    document.getElementById("mc-cancel-btn").innerHTML = ICONS.close;
    document.getElementById("cc-cancel-btn").innerHTML = ICONS.close;
    document.getElementById("btn-td-dismiss").innerHTML = ICONS.close;
    document.getElementById("td-bell-svg").innerHTML = ICONS.bell;
    const icDec = document.getElementById("btn-ic-decline");
    const icAns = document.getElementById("btn-ic-answer");
    if (icDec) icDec.innerHTML = ICONS.phoneDown;
    if (icAns) icAns.innerHTML = ICONS.phoneUp;
    document.getElementById("shelf-svg").innerHTML = ICONS.folder;
    document.getElementById("ask-spark-svg").innerHTML = ICONS.sparkles;
    document.querySelectorAll('.nav-icon-btn[data-nav="idle"]').forEach((b) => (b.innerHTML = ICONS.close));
    document.querySelectorAll("[data-ico]").forEach((el) => {
      const svg = ICONS[el.dataset.ico];
      if (svg) el.innerHTML = svg;
    });
  }

  function bindEvents() {
    // Clicking any idle/hover pill expands into Dashboard (or VoiceOS Studio if clicking dictation pill)
    pillLayer.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      if (state === "idle_dictate") {
        selectVoiceTab(0);
        setState("voice", 360);
        return;
      }
      setState("dashboard", 360);
    });
    // Middle-click play/pause, right-click next track on idle pill
    pillLayer.addEventListener("auxclick", (e) => { if (e.button === 1) ipc({ cmd: "media", action: "play_pause" }); });
    pillLayer.addEventListener("contextmenu", (e) => { e.preventDefault(); ipc({ cmd: "media", action: "next_track" }); });
    // Mouse wheel volume on idle pill
    pillLayer.addEventListener("wheel", (e) => {
      e.preventDefault();
      const nextVol = Math.max(0, Math.min(1, hw.vol + (e.deltaY < 0 ? 0.05 : -0.05)));
      ipc({ cmd: "set_volume", val: nextVol });
    }, { passive: false });

    // Media transport buttons
    document.querySelectorAll("[data-media]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        ipc({ cmd: "media", action: btn.dataset.media });
      });
    });

    // Cancel timer buttons
    document.getElementById("clk-cancel-btn").onclick = (e) => { e.stopPropagation(); apiPost("/timer-stop"); };
    document.getElementById("mc-cancel-btn").onclick = (e) => { e.stopPropagation(); apiPost("/timer-stop"); };
    document.getElementById("cc-cancel-btn").onclick = (e) => { e.stopPropagation(); apiPost("/timer-stop"); };
    document.getElementById("call-mute-btn").onclick = (e) => { e.stopPropagation(); ipc({ cmd: "toggle_mic_mute" }); };
    document.getElementById("mc-call-mute-btn").onclick = (e) => { e.stopPropagation(); ipc({ cmd: "toggle_mic_mute" }); };

    // Dashboard cover click -> Lyrics, right-click -> Focus player
    const covWrap = document.getElementById("dash-cover-wrap");
    covWrap.onclick = () => setState("lyrics", 360);
    covWrap.oncontextmenu = (e) => { e.preventDefault(); apiPost("/focus-player"); };
    document.getElementById("dash-lyrics-btn").onclick = () => setState("lyrics", 360);

    // Interactive Seek Bar (Dashboard + Lyrics)
    const seekClick = (e) => {
      if (!be || !be.media || !be.media.dur_sec) return;
      const rect = e.currentTarget.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      apiPost("/seek", { seconds: ratio * be.media.dur_sec });
    };
    document.getElementById("dash-seek-bar").onclick = seekClick;
    document.getElementById("lyr-seek-bar").onclick = seekClick;

    // Dashboard 4-Pill Quick Bar
    document.getElementById("qp-timer").onclick = () => { selectToolTab(3); setState("tools", 360); };
    document.getElementById("qp-mirror").onclick = () => { selectToolTab(2); setState("tools", 360); };
    document.getElementById("qp-snip").onclick = () => sendChatMessage("Briefly describe what is on my screen right now, Sir.", true);
    document.getElementById("qp-focus").onclick = () => {
      if (be && be.clock && be.clock.active) apiPost("/timer-stop");
      else apiPost("/timer-start", { seconds: 1500, label: "Focus Session" });
    };

    // Vertical Volume Capsule (click/drag/wheel) + Audio Output Switcher
    const volSlider = document.getElementById("vol-slider");
    const volCol = volSlider.closest(".dash-vol-col");
    const setVolFromEvent = (e) => {
      const rect = volSlider.getBoundingClientRect();
      const val = Math.max(0, Math.min(1, 1 - (e.clientY - rect.top) / rect.height));
      ipc({ cmd: "set_volume", val });
    };
    let draggingVol = false;
    volSlider.onmousedown = (e) => { draggingVol = true; volCol.classList.add("dragging"); setVolFromEvent(e); };
    window.addEventListener("mousemove", (e) => { if (draggingVol) setVolFromEvent(e); });
    window.addEventListener("mouseup", () => { draggingVol = false; volCol.classList.remove("dragging"); });
    volSlider.addEventListener("wheel", (e) => {
      e.preventDefault();
      ipc({ cmd: "set_volume", val: Math.max(0, Math.min(1, hw.vol + (e.deltaY < 0 ? 0.05 : -0.05))) });
    }, { passive: false });

    const spkBtn = document.getElementById("vol-spk-btn");
    spkBtn.onclick = () => document.getElementById("audio-popover").classList.toggle("hidden");
    spkBtn.oncontextmenu = (e) => { e.preventDefault(); ipc({ cmd: "toggle_mute" }); };

    // Dashboard Rail (Calendar & Tasks icon drawers when music is playing + AI Chat, Tools, Hub, Pin)
    document.getElementById("btn-dash-cal").onclick = () => {
      musicDrawer = musicDrawer === "cal" ? null : "cal";
      syncDashboardLayout();
      setState("dashboard", 440);
    };
    document.getElementById("btn-dash-tasks").onclick = () => {
      musicDrawer = musicDrawer === "tasks" ? null : "tasks";
      if (musicDrawer === "tasks") setSmartStack(0);
      syncDashboardLayout();
      setState("dashboard", 440);
    };
    document.getElementById("btn-open-chat").onclick = () => setState("chat", 480);
    document.getElementById("btn-open-chat").oncontextmenu = (e) => {
      e.preventDefault();
      selectVoiceTab(0);
      setState("voice", 440);
    };
    document.getElementById("btn-open-tools").onclick = () => setState("tools", 480);
    document.getElementById("btn-open-tools").oncontextmenu = (e) => { e.preventDefault(); setState("spotlight", 320); };
    document.getElementById("btn-open-hub").onclick = () => setState("suggestions", 480);
    document.getElementById("btn-open-hub").oncontextmenu = (e) => { e.preventDefault(); setState("settings", 360); };
    document.getElementById("btn-pin").oncontextmenu = (e) => { e.preventDefault(); setState("settings", 360); };
    document.getElementById("btn-pin").onclick = () => {
      pinned = !pinned;
      document.getElementById("btn-pin").classList.toggle("pinned", pinned);
      ipc({ cmd: "bounds", w: targetW, h: targetH, expanded: EXPANDED.has(state), pinned });
    };

    // macOS Smart Stack (smooth wheel swipe, pager dots, inline task add, Control Center tiles)
    setSmartStack(smartStackIdx);
    const ssEl = document.getElementById("smart-stack");
    ssEl.addEventListener("wheel", (e) => {
      e.preventDefault();
      const now = performance.now();
      if (now - lastSsWheel < 220) return;
      lastSsWheel = now;
      setSmartStack(smartStackIdx + (e.deltaY > 0 ? 1 : -1));
    }, { passive: false });
    document.querySelectorAll("#ss-dots .ss-dot").forEach((dot) => {
      dot.onclick = () => setSmartStack(Number(dot.dataset.ss));
    });
    const taskForm = document.getElementById("ss-task-form");
    const taskInp = document.getElementById("ss-task-input");
    document.getElementById("ss-task-add-btn").onclick = () => {
      const opening = taskForm.classList.contains("hidden");
      taskForm.classList.toggle("hidden", !opening);
      if (opening) {
        ipc({ cmd: "focus_window" });
        setTimeout(() => taskInp.focus(), 40);
      }
    };
    taskInp.addEventListener("focus", () => ipc({ cmd: "focus_window" }));
    taskForm.onsubmit = async (e) => {
      e.preventDefault();
      const val = taskInp.value.trim();
      taskInp.value = "";
      taskForm.classList.add("hidden");
      if (val) {
        await apiPost("/task-add", { title: val });
        lastTasksSig = "";
        pollBackend();
      }
    };
    document.getElementById("cc-mic").onclick = () => ipc({ cmd: "toggle_mic_mute" });
    document.getElementById("cc-audio").onclick = () => document.getElementById("audio-popover").classList.toggle("hidden");
    document.getElementById("cc-snip").onclick = () => sendChatMessage("Briefly describe what is on my screen right now, Sir.", true);
    document.getElementById("cc-lock").onclick = () => apiPost("/pc-lock");

    // Shared Nav Buttons
    document.querySelectorAll("[data-nav]").forEach((b) => {
      b.onclick = () => setState(b.dataset.nav, 340);
    });

    // Utility Hub Tabs
    document.querySelectorAll("#tools-tabs .seg-btn").forEach((b) => {
      b.onclick = () => selectToolTab(Number(b.dataset.tab));
    });
    document.getElementById("btn-shelf-snip").onclick = () => sendChatMessage("Analyze what is on my screen right now, Sir.", true);

    // Webcam Mirror Ring Light
    document.getElementById("btn-mirror-light").onclick = () => {
      mirrorLightOn = !mirrorLightOn;
      document.getElementById("mirror-frame").classList.toggle("ring-light", mirrorLightOn);
      document.getElementById("btn-mirror-light").textContent = `Ring Light: ${mirrorLightOn ? "On" : "Off"}`;
    };

    // True iOS 3-Drum Timer Wheel (scroll, drag, click, smooth preset roll!)
    initIosDrums();
    document.querySelectorAll(".drum-col").forEach((col) => {
      const unit = Number(col.dataset.unit);
      col.addEventListener("wheel", (e) => {
        e.preventDefault();
        stepWheel(unit, e.deltaY > 0 ? 1 : -1);
      }, { passive: false });
      let dragY = null;
      col.addEventListener("mousedown", (e) => { dragY = e.clientY; });
      window.addEventListener("mousemove", (e) => {
        if (dragY === null) return;
        const dy = e.clientY - dragY;
        if (Math.abs(dy) >= 22) {
          stepWheel(unit, dy < 0 ? 1 : -1);
          dragY = e.clientY;
        }
      });
      window.addEventListener("mouseup", () => { dragY = null; });
    });
    document.querySelectorAll(".tp-chip").forEach((c) => {
      c.onclick = () => {
        const mins = Number(c.dataset.min);
        setDrumValue(0, 0, false);
        setDrumValue(1, mins, true);
        setDrumValue(2, 0, false);
      };
    });
    document.getElementById("btn-timer-start").onclick = () => {
      const total = wheelVals[0] * 3600 + wheelVals[1] * 60 + wheelVals[2];
      if (total > 0) {
        apiPost("/timer-start", { seconds: total, label: "Notch Timer" });
        setState("idle", 480);
      }
    };
    document.getElementById("btn-timer-stop").onclick = () => {
      apiPost("/timer-stop");
      setDrumValue(0, 0, false);
      setDrumValue(1, 15, true);
      setDrumValue(2, 0, false);
    };

    // Quick Tools & Auto-Saved Scratchpad
    document.getElementById("qt-color").onclick = () => {
      setState("idle", 220);
      ipc({ cmd: "pick_color" });
    };
    document.getElementById("qt-voice").onclick = () => setState("voice", 360);
    const pad = document.getElementById("scratchpad-input");
    let savePadT = null;
    pad.addEventListener("focus", () => ipc({ cmd: "focus_window" }));
    pad.addEventListener("input", () => {
      clearTimeout(savePadT);
      savePadT = setTimeout(() => apiPost("/notes-save", { text: pad.value }), 450);
    });
    fetch(`${API}/notes`).then((r) => r.json()).then((d) => { if (d.text) pad.value = d.text; }).catch(() => {});

    // Lyrics Offset
    document.getElementById("lyr-minus").onclick = () => apiPost("/lyrics-offset", { delta: -0.5 }).then(pollBackend);
    document.getElementById("lyr-plus").onclick = () => apiPost("/lyrics-offset", { delta: 0.5 }).then(pollBackend);

    // Quick Chat (Model Dropdown, Hero Chips, Unified Composer, Screen-See, Mic, Clear)
    const modelBtn = document.getElementById("btn-model-menu");
    const modelDd = document.getElementById("model-dropdown");
    modelBtn.onclick = (e) => {
      e.stopPropagation();
      const willOpen = modelDd.classList.contains("hidden");
      modelDd.classList.toggle("hidden", !willOpen);
      modelBtn.classList.toggle("open", willOpen);
    };
    document.addEventListener("click", () => {
      modelDd.classList.add("hidden");
      modelBtn.classList.remove("open");
    });

    document.getElementById("btn-chat-voice-top").onclick = () => setState("voice", 480);
    document.getElementById("btn-comp-mic").onclick = () => setState("voice", 480);

    document.querySelectorAll(".hero-chip").forEach((chip) => {
      chip.onclick = () => sendChatMessage(chip.dataset.prompt, chip.dataset.screen === "true");
    });

    const screenBtn = document.getElementById("btn-chat-screen");
    screenBtn.onclick = () => {
      chatWithScreen = !chatWithScreen;
      screenBtn.classList.toggle("armed", chatWithScreen);
      screenBtn.title = chatWithScreen ? "Screen capture armed (click to disarm)" : "Attach live screen capture";
    };

    document.getElementById("btn-chat-clear").onclick = () => {
      hasMessages = false;
      document.getElementById("chat-messages").innerHTML = "";
      document.getElementById("chat-messages").classList.add("hidden");
      document.getElementById("chat-hero").classList.remove("hidden");
      setState("chat", 460);
    };

    const chatInput = document.getElementById("chat-input");
    const sendBtn = document.getElementById("chat-send-btn");
    chatInput.addEventListener("focus", () => ipc({ cmd: "focus_window" }));
    chatInput.addEventListener("input", () => {
      sendBtn.classList.toggle("ready", chatInput.value.trim().length > 0);
    });
    document.getElementById("chat-form").onsubmit = (e) => {
      e.preventDefault();
      const val = chatInput.value.trim();
      if (!val) return;
      chatInput.value = "";
      sendBtn.classList.remove("ready");
      const ws = chatWithScreen;
      if (chatWithScreen) {
        chatWithScreen = false;
        screenBtn.classList.remove("armed");
      }
      sendChatMessage(val, ws);
    };

    // Native VoiceOS Studio (Tabs, Dictate, Polish Styles, Auto-Duck, Agent Orb, History)
    document.querySelectorAll("#voice-tabs .seg-btn").forEach((b) => {
      b.onclick = () => selectVoiceTab(Number(b.dataset.vtab));
    });
    document.getElementById("vos-dict-btn").onclick = () => {
      if (dictLocalActive || (be && be.dictate && be.dictate.phase === "listening")) {
        stopNativeDictation();
      } else {
        startNativeDictation();
      }
    };
    document.querySelectorAll("#vos-styles .vos-style-btn").forEach((b) => {
      b.onclick = () => apiPost("/voiceos-settings", { polish_style: b.dataset.style }).then(pollBackend);
    });
    document.getElementById("vos-duck-btn").onclick = () => {
      const next = voiceosSettings.duck_audio === false;
      apiPost("/voiceos-settings", { duck_audio: next }).then(pollBackend);
    };
    document.getElementById("vos-copy-last").onclick = async () => {
      const items = (be && be.voiceos && be.voiceos.history) || [];
      if (!items.length) return;
      await apiPost("/clipboard-copy", { text: items[0].text });
      const b = document.getElementById("vos-copy-last");
      b.textContent = "Copied!";
      setTimeout(() => (b.textContent = "Copy"), 1000);
    };
    document.getElementById("vos-paste-last").onclick = () => {
      setState("idle", 220);
      setTimeout(() => apiPost("/voiceos-paste-last"), 120);
    };
    document.getElementById("vos-sc-btn").onclick = () => {
      const order = ["auto", "on", "off"];
      const cur = voiceosSettings.screen_ctx || "auto";
      const next = order[(order.indexOf(cur) + 1) % order.length];
      apiPost("/voiceos-settings", { screen_ctx: next }).then(pollBackend);
    };
    const wakeBtnEl = document.getElementById("vos-wake-btn");
    if (wakeBtnEl) {
      wakeBtnEl.onclick = () => {
        const next = voiceosSettings.wake_word === false;
        apiPost("/voiceos-settings", { wake_word: next }).then(pollBackend);
      };
    }
    document.getElementById("vos-tts-btn").onclick = () => {
      const next = voiceosSettings.speak_reply === false;
      apiPost("/voiceos-settings", { speak_reply: next }).then(pollBackend);
    };
    document.getElementById("vos-agent-copy").onclick = async () => {
      const txt = (be && be.voice && be.voice.last_text) || "";
      if (!txt) return;
      await apiPost("/clipboard-copy", { text: txt });
      const b = document.getElementById("vos-agent-copy");
      b.textContent = "Copied!";
      setTimeout(() => (b.textContent = "Copy"), 1000);
    };
    document.getElementById("vos-agent-paste").onclick = () => {
      const txt = (be && be.voice && be.voice.last_text) || "";
      if (!txt) return;
      setState("idle", 220);
      setTimeout(() => apiPost("/voiceos-paste-last", { text: txt }), 120);
    };
    document.getElementById("vos-hist-clear").onclick = () =>
      apiPost("/voiceos-clear-history").then(pollBackend);

    const toggleVoice = () => apiPost("/voice-toggle").then(pollBackend);
    document.getElementById("btn-voice-toggle").onclick = toggleVoice;
    document.getElementById("voice-orb").onclick = toggleVoice;

    // Hub Tabs
    document.querySelectorAll("#hub-tabs .seg-btn").forEach((b) => {
      b.onclick = () => {
        activeHubTab = Number(b.dataset.htab);
        document.querySelectorAll("#hub-tabs .seg-btn").forEach((x) => x.classList.toggle("active", Number(x.dataset.htab) === activeHubTab));
        document.getElementById("hub-sugg-list").classList.toggle("hidden", activeHubTab !== 0);
        document.getElementById("hub-comp-list").classList.toggle("hidden", activeHubTab !== 1);
      };
    });

    // Toast & Timer Done
    document.getElementById("btn-toast-reply").onclick = () => {
      const t = document.getElementById("toast-title").textContent || "";
      const b = document.getElementById("toast-text").textContent || "";
      setState("chat", 340);
      const inp = document.getElementById("chat-input");
      if (inp && (t || b)) {
        inp.value = `Draft a quick reply to "${t}": ${b.slice(0, 120)}`;
        document.getElementById("chat-send-btn").classList.add("ready");
      }
    };
    document.getElementById("btn-toast-dismiss").onclick = () => setState("idle", 300);

    // Incoming Call Takeover (Decline / Answer)
    const icDecBtn = document.getElementById("btn-ic-decline");
    if (icDecBtn) {
      icDecBtn.onclick = () => {
        setState("idle", 300);
        apiPost("/incoming-call-action", { action: "decline" }).then(pollBackend);
      };
    }
    const icAnsBtn = document.getElementById("btn-ic-answer");
    if (icAnsBtn) {
      icAnsBtn.onclick = () => {
        setState("idle", 300);
        apiPost("/incoming-call-action", { action: "answer" }).then(pollBackend);
      };
    }

    // 1-Click OTP Copy Pill
    const otpBtn = document.getElementById("otp-copy-btn");
    if (otpBtn) {
      otpBtn.onclick = (e) => {
        e.stopPropagation();
        apiPost("/otp-copy", {}).then(pollBackend);
      };
    }

    // Universal Live Activity Pill (scroll wheel cycles active items, click opens click_url)
    const laPill = document.getElementById("pill-activity");
    if (laPill) {
      laPill.addEventListener("wheel", (e) => {
        const list = (be && Array.isArray(be.live_activities)) ? be.live_activities : [];
        if (list.length > 1) {
          e.preventDefault();
          e.stopPropagation();
          liveActIdx = (liveActIdx + (e.deltaY > 0 ? 1 : -1) + list.length) % list.length;
        }
      }, { passive: false });
      laPill.onclick = (e) => {
        const list = (be && Array.isArray(be.live_activities)) ? be.live_activities : [];
        const act = list.length ? list[((liveActIdx % list.length) + list.length) % list.length] : null;
        if (act && act.click_url) {
          e.stopPropagation();
          apiPost("/open-file", { path: act.click_url });
        }
      };
    }

    // Two-Way AirDrop: Receive from Phone / iPad QR button
    const recvBtn = document.getElementById("btn-shelf-receive");
    if (recvBtn) {
      recvBtn.onclick = async () => {
        const res = await apiPost("/file-receive-qr", {});
        if (res && res.ok) {
          lastQrUrl = res.url || "";
          document.getElementById("qr-svg-wrap").innerHTML = res.svg || "";
          document.getElementById("qr-fname").textContent = "Receive from Phone / iPad";
          document.getElementById("qr-sub").textContent = `Scan to upload files or links · ${res.expires_min}m`;
          document.getElementById("ask-jarvis-card").classList.add("hidden");
          document.getElementById("qr-drop-card").classList.remove("hidden");
        } else {
          showShelfToast("Could not start Receive QR");
        }
      };
    }

    // QR Drop Card controls
    const qrCopy = document.getElementById("btn-qr-copy");
    if (qrCopy) {
      qrCopy.onclick = async () => {
        if (!lastQrUrl) return;
        await apiPost("/clipboard-copy", { text: lastQrUrl });
        qrCopy.textContent = "Copied!";
        setTimeout(() => (qrCopy.textContent = "Copy URL"), 1100);
      };
    }
    const qrClose = document.getElementById("btn-qr-close");
    if (qrClose) {
      qrClose.onclick = () => {
        document.getElementById("qr-drop-card").classList.add("hidden");
        document.getElementById("ask-jarvis-card").classList.remove("hidden");
      };
    }

    // Spotlight Command Bar bindings (live search + Up/Down/Enter navigation)
    const spotInp = document.getElementById("spot-input");
    if (spotInp) {
      spotInp.addEventListener("focus", () => ipc({ cmd: "focus_window" }));
      spotInp.addEventListener("input", () => {
        clearTimeout(spotDebounce);
        spotDebounce = setTimeout(() => runSpotlightSearch(spotInp.value), 55);
      });
      spotInp.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown") {
          e.preventDefault();
          if (spotItems.length) { spotSel = (spotSel + 1) % spotItems.length; highlightSpotlight(); }
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          if (spotItems.length) { spotSel = (spotSel - 1 + spotItems.length) % spotItems.length; highlightSpotlight(); }
        } else if (e.key === "Enter") {
          e.preventDefault();
          executeSpotlightItem(spotItems[spotSel] || spotItems[0]);
        } else if (e.key === "Escape") {
          setState("idle", 260);
        }
      });
    }

    // In-Notch Settings Page bindings
    for (const id of ["set-name", "set-loc", "set-gemini", "set-groq"]) {
      const el = document.getElementById(id);
      if (el) el.addEventListener("focus", () => ipc({ cmd: "focus_window" }));
    }
    document.querySelectorAll(".set-tog-row").forEach((row) => {
      row.onclick = async () => {
        const key = row.dataset.skey;
        const nextVal = !curNotchSettings[key];
        curNotchSettings[key] = nextVal;
        syncSettingsUI(curNotchSettings);
        const res = await apiPost("/settings", { [key]: nextVal });
        if (res && res.settings) {
          curNotchSettings = res.settings;
          syncSettingsUI(curNotchSettings);
        }
        pollBackend();
      };
    });
    const setSaveBtn = document.getElementById("btn-set-save");
    if (setSaveBtn) {
      setSaveBtn.onclick = async () => {
        const payload = {
          user_name: document.getElementById("set-name").value.trim(),
          location: document.getElementById("set-loc").value.trim(),
        };
        const gVal = document.getElementById("set-gemini").value.trim();
        const qVal = document.getElementById("set-groq").value.trim();
        if (gVal) payload.gemini_api_key = gVal;
        if (qVal) payload.groq_api_key = qVal;
        const res = await apiPost("/settings", payload);
        if (res && res.settings) {
          curNotchSettings = res.settings;
          syncSettingsUI(curNotchSettings);
          document.getElementById("set-gemini").value = "";
          document.getElementById("set-groq").value = "";
          const m = document.getElementById("set-save-msg");
          if (m) { m.textContent = "Saved!"; setTimeout(() => (m.textContent = ""), 1800); }
        }
        pollBackend();
      };
    }
    const setUpdBtn = document.getElementById("btn-set-upd");
    if (setUpdBtn) {
      setUpdBtn.onclick = async () => {
        const m = document.getElementById("set-upd-msg");
        if (m) m.textContent = "Checking...";
        const res = await apiPost("/check-updates", {});
        if (m) {
          m.textContent = (res && (res.binary || res.source))
            ? "Updated! Reloading..."
            : (res && res.skipped ? "Dev mode (local)" : "Up to date");
          setTimeout(() => (m.textContent = ""), 3000);
        }
      };
    }
    document.getElementById("btn-td-more").onclick = () => {
      stopChimeLoop();
      apiPost("/timer-start", { seconds: 60, label: "Extra Minute" });
      setState("idle", 340);
    };
    document.getElementById("btn-td-dismiss").onclick = () => {
      stopChimeLoop();
      apiPost("/timer-stop");
      setState("idle", 340);
    };
  }

  // ================= BOOT =================
  injectStaticIcons();
  bindEvents();
  updateCalendarClock();
  updateIslandSVG(curW, curH);
  ipc({ cmd: "bounds", w: curW, h: curH, expanded: false, pinned: false });
  pollBackend();
  setInterval(pollBackend, 300);
  setInterval(updateCalendarClock, 15000);
  requestAnimationFrame(animLoop);
})();
