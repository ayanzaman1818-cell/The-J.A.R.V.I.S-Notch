//! Hand-drawn `tiny-skia` vector graphics primitives for the native Rust Dynamic Island Notch.
//! Zero Windows emojis, pure `#07080b` borderless silhouette, zero outer blue glow.

use std::f32::consts::PI;

use tiny_skia::{
    Color, FillRule, LineCap, Paint, Path, PathBuilder, Pixmap, Stroke, Transform,
};

pub fn rounded_rect_path(x: f32, y: f32, w: f32, h: f32, r: f32) -> Option<Path> {
    if w <= 0.5 || h <= 0.5 {
        return None;
    }
    let r = r.min(w * 0.5).min(h * 0.5).max(0.0);
    let mut pb = PathBuilder::new();
    pb.move_to(x + r, y);
    pb.line_to(x + w - r, y);
    pb.quad_to(x + w, y, x + w, y + r);
    pb.line_to(x + w, y + h - r);
    pb.quad_to(x + w, y + h, x + w - r, y + h);
    pb.line_to(x + r, y + h);
    pb.quad_to(x, y + h, x, y + h - r);
    pb.line_to(x, y + r);
    pb.quad_to(x, y, x + r, y);
    pb.close();
    pb.finish()
}

pub fn fill_rounded_rect(pm: &mut Pixmap, x: f32, y: f32, w: f32, h: f32, r: f32, rgba: (u8, u8, u8, u8)) {
    if let Some(p) = rounded_rect_path(x, y, w, h, r) {
        let mut paint = Paint::default();
        paint.set_color_rgba8(rgba.0, rgba.1, rgba.2, rgba.3);
        paint.anti_alias = true;
        pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
    }
}

pub fn fill_circle(pm: &mut Pixmap, cx: f32, cy: f32, r: f32, rgba: (u8, u8, u8, u8)) {
    if r <= 0.2 {
        return;
    }
    if let Some(p) = PathBuilder::from_circle(cx, cy, r) {
        let mut paint = Paint::default();
        paint.set_color_rgba8(rgba.0, rgba.1, rgba.2, rgba.3);
        paint.anti_alias = true;
        pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
    }
}

pub fn stroke_circle(pm: &mut Pixmap, cx: f32, cy: f32, r: f32, width: f32, rgba: (u8, u8, u8, u8)) {
    if let Some(p) = PathBuilder::from_circle(cx, cy, r) {
        let mut paint = Paint::default();
        paint.set_color_rgba8(rgba.0, rgba.1, rgba.2, rgba.3);
        paint.anti_alias = true;
        let stroke = Stroke {
            width,
            line_cap: LineCap::Round,
            ..Default::default()
        };
        pm.stroke_path(&p, &paint, &stroke, Transform::identity(), None);
    }
}

pub fn draw_line(pm: &mut Pixmap, x0: f32, y0: f32, x1: f32, y1: f32, width: f32, rgba: (u8, u8, u8, u8)) {
    let mut pb = PathBuilder::new();
    pb.move_to(x0, y0);
    pb.line_to(x1, y1);
    if let Some(p) = pb.finish() {
        let mut paint = Paint::default();
        paint.set_color_rgba8(rgba.0, rgba.1, rgba.2, rgba.3);
        paint.anti_alias = true;
        let stroke = Stroke {
            width,
            line_cap: LineCap::Round,
            ..Default::default()
        };
        pm.stroke_path(&p, &paint, &stroke, Transform::identity(), None);
    }
}

/// Draw Dynamic Island pitch-black `#07080b` borderless silhouette with curved concave top ears.
pub fn draw_notch_silhouette(pm: &mut Pixmap, cx: f32, nw: f32, nh: f32) {
    let left = cx - nw * 0.5;
    let right = cx + nw * 0.5;
    let ear = if nh > 30.0 { 16.0 } else { (nh * 0.55).max(3.5) };
    let bot_r = if nh > 60.0 { 26.0 } else { (nh * 0.58).max(3.0).min(18.0) };

    let mut pb = PathBuilder::new();
    pb.move_to(left - ear, 0.0);
    pb.quad_to(left, 0.0, left, ear);
    pb.line_to(left, ear.max(nh - bot_r));
    pb.quad_to(left, nh, left + bot_r, nh);
    pb.line_to(right - bot_r, nh);
    pb.quad_to(right, nh, right, ear.max(nh - bot_r));
    pb.line_to(right, ear);
    pb.quad_to(right, 0.0, right + ear, 0.0);
    pb.close();

    if let Some(p) = pb.finish() {
        let mut paint = Paint::default();
        paint.set_color_rgba8(7, 8, 11, 255);
        paint.anti_alias = true;
        pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
    }
}

/// Anti-clockwise 1:1 synced orange timer dial (hand locked directly to arc tip).
pub fn draw_timer_icon(pm: &mut Pixmap, cx: f32, cy: f32, r: f32, frac: f32) {
    let f = frac.clamp(0.0, 1.0);
    let bc_y = cy + 0.8;
    stroke_circle(pm, cx, bc_y, r, 1.5, (255, 159, 10, 72));
    // Crown notch
    draw_line(pm, cx - r * 0.36, bc_y - r - 1.8, cx + r * 0.36, bc_y - r - 1.8, 1.5, (255, 159, 10, 255));
    // Countdown arc sweeping from 12 o'clock clockwise by f*2*PI (empties anti-clockwise as f -> 0)
    if f > 0.01 {
        let steps = ((f * 36.0).ceil() as usize).max(3);
        let mut pb = PathBuilder::new();
        for i in 0..=steps {
            let a = -PI * 0.5 + 2.0 * PI * f * (i as f32 / steps as f32);
            let px = cx + a.cos() * r;
            let py = bc_y + a.sin() * r;
            if i == 0 {
                pb.move_to(px, py);
            } else {
                pb.line_to(px, py);
            }
        }
        if let Some(p) = pb.finish() {
            let mut paint = Paint::default();
            paint.set_color_rgba8(255, 159, 10, 255);
            paint.anti_alias = true;
            let stroke = Stroke {
                width: 1.75,
                line_cap: LineCap::Round,
                ..Default::default()
            };
            pm.stroke_path(&p, &paint, &stroke, Transform::identity(), None);
        }
    }
    // Hand locked 1:1 to exact tip of arc
    let ang = -PI * 0.5 + 2.0 * PI * f;
    draw_line(pm, cx, bc_y, cx + ang.cos() * r * 0.66, bc_y + ang.sin() * r * 0.66, 1.5, (255, 159, 10, 255));
    fill_circle(pm, cx, bc_y, 1.3, (255, 159, 10, 255));
}

/// 6-bar glowing visualizer (used for both Music Notch and Dual-Voice Green/Orange Call Notch).
pub fn draw_6bar_visualizer(
    pm: &mut Pixmap,
    start_x: f32,
    cy: f32,
    max_h: f32,
    bars: &[f32; 6],
    colors: &[(u8, u8, u8); 6],
) {
    let bar_w = 2.6f32;
    let gap = 2.1f32;
    for i in 0..6 {
        let bx = start_x + i as f32 * (bar_w + gap);
        let bh = (bars[i] * max_h).clamp(2.2, max_h);
        let by = cy - bh * 0.5;
        let c = colors[i];
        fill_rounded_rect(pm, bx - 1.0, by - 1.0, bar_w + 2.0, bh + 2.0, 1.9, (c.0, c.1, c.2, 82));
        fill_rounded_rect(pm, bx, by, bar_w, bh, 1.3, (c.0, c.1, c.2, 255));
    }
}

/// Apple-style vector phone handset icon.
pub fn draw_phone_icon(pm: &mut Pixmap, cx: f32, cy: f32, rgba: (u8, u8, u8, u8)) {
    let mut pb = PathBuilder::new();
    pb.move_to(cx - 4.4, cy - 2.6);
    pb.cubic_to(cx - 4.8, cy - 3.6, cx - 3.6, cy - 4.8, cx - 2.4, cy - 4.4);
    pb.line_to(cx - 1.1, cy - 3.1);
    pb.cubic_to(cx - 0.7, cy - 2.7, cx - 0.8, cy - 2.0, cx - 1.3, cy - 1.6);
    pb.cubic_to(cx - 0.6, cy - 0.4, cx + 0.4, cy + 0.6, cx + 1.6, cy + 1.3);
    pb.cubic_to(cx + 2.0, cy + 0.8, cx + 2.7, cy + 0.7, cx + 3.1, cy + 1.1);
    pb.line_to(cx + 4.4, cy + 2.4);
    pb.cubic_to(cx + 4.8, cy + 3.6, cx + 3.6, cy + 4.8, cx + 2.6, cy + 4.4);
    pb.cubic_to(cx - 1.0, cy + 3.3, cx - 3.3, cy + 1.0, cx - 4.4, cy - 2.6);
    pb.close();
    if let Some(p) = pb.finish() {
        let mut paint = Paint::default();
        paint.set_color_rgba8(rgba.0, rgba.1, rgba.2, rgba.3);
        paint.anti_alias = true;
        pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
    }
}

/// Draw crisp vector Play, Pause, Prev, Next, or X glyph centered at (cx, cy).
pub fn draw_media_glyph(pm: &mut Pixmap, kind: &str, cx: f32, cy: f32, rgba: (u8, u8, u8, u8)) {
    let mut paint = Paint::default();
    paint.set_color_rgba8(rgba.0, rgba.1, rgba.2, rgba.3);
    paint.anti_alias = true;

    match kind {
        "play" => {
            let mut pb = PathBuilder::new();
            pb.move_to(cx - 3.2, cy - 4.8);
            pb.line_to(cx - 3.2, cy + 4.8);
            pb.line_to(cx + 5.2, cy);
            pb.close();
            if let Some(p) = pb.finish() {
                pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
            }
        }
        "pause" => {
            fill_rounded_rect(pm, cx - 3.6, cy - 4.4, 2.5, 8.8, 1.0, rgba);
            fill_rounded_rect(pm, cx + 1.1, cy - 4.4, 2.5, 8.8, 1.0, rgba);
        }
        "prev" => {
            fill_rounded_rect(pm, cx - 5.0, cy - 3.8, 1.7, 7.6, 0.8, rgba);
            let mut pb = PathBuilder::new();
            pb.move_to(cx + 4.2, cy - 4.0);
            pb.line_to(cx + 4.2, cy + 4.0);
            pb.line_to(cx - 2.4, cy);
            pb.close();
            if let Some(p) = pb.finish() {
                pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
            }
        }
        "next" => {
            fill_rounded_rect(pm, cx + 3.3, cy - 3.8, 1.7, 7.6, 0.8, rgba);
            let mut pb = PathBuilder::new();
            pb.move_to(cx - 4.2, cy - 4.0);
            pb.line_to(cx - 4.2, cy + 4.0);
            pb.line_to(cx + 2.4, cy);
            pb.close();
            if let Some(p) = pb.finish() {
                pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
            }
        }
        "x" => {
            draw_line(pm, cx - 3.6, cy - 3.6, cx + 3.6, cy + 3.6, 1.7, rgba);
            draw_line(pm, cx + 3.6, cy - 3.6, cx - 3.6, cy + 3.6, 1.7, rgba);
        }
        "bt" => {
            let mut pb = PathBuilder::new();
            pb.move_to(cx - 2.6, cy - 2.4);
            pb.line_to(cx + 2.6, cy + 2.4);
            pb.line_to(cx, cy + 4.8);
            pb.line_to(cx, cy - 4.8);
            pb.line_to(cx + 2.6, cy - 2.4);
            pb.line_to(cx - 2.6, cy + 2.4);
            if let Some(p) = pb.finish() {
                let stroke = Stroke {
                    width: 1.5,
                    line_cap: LineCap::Round,
                    ..Default::default()
                };
                pm.stroke_path(&p, &paint, &stroke, Transform::identity(), None);
            }
        }
        _ => {}
    }
}

pub fn draw_weather_icon(pm: &mut Pixmap, cond: &str, ix: f32, cy: f32) {
    match cond {
        "clear_day" => {
            let c = (251, 191, 36, 255);
            fill_circle(pm, ix, cy, 3.0, c);
            for k in 0..8 {
                let a = k as f32 * (PI * 0.25);
                draw_line(pm, ix + a.cos() * 4.4, cy + a.sin() * 4.4, ix + a.cos() * 5.9, cy + a.sin() * 5.9, 1.2, c);
            }
        }
        "clear_night" => {
            fill_circle(pm, ix, cy, 4.4, (147, 197, 253, 255));
            fill_circle(pm, ix + 2.2, cy - 1.3, 3.6, (21, 28, 39, 255));
        }
        _ => {
            let c = (203, 213, 225, 255);
            fill_circle(pm, ix - 2.4, cy + 0.5, 2.8, c);
            fill_circle(pm, ix + 1.8, cy + 0.7, 2.5, c);
            fill_circle(pm, ix - 0.2, cy - 1.3, 3.1, c);
            if cond == "rain" {
                for dx in [-2.0f32, 0.4, 2.8] {
                    draw_line(pm, ix + dx, cy + 3.8, ix + dx - 0.8, cy + 6.0, 1.2, (56, 189, 248, 255));
                }
            }
        }
    }
}

pub fn clear_transparent(pm: &mut Pixmap) {
    pm.fill(Color::TRANSPARENT);
}
