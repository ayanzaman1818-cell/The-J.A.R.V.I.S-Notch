// Universal Browser Live Activities Bridge -> The J.A.R.V.I.S Notch (127.0.0.1:18765)
const API = "http://127.0.0.1:18765";
const trackedDownloads = new Set();

async function pushActivity(payload) {
  try {
    await fetch(`${API}/live-activity/update`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (_) {}
}

async function endActivity(id, showTick = true) {
  try {
    await fetch(`${API}/live-activity/end`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, show_tick: showTick }),
    });
  } catch (_) {}
}

// 1. Universal Browser Downloads (Chrome / Edge / Brave) -> Live Notch Progress Bar + Green Tickmark!
async function pollDownloads() {
  try {
    const items = await chrome.downloads.search({ state: "in_progress" });
    const seen = new Set();
    for (const d of items) {
      const id = `browser_dl_${d.id}`;
      seen.add(id);
      trackedDownloads.add(id);
      const name = (d.filename || d.url || "Download").split(/[\\/]/).pop().slice(0, 30);
      const frac = d.totalBytes > 0 ? Math.max(0, Math.min(1, d.bytesReceived / d.totalBytes)) : 0;
      const pct = d.totalBytes > 0 ? `${Math.round(frac * 100)}%` : `${Math.round(d.bytesReceived / 1048576)} MB`;
      pushActivity({
        id,
        app: "Browser",
        left_text: name,
        right_text: pct,
        color: "#38bdf8",
        progress: d.totalBytes > 0 ? frac : null,
        priority: 15,
        ttl_sec: 12,
      });
    }
    for (const oldId of [...trackedDownloads]) {
      if (!seen.has(oldId)) {
        trackedDownloads.delete(oldId);
        endActivity(oldId, true);
      }
    }
  } catch (_) {}
}
setInterval(pollDownloads, 1500);

// 2. Receive live page detections & Pinned-Tab updates from content.js / popup.js
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.type) return;
  if (msg.type === "LA_UPDATE" && msg.payload) {
    pushActivity(msg.payload);
    sendResponse({ ok: true });
  } else if (msg.type === "LA_END" && msg.id) {
    endActivity(msg.id, Boolean(msg.show_tick));
    sendResponse({ ok: true });
  }
});

// 3. Clean up pinned tab Live Activity if user closes the tab
chrome.tabs.onRemoved.addListener(async (tabId) => {
  const data = await chrome.storage.local.get("pinnedTabId");
  if (data.pinnedTabId === tabId) {
    await chrome.storage.local.remove("pinnedTabId");
    endActivity("pinned_tab", false);
  }
});
