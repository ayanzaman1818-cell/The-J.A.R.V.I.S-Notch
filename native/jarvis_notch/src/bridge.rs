//! Non-blocking HTTP bridge client talking to Python JARVIS backend (`127.0.0.1:18765`).

use std::io::{Read, Write};
use std::net::TcpStream;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use serde::Deserialize;

#[derive(Debug, Clone, Default, Deserialize)]
pub struct MediaSnapshot {
    #[serde(default)]
    pub playing: bool,
    #[serde(default)]
    pub track: String,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub pos_sec: f32,
    #[serde(default)]
    pub dur_sec: f32,
    #[serde(default)]
    pub palette: Vec<[u8; 3]>,
    #[serde(default)]
    pub cover_seq: u64,
}

#[derive(Debug, Clone, Default, Deserialize)]
pub struct WeatherSnapshot {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub condition: String,
    #[serde(default)]
    pub label: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
pub struct LyricsSnapshot {
    #[serde(default)]
    pub header: String,
    #[serde(default)]
    pub active_line: String,
    #[serde(default)]
    pub next_line: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
pub struct BridgeState {
    #[serde(default)]
    pub media: MediaSnapshot,
    #[serde(default)]
    pub weather: WeatherSnapshot,
    #[serde(default)]
    pub event_label: String,
    #[serde(default)]
    pub model_label: String,
    #[serde(default)]
    pub lyrics: LyricsSnapshot,
    #[serde(default)]
    pub toast_title: String,
    #[serde(default)]
    pub toast_body: String,
    #[serde(default)]
    pub toast_seq: u64,
}

pub struct JarvisBridge {
    pub state: Arc<Mutex<BridgeState>>,
    pub cover_png: Arc<Mutex<Option<(u64, Vec<u8>)>>>,
    pub chat_reply: Arc<Mutex<Option<(String, String)>>>,
    pub chat_busy: Arc<Mutex<bool>>,
}

impl JarvisBridge {
    pub fn start() -> Self {
        let state = Arc::new(Mutex::new(BridgeState::default()));
        let cover_png = Arc::new(Mutex::new(None));
        let chat_reply = Arc::new(Mutex::new(None));
        let chat_busy = Arc::new(Mutex::new(false));

        let st_bg = Arc::clone(&state);
        let cov_bg = Arc::clone(&cover_png);
        thread::spawn(move || {
            let mut last_cov_seq: u64 = 0;
            loop {
                if let Some(body) = http_request("GET", "/state", None, 900) {
                    if let Ok(parsed) = serde_json::from_str::<BridgeState>(&body) {
                        let cov_seq = parsed.media.cover_seq;
                        if let Ok(mut guard) = st_bg.lock() {
                            *guard = parsed;
                        }
                        if cov_seq > 0 && cov_seq != last_cov_seq {
                            if let Some(bytes) = http_get_bytes("/cover.png", 1500) {
                                if bytes.len() > 64 {
                                    if let Ok(mut cg) = cov_bg.lock() {
                                        *cg = Some((cov_seq, bytes));
                                    }
                                    last_cov_seq = cov_seq;
                                }
                            }
                        }
                    }
                }
                thread::sleep(Duration::from_millis(550));
            }
        });

        Self {
            state,
            cover_png,
            chat_reply,
            chat_busy,
        }
    }

    pub fn take_new_cover(&self, cur_seq: u64) -> Option<(u64, Vec<u8>)> {
        let g = self.cover_png.lock().ok()?;
        let (seq, bytes) = g.as_ref()?;
        if *seq != cur_seq {
            Some((*seq, bytes.clone()))
        } else {
            None
        }
    }

    pub fn snapshot(&self) -> BridgeState {
        self.state.lock().map(|g| g.clone()).unwrap_or_default()
    }

    pub fn send_chat(&self, query: String) {
        if query.trim().is_empty() {
            return;
        }
        if let Ok(mut b) = self.chat_busy.lock() {
            if *b {
                return;
            }
            *b = true;
        }
        let reply_arc = Arc::clone(&self.chat_reply);
        let busy_arc = Arc::clone(&self.chat_busy);
        thread::spawn(move || {
            let payload = serde_json::json!({ "query": query }).to_string();
            let resp = http_request("POST", "/chat", Some(&payload), 90_000)
                .and_then(|b| serde_json::from_str::<serde_json::Value>(&b).ok())
                .and_then(|v| v.get("reply").and_then(|r| r.as_str()).map(|s| s.to_string()))
                .unwrap_or_else(|| "JARVIS backend is offline — start `py main.py` first, Sir.".to_string());
            if let Ok(mut r) = reply_arc.lock() {
                *r = Some((query, resp));
            }
            if let Ok(mut b) = busy_arc.lock() {
                *b = false;
            }
        });
    }

    pub fn cycle_model(&self) {
        thread::spawn(|| {
            let _ = http_request("POST", "/model-cycle", Some("{}"), 2000);
        });
    }

    pub fn seek_media(&self, seconds: f32) {
        thread::spawn(move || {
            let payload = serde_json::json!({ "seconds": seconds }).to_string();
            let _ = http_request("POST", "/seek", Some(&payload), 2000);
        });
    }

    pub fn trigger_snip_ask(&self) {
        let reply_arc = Arc::clone(&self.chat_reply);
        let busy_arc = Arc::clone(&self.chat_busy);
        if let Ok(mut b) = busy_arc.lock() {
            *b = true;
        }
        thread::spawn(move || {
            let resp = http_request("POST", "/screen-ask", Some("{}"), 60_000)
                .and_then(|b| serde_json::from_str::<serde_json::Value>(&b).ok())
                .and_then(|v| v.get("reply").and_then(|r| r.as_str()).map(|s| s.to_string()))
                .unwrap_or_else(|| "Could not capture screen right now, Sir.".to_string());
            if let Ok(mut r) = reply_arc.lock() {
                *r = Some(("Screen Analysis".to_string(), resp));
            }
            if let Ok(mut b) = busy_arc.lock() {
                *b = false;
            }
        });
    }
}

fn http_request(method: &str, path: &str, body: Option<&str>, timeout_ms: u64) -> Option<String> {
    let mut stream = TcpStream::connect_timeout(
        &"127.0.0.1:18765".parse().ok()?,
        Duration::from_millis(300),
    )
    .ok()?;
    let _ = stream.set_read_timeout(Some(Duration::from_millis(timeout_ms)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(1000)));

    let payload = body.unwrap_or("");
    let req = format!(
        "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{payload}",
        payload.len()
    );
    stream.write_all(req.as_bytes()).ok()?;

    let mut raw = Vec::with_capacity(4096);
    let _ = stream.read_to_end(&mut raw);
    let text = String::from_utf8_lossy(&raw);
    let idx = text.find("\r\n\r\n")?;
    Some(text[idx + 4..].to_string())
}

fn http_get_bytes(path: &str, timeout_ms: u64) -> Option<Vec<u8>> {
    let mut stream = TcpStream::connect_timeout(
        &"127.0.0.1:18765".parse().ok()?,
        Duration::from_millis(300),
    )
    .ok()?;
    let _ = stream.set_read_timeout(Some(Duration::from_millis(timeout_ms)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(1000)));
    let req = format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n");
    stream.write_all(req.as_bytes()).ok()?;

    let mut raw = Vec::with_capacity(16384);
    let _ = stream.read_to_end(&mut raw);
    let sep = b"\r\n\r\n";
    let pos = raw.windows(4).position(|w| w == sep)?;
    let hdr = &raw[..pos];
    if !(hdr.starts_with(b"HTTP/1.1 200") || hdr.starts_with(b"HTTP/1.0 200")) {
        return None;
    }
    Some(raw[pos + 4..].to_vec())
}
