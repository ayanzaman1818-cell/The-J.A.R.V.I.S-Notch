//! Bundled Apple SF Pro Display rasterizer using lazy pure-Rust `ab_glyph` with glyph caching.
//! Unlike eager-decoding rasterizers, `ab_glyph` parses glyphs on-demand directly from the raw OTF
//! bytes (~2.3 MB per weight), keeping total process Private RAM around ~10 MB instead of ~250 MB.

use std::collections::HashMap;
use std::path::PathBuf;

use ab_glyph::{Font, FontVec, PxScale, ScaleFont};
use tiny_skia::Pixmap;

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub enum Weight {
    Regular,
    SemiBold,
    Bold,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Align {
    Left,
    Center,
    Right,
}

#[derive(Clone)]
struct CachedGlyph {
    width: usize,
    height: usize,
    min_x: i32,
    min_y: i32,
    advance: f32,
    alpha: Vec<u8>,
}

pub struct FontEngine {
    regular: Option<FontVec>,
    semibold: Option<FontVec>,
    bold: Option<FontVec>,
    cache: HashMap<(Weight, u32, char), CachedGlyph>,
}

impl FontEngine {
    pub fn load() -> Self {
        let base = find_fonts_dir();
        let load_f = |name: &str| -> Option<FontVec> {
            let p = base.join(name);
            let bytes = std::fs::read(p).ok()?;
            FontVec::try_from_vec(bytes).ok()
        };
        let regular = load_f("SF-Pro-Display-Regular.otf").or_else(|| load_f("SF-Pro-Text-Regular.otf"));
        let semibold = load_f("SF-Pro-Display-Semibold.otf").or_else(|| load_f("SF-Pro-Text-Semibold.otf"));
        let bold = load_f("SF-Pro-Display-Bold.otf").or_else(|| load_f("SF-Pro-Text-Bold.otf"));
        Self {
            regular,
            semibold,
            bold,
            cache: HashMap::with_capacity(256),
        }
    }

    fn font_for(&self, w: Weight) -> Option<&FontVec> {
        match w {
            Weight::Bold => self.bold.as_ref().or(self.semibold.as_ref()).or(self.regular.as_ref()),
            Weight::SemiBold => self.semibold.as_ref().or(self.bold.as_ref()).or(self.regular.as_ref()),
            Weight::Regular => self.regular.as_ref().or(self.semibold.as_ref()).or(self.bold.as_ref()),
        }
    }

    fn get_glyph(&mut self, w: Weight, px: f32, ch: char) -> Option<CachedGlyph> {
        let key = (w, (px * 2.0).round() as u32, ch);
        if let Some(hit) = self.cache.get(&key) {
            return Some(hit.clone());
        }
        let font = self.font_for(w)?;
        // Scale factor matched visually to SF Pro Display optical sizing
        let scale = PxScale::from(px * 1.18);
        let scaled = font.as_scaled(scale);
        let gid = font.glyph_id(ch);
        let advance = scaled.h_advance(gid);
        let glyph = gid.with_scale_and_position(scale, ab_glyph::point(0.0, 0.0));

        let cached = if let Some(outlined) = font.outline_glyph(glyph) {
            let bounds = outlined.px_bounds();
            let width = (bounds.width().ceil() as i32).max(0) as usize;
            let height = (bounds.height().ceil() as i32).max(0) as usize;
            let mut alpha = vec![0u8; width * height];
            if width > 0 && height > 0 {
                outlined.draw(|x, y, c| {
                    let xi = x as usize;
                    let yi = y as usize;
                    if xi < width && yi < height {
                        alpha[yi * width + xi] = (c.clamp(0.0, 1.0) * 255.0).round() as u8;
                    }
                });
            }
            CachedGlyph {
                width,
                height,
                min_x: bounds.min.x.floor() as i32,
                min_y: bounds.min.y.floor() as i32,
                advance,
                alpha,
            }
        } else {
            CachedGlyph {
                width: 0,
                height: 0,
                min_x: 0,
                min_y: 0,
                advance,
                alpha: Vec::new(),
            }
        };

        if self.cache.len() > 2048 {
            self.cache.clear();
        }
        self.cache.insert(key, cached.clone());
        Some(cached)
    }

    pub fn measure_width(&mut self, text: &str, px: f32, w: Weight) -> f32 {
        let mut total = 0.0f32;
        for ch in text.chars() {
            if let Some(g) = self.get_glyph(w, px, ch) {
                total += g.advance;
            }
        }
        total
    }

    pub fn elide(&mut self, text: &str, max_w: f32, px: f32, w: Weight) -> String {
        if self.measure_width(text, px, w) <= max_w {
            return text.to_string();
        }
        let ell_w = self.measure_width("...", px, w);
        let mut out = String::new();
        let mut acc = 0.0f32;
        for ch in text.chars() {
            let cw = self.get_glyph(w, px, ch).map(|g| g.advance).unwrap_or(0.0);
            if acc + cw + ell_w > max_w {
                break;
            }
            out.push(ch);
            acc += cw;
        }
        out.push_str("...");
        out
    }

    pub fn draw_text(
        &mut self,
        pm: &mut Pixmap,
        text: &str,
        rx: f32,
        ry: f32,
        rw: f32,
        rh: f32,
        px: f32,
        w: Weight,
        align: Align,
        rgba: (u8, u8, u8, u8),
    ) {
        if text.is_empty() || rw <= 1.0 || rh <= 1.0 || rgba.3 == 0 {
            return;
        }
        let s = crate::draw::dpi_scale();
        let rx_p = rx * s;
        let ry_p = ry * s;
        let rw_p = rw * s;
        let rh_p = rh * s;
        let px_p = px * s;

        let tw = self.measure_width(text, px_p, w);
        let mut pen_x = match align {
            Align::Left => rx_p,
            Align::Center => rx_p + (rw_p - tw) * 0.5,
            Align::Right => rx_p + rw_p - tw,
        };
        let baseline_y = ry_p + rh_p * 0.5 + px_p * 0.34;
        let pw = pm.width() as i32;
        let ph = pm.height() as i32;
        let clip_l = rx_p.floor() as i32;
        let clip_r = (rx_p + rw_p).ceil() as i32;
        let clip_t = ry_p.floor() as i32;
        let clip_b = (ry_p + rh_p).ceil() as i32;

        let sr = rgba.0 as f32 / 255.0;
        let sg = rgba.1 as f32 / 255.0;
        let sb = rgba.2 as f32 / 255.0;
        let sa_base = rgba.3 as f32 / 255.0;

        for ch in text.chars() {
            let Some(g) = self.get_glyph(w, px_p, ch) else {
                continue;
            };
            if g.width > 0 && g.height > 0 {
                let gx0 = pen_x.round() as i32 + g.min_x;
                let gy0 = baseline_y.round() as i32 + g.min_y;
                let data = pm.data_mut();
                for gy in 0..g.height {
                    let py = gy0 + gy as i32;
                    if py < 0 || py >= ph || py < clip_t || py >= clip_b {
                        continue;
                    }
                    let row_off = (py as usize) * (pw as usize) * 4;
                    let bm_row = gy * g.width;
                    for gx in 0..g.width {
                        let px_i = gx0 + gx as i32;
                        if px_i < 0 || px_i >= pw || px_i < clip_l || px_i >= clip_r {
                            continue;
                        }
                        let cov = g.alpha[bm_row + gx];
                        if cov == 0 {
                            continue;
                        }
                        let a = (cov as f32 / 255.0) * sa_base;
                        let inv_a = 1.0 - a;
                        let idx = row_off + (px_i as usize) * 4;
                        let dr = data[idx] as f32 / 255.0;
                        let dg = data[idx + 1] as f32 / 255.0;
                        let db = data[idx + 2] as f32 / 255.0;
                        let da = data[idx + 3] as f32 / 255.0;
                        let out_r = (sr * a + dr * inv_a).clamp(0.0, 1.0);
                        let out_g = (sg * a + dg * inv_a).clamp(0.0, 1.0);
                        let out_b = (sb * a + db * inv_a).clamp(0.0, 1.0);
                        let out_a = (a + da * inv_a).clamp(0.0, 1.0);
                        data[idx] = (out_r * 255.0).round() as u8;
                        data[idx + 1] = (out_g * 255.0).round() as u8;
                        data[idx + 2] = (out_b * 255.0).round() as u8;
                        data[idx + 3] = (out_a * 255.0).round() as u8;
                    }
                }
            }
            pen_x += g.advance;
        }
    }

    pub fn draw_wrapped(
        &mut self,
        pm: &mut Pixmap,
        text: &str,
        rx: f32,
        ry: f32,
        rw: f32,
        rh: f32,
        px: f32,
        w: Weight,
        rgba: (u8, u8, u8, u8),
        line_h: f32,
    ) {
        let mut y = ry;
        for para in text.lines() {
            let mut cur = String::new();
            for word in para.split_whitespace() {
                let cand = if cur.is_empty() {
                    word.to_string()
                } else {
                    format!("{cur} {word}")
                };
                if self.measure_width(&cand, px, w) <= rw || cur.is_empty() {
                    cur = cand;
                } else {
                    if y + line_h > ry + rh {
                        return;
                    }
                    self.draw_text(pm, &cur, rx, y, rw, line_h, px, w, Align::Left, rgba);
                    y += line_h;
                    cur = word.to_string();
                }
            }
            if !cur.is_empty() {
                if y + line_h > ry + rh {
                    return;
                }
                self.draw_text(pm, &cur, rx, y, rw, line_h, px, w, Align::Left, rgba);
                y += line_h;
            }
        }
    }
}

fn find_fonts_dir() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        for anc in exe.ancestors().take(6) {
            let cand = anc.join("assets").join("fonts");
            if cand.is_dir() {
                return cand;
            }
        }
    }
    PathBuf::from("assets").join("fonts")
}
