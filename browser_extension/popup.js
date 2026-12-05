const st = document.getElementById("status");
document.getElementById("btn-pin").onclick = async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url) return;
  await chrome.storage.local.set({ pinnedTabId: tab.id, pinnedUrl: tab.url, pinnedColor: "#38bdf8" });
  chrome.runtime.sendMessage({
    type: "LA_UPDATE",
    payload: {
      id: "pinned_tab",
      app: "Tab",
      left_text: (tab.title || "Pinned Tab").slice(0, 34),
      right_text: "Pinned",
      color: "#38bdf8",
      click_url: tab.url,
      priority: 11,
      ttl_sec: 15,
    },
  });
  st.textContent = "Pinned to Notch!";
};
document.getElementById("btn-unpin").onclick = async () => {
  await chrome.storage.local.remove(["pinnedTabId", "pinnedUrl"]);
  chrome.runtime.sendMessage({ type: "LA_END", id: "pinned_tab", show_tick: false });
  st.textContent = "Unpinned";
};
