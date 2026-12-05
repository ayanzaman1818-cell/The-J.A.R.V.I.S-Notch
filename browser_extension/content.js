// Universal Web Live Activity Detector (Food Delivery ETAs, Cloud Builds, Sports Scores, & Pinned Tabs)
(() => {
  const host = (location.hostname || "").toLowerCase();
  const tabKey = `web_${host.replace(/[^a-z0-9]/g, "_").slice(0, 24)}`;
  let lastSig = "";

  function detectBuiltInSite() {
    const title = (document.title || "").trim();
    const textSample = (document.body?.innerText || "").slice(0, 2500);

    // 1. Food Delivery & Ride Tracking (Foodpanda, Uber Eats, Uber, DoorDash, Deliveroo)
    if (/(foodpanda|ubereats|uber\.com|doordash|deliveroo|pathao|chaldal)/.test(host)) {
      const mEta = textSample.match(/\b(\d{1,3}\s*(?:-\s*\d{1,3}\s*)?(?:min|mins|minutes))\b/i);
      const mStatus = textSample.match(/\b(arriving|on the way|picked up|preparing|driver nearby|rider is|heading to you)\b/i);
      if (mEta || mStatus) {
        return {
          id: tabKey,
          app: host.split(".").slice(-2, -1)[0].toUpperCase(),
          left_text: (mStatus ? mStatus[1] : "Order Live").replace(/^\w/, (c) => c.toUpperCase()),
          right_text: mEta ? mEta[1] : "Live",
          color: "#30d158",
          click_url: location.href,
          priority: 14,
          ttl_sec: 15,
        };
      }
    }

    // 2. GitHub Actions / Vercel / Netlify / Render Live Deploys
    if (/(github\.com|vercel\.com|netlify\.com|render\.com)/.test(host)) {
      const building = /\b(in progress|building|deploying|queued)\b/i.test(title + " " + textSample.slice(0, 800));
      if (building && /(actions|deploy|build|runs)/i.test(location.pathname)) {
        return {
          id: tabKey,
          app: host.includes("github") ? "GitHub" : (host.includes("vercel") ? "Vercel" : "Deploy"),
          left_text: title.split("·")[0].trim().slice(0, 30) || "Building...",
          right_text: "Building",
          color: "#ff9f0a",
          click_url: location.href,
          priority: 12,
          ttl_sec: 15,
        };
      }
    }

    // 3. YouTube Studio Upload Progress
    if (host.includes("studio.youtube.com")) {
      const mUp = textSample.match(/Uploading\s+(\d{1,3})%/i);
      if (mUp) {
        const pct = Number(mUp[1]);
        return {
          id: tabKey,
          app: "YouTube",
          left_text: "Uploading video",
          right_text: `${pct}%`,
          color: "#ff453a",
          progress: pct / 100,
          click_url: location.href,
          priority: 14,
          ttl_sec: 15,
        };
      }
    }

    // 4. Google Live Sports Scoreboard
    if (host.includes("google.") && /search/.test(location.pathname)) {
      const scoreEl = document.querySelector(".imso_mh__l-tm-sc, .imso_mh__r-tm-sc");
      if (scoreEl) {
        const teams = [...document.querySelectorAll(".ellipsisize span, .imso_mh__first-tn-ed, .imso_mh__second-tn-ed")]
          .map((e) => e.textContent.trim()).filter(Boolean);
        const scores = [...document.querySelectorAll(".imso_mh__l-tm-sc, .imso_mh__r-tm-sc")]
          .map((e) => e.textContent.trim()).filter(Boolean);
        const clock = document.querySelector(".imso_mh__lv-m-stts-cont")?.textContent?.trim() || "LIVE";
        if (scores.length >= 2) {
          const t1 = (teams[0] || "Home").slice(0, 10);
          const t2 = (teams[1] || "Away").slice(0, 10);
          return {
            id: "google_live_sport",
            app: "Sports",
            left_text: `${t1} ${scores[0]} - ${scores[1]} ${t2}`,
            right_text: clock.slice(0, 12),
            color: "#30d158",
            click_url: location.href,
            priority: 13,
            ttl_sec: 20,
          };
        }
      }
    }

    return null;
  }

  async function tick() {
    const det = detectBuiltInSite();
    if (det) {
      const sig = JSON.stringify([det.left_text, det.right_text, det.progress]);
      if (sig !== lastSig) lastSig = sig;
      chrome.runtime.sendMessage({ type: "LA_UPDATE", payload: det }).catch(() => {});
      return;
    }

    // Check if THIS tab was manually pinned by the user via the popup ("Pin Any Tab to Notch")
    try {
      const data = await chrome.storage.local.get(["pinnedUrl", "pinnedColor"]);
      if (data.pinnedUrl && data.pinnedUrl === location.href) {
        const cleanTitle = (document.title || host).slice(0, 34);
        const mNum = cleanTitle.match(/(\d{1,3}%|\d{1,2}:\d{2})/);
        chrome.runtime.sendMessage({
          type: "LA_UPDATE",
          payload: {
            id: "pinned_tab",
            app: host.replace(/^www\./, "").slice(0, 14),
            left_text: cleanTitle,
            right_text: mNum ? mNum[1] : "Pinned",
            color: data.pinnedColor || "#38bdf8",
            click_url: location.href,
            priority: 11,
            ttl_sec: 12,
          },
        }).catch(() => {});
      }
    } catch (_) {}
  }

  setInterval(tick, 3500);
  setTimeout(tick, 1200);
})();
