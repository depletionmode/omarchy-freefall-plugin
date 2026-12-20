// Keep Freefall's drawing commands in video coordinates. Only transient labels
// use Pango. Cache the static ink so typing a letter never rerasterizes a pen.
use super::{Color, Ink, Point, Tone, is_reply, pixmap_to_bgra_in_place, points};
use crate::{protocol::Screen, renderer::StatusKind};
use anyhow::{Context as _, Result, ensure};
use cairo::{Context, Format, ImageSurface, LineCap, LineJoin};
use pangocairo::{
    functions::create_layout,
    pango::{FontDescription, Layout, SCALE, WrapMode},
};
use serde_json::Value;
use std::{fs, path::PathBuf, time::Duration};
use tiny_skia::Pixmap;

pub(crate) struct Captions {
    video: (u32, u32),
    background: Option<ImageSurface>,
    theme: Theme,
    typing: Option<Lettering>,
}

impl Captions {
    pub fn new(screen: Screen, size: (u32, u32), density: f64) -> Self {
        let scale = (
            f64::from(size.0) / f64::from(screen.width),
            f64::from(size.1) / f64::from(screen.height),
        );
        Self {
            video: (screen.width, screen.height),
            background: None,
            theme: Theme::load(scale, density),
            typing: None,
        }
    }

    pub fn reset(&mut self) {
        self.background = None;
        self.typing = None;
    }

    pub fn delay(&self) -> Option<Duration> {
        self.typing.as_ref().map(Lettering::delay)
    }

    pub fn tick(&mut self) {
        if self.typing.as_ref().is_some_and(Lettering::expired) {
            self.typing = None;
        }
    }

    fn lettering(
        &self,
        at: Point,
        text: &str,
        size: f64,
        mark: Option<Color>,
    ) -> Result<Lettering> {
        let scratch = ImageSurface::create(Format::ARgb32, 1, 1)?;
        scratch.set_device_scale(self.theme.density, self.theme.density);
        let cr = Context::new(&scratch)?;
        cr.scale(self.theme.scale.0, self.theme.scale.1);
        self.theme.lettering(
            &cr,
            at,
            (f64::from(self.video.0), f64::from(self.video.1)),
            text,
            size,
            mark,
        )
    }

    pub fn status(&mut self, text: &str, kind: StatusKind) -> Result<()> {
        match kind {
            StatusKind::SafetyCheck | StatusKind::SafetyFinished => Ok(()),
            StatusKind::SafetyBlocked => {
                let why = text.strip_prefix("Blocked: ").unwrap_or(text).trim();
                if why.is_empty() || why == "Action blocked" {
                    self.caption("Action blocked", Tone::Error)
                } else {
                    self.caption(&format!("Blocked — {why}"), Tone::Error)
                }
            }
            StatusKind::Message(tone) => self.caption(text, tone),
        }
    }

    fn caption(&mut self, text: &str, tone: Tone) -> Result<()> {
        // A routine label update or empty label must not immediately erase a block.
        if matches!(tone, Tone::Info)
            && self
                .typing
                .as_ref()
                .is_some_and(|l| l.error && !l.expired())
        {
            return Ok(());
        }
        if text.trim().is_empty() {
            if self.typing.as_ref().is_some_and(|l| l.status) {
                self.typing = None;
            }
            return Ok(());
        }
        let mark = match tone {
            Tone::Info => None,
            Tone::Warning => Some(Color::parse("orange")),
            Tone::Error => Some(Color::parse("red")),
        };
        let mut line = self.lettering(
            (f64::from(self.video.0) / 2., 0.),
            &text.chars().take(500).collect::<String>(),
            23.,
            mark,
        )?;
        line.status = true;
        if matches!(tone, Tone::Error) {
            line.error = true;
            line.theme.text = Color(0.43, 0.045, 0.075, 1.);
            line.duration = 0.;
            line.hold = line.hold.max(5.);
        }
        self.typing = Some(line);
        Ok(())
    }

    pub fn apply(&mut self, ink: &mut Ink, cmd: &Value) -> Result<bool> {
        if !is_reply(cmd) {
            self.background = None;
            if cmd["type"].as_str().and_then(|s| s.rsplit('.').next()) == Some("clear") {
                self.reset();
            }
            return ink.apply(cmd);
        }
        let size = cmd["size"].as_f64().unwrap_or(26.);
        ensure!(
            size > 0. && size <= 2. * f64::from(self.video.0.max(self.video.1)),
            "Invalid ink size"
        );
        let path = points(&cmd["points"], ink.positions.get("text1").copied())?;
        let text = cmd["text"].as_str().context("Missing ink text")?;
        let at = if path[0].1 <= 20. {
            (
                cmd["_center"]
                    .as_f64()
                    .unwrap_or(f64::from(self.video.0) / 2.),
                0.,
            )
        } else {
            path[0]
        };
        let mark = Color::parse(cmd["color"].as_str().unwrap_or("primary"));
        self.typing = Some(self.lettering(at, text, size, Some(mark))?);
        ink.positions.insert("text1".into(), *path.last().unwrap());
        Ok(false)
    }

    pub fn frame(
        &mut self,
        ink: &Ink,
        logical: (u32, u32),
        pixels: (i32, i32),
    ) -> Result<ImageSurface> {
        let (w, h) = pixels;
        let scale = (
            f64::from(logical.0) / f64::from(self.video.0),
            f64::from(logical.1) / f64::from(self.video.1),
        );
        let density = f64::from(w) / f64::from(logical.0);
        if self.theme.scale != scale || self.theme.density != density {
            self.theme.scale = scale;
            self.theme.density = density;
            self.background = None;
        }
        if self.background.is_none() && !ink.is_empty() {
            let mut pixmap =
                Pixmap::new(w as u32, h as u32).context("Failed to allocate ink layer")?;
            ink.paint(&mut pixmap, w, h)?;
            pixmap_to_bgra_in_place(&mut pixmap);
            self.background = Some(ImageSurface::create_for_data(
                pixmap.take(),
                Format::ARgb32,
                w,
                h,
                w * 4,
            )?);
        }
        let image = ImageSurface::create(Format::ARgb32, w, h)?;
        let cr = Context::new(&image)?;
        if let Some(background) = &self.background {
            cr.set_source_surface(background, 0., 0.)?;
            cr.paint()?;
        }
        if let Some(label) = &self.typing {
            cr.scale(self.theme.density * scale.0, self.theme.density * scale.1);
            label.paint(&cr)?;
        }
        Ok(image)
    }
}

impl Color {
    fn set(self, cr: &Context) {
        cr.set_source_rgba(self.0, self.1, self.2, self.3);
    }
}

#[derive(Clone, Copy)]
pub(super) struct Theme {
    pub scale: (f64, f64),
    pub density: f64,
    pub motion: bool,
    paper: Color,
    text: Color,
    accent: Color,
}

impl Theme {
    pub fn load(scale: (f64, f64), density: f64) -> Self {
        let file = std::env::var_os("HOME")
            .map(PathBuf::from)
            .and_then(|p| {
                fs::read_to_string(p.join(".local/state/omarchy/current/theme/colors.toml")).ok()
            })
            .unwrap_or_default();
        let mut t = Self::parse(&file, scale);
        t.density = density;
        t.motion = std::env::var_os("HOME")
            .map(PathBuf::from)
            .is_some_and(|p| {
                !p.join(".local/state/omarchy/toggles/hypr/no-animations.lua")
                    .exists()
            });
        t
    }

    fn parse(file: &str, scale: (f64, f64)) -> Self {
        let token = |key: &str, default: &str| {
            let value = file
                .lines()
                .find_map(|line| {
                    let (k, v) = line.split_once('=')?;
                    let v = v.trim().split('"').nth(1)?;
                    (k.trim() == key
                        && v.len() == 7
                        && v.starts_with('#')
                        && v[1..].bytes().all(|c| c.is_ascii_hexdigit()))
                    .then_some(v)
                })
                .unwrap_or(default);
            let Color(r, g, b, _) = Color::parse(value);
            Color(r, g, b, 1.)
        };
        let paper = Color(1., 1., 1., 1.);
        let text = Color(0.045, 0.06, 0.095, 1.);
        let accent = token("accent", "#3561d8");
        Self {
            scale,
            density: 1.,
            motion: true,
            paper,
            text,
            accent,
        }
    }

    pub fn lettering(
        &self,
        cr: &Context,
        at: Point,
        bounds: Point,
        text: &str,
        size: f64,
        mark: Option<Color>,
    ) -> Result<Lettering> {
        ensure!(
            !text.trim().is_empty() && !text.contains('\0') && text.len() <= 64 * 1024,
            "Invalid display text"
        );
        let (sx, sy) = self.scale;
        let (w, h) = (bounds.0 * sx, bounds.1 * sy);
        let px = (size * 1.08).clamp(21., 38.);
        cr.save()?;
        cr.scale(1. / sx, 1. / sy);
        let label = create_layout(cr);
        cr.restore()?;
        label.set_wrap(WrapMode::WordChar);
        label.set_width((w - 32.).clamp(1., 720.) as i32 * SCALE);
        label.set_text(text);
        let mut font = FontDescription::from_string("Adwaita Sans Bold");
        font.set_absolute_size(px * f64::from(SCALE));
        label.set_font_description(Some(&font));
        label.set_spacing(3 * SCALE);
        // Shrink the alignment box too. RTL lines otherwise align to the far
        // edge of the wrap width, outside the fade mask and off their anchor.
        label.set_width(label.pixel_size().0.max(1) * SCALE);
        if at.1 == 0. {
            label.set_alignment(pangocairo::pango::Alignment::Center);
        }
        let (tw, th) = label.pixel_size();
        let fit = ((w - 24.) / tw.max(1) as f64)
            .min((h - 24.) / th.max(1) as f64)
            .clamp(0.01, 1.);
        let x = if at.1 == 0. {
            at.0 * sx - tw as f64 * fit / 2.
        } else {
            at.0 * sx
        };
        let x = x.min(w - tw as f64 * fit - 12.).max(12.);
        let y = (at.1 * sy).max(40.).min(h - th as f64 * fit - 12.).max(12.);
        // Shape once at full width. Clusters preserve ligatures and combining marks.
        let mut iter = label.iter();
        let mut glyphs = vec![];
        loop {
            let (_, rect) = iter.cluster_extents();
            glyphs.push((iter.index(), rect));
            if !iter.next_cluster() {
                break;
            }
        }
        glyphs.sort_by_key(|g| g.0);
        let duration = (glyphs.len() as f64 * 0.021).clamp(0.16, 0.85);
        Ok(Lettering {
            theme: *self,
            at: (x.round(), y.round()),
            fit,
            label,
            glyphs,
            px,
            mark: mark.unwrap_or(self.accent),
            start: std::time::Instant::now(),
            duration: if self.motion { duration } else { 0. },
            status: false,
            error: false,
            hold: (text.split_whitespace().count() as f64 * 0.35)
                .max(text.chars().count() as f64 / 18.)
                .clamp(4., 12.),
        })
    }
}

pub(super) struct Lettering {
    theme: Theme,
    at: Point,
    fit: f64,
    label: Layout,
    glyphs: Vec<(i32, pangocairo::pango::Rectangle)>,
    px: f64,
    mark: Color,
    start: std::time::Instant,
    duration: f64,
    hold: f64,
    status: bool,
    error: bool,
}
impl Lettering {
    fn age(&self) -> f64 {
        self.start.elapsed().as_secs_f64()
    }
    fn fade(&self) -> f64 {
        if self.theme.motion { 0.28 } else { 0. }
    }
    pub fn expired(&self) -> bool {
        self.age() >= self.duration + self.hold + self.fade()
    }
    pub fn delay(&self) -> std::time::Duration {
        let age = self.age();
        if age >= self.duration && age < self.duration + self.hold {
            std::time::Duration::from_secs_f64(self.duration + self.hold - age)
        } else {
            std::time::Duration::from_millis(12)
        }
    }
    pub fn paint(&self, cr: &Context) -> Result<()> {
        let age = self.age();
        let reveal = if self.duration > 0. {
            (age / self.duration).min(1.)
        } else {
            1.
        };
        if age <= self.duration + self.hold {
            return self.draw(cr, reveal);
        }
        if self.expired() {
            return Ok(());
        }
        let alpha = ((self.duration + self.hold + self.fade() - age) / self.fade()).clamp(0., 1.);
        cr.save()?;
        let (w, h) = self.label.pixel_size();
        cr.rectangle(
            (self.at.0 - 60.) / self.theme.scale.0,
            (self.at.1 - 40.) / self.theme.scale.1,
            (w as f64 * self.fit + 120.) / self.theme.scale.0,
            (h as f64 * self.fit + 80.) / self.theme.scale.1,
        );
        cr.clip();
        cr.push_group();
        self.draw(cr, 1.)?;
        cr.pop_group_to_source()?;
        cr.paint_with_alpha(alpha * alpha * (3. - 2. * alpha))?;
        cr.restore()?;
        Ok(())
    }

    // A feathered mask follows each visible line, including the advancing caret.
    fn mist(&self, cr: &Context, count: usize) -> Result<()> {
        let mut rows = std::collections::BTreeMap::<i32, (f64, f64, f64)>::new();
        let unit = f64::from(SCALE);
        for (_, r) in self.glyphs.iter().take(count) {
            let (x, right) = (r.x() as f64 / unit, (r.x() + r.width()) as f64 / unit);
            let row = rows
                .entry(r.y())
                .or_insert((x, right, r.height() as f64 / unit));
            row.0 = row.0.min(x);
            row.1 = row.1.max(right);
        }
        for (line, (left, right, height)) in rows {
            let y = line as f64 / unit;
            let fade = self.px * 1.45;
            let f = self.px * 0.8;
            let across = cairo::LinearGradient::new(left - fade, 0., right + fade, 0.);
            let down = cairo::LinearGradient::new(0., y - f, 0., y + height + f);
            for (d, a) in [
                (0., 0.),
                (0.12, 0.04),
                (0.26, 0.20),
                (0.43, 0.55),
                (0.64, 0.86),
                (0.84, 0.985),
                (1., 1.),
            ] {
                let dx = d * fade / (right - left + 2. * fade);
                let dy = d * f / (height + 2. * f);
                for pos in [dx, 1. - dx] {
                    across.add_color_stop_rgba(pos, 1., 1., 1., a);
                }
                for pos in [dy, 1. - dy] {
                    down.add_color_stop_rgba(pos, 1., 1., 1., a);
                }
            }
            cr.save()?;
            cr.rectangle(
                left - fade,
                y - f,
                right - left + 2. * fade,
                height + 2. * f,
            );
            cr.clip();
            cr.set_source(&across)?;
            cr.mask(&down)?;
            cr.restore()?;
        }
        Ok(())
    }
    pub fn draw(&self, cr: &Context, progress: f64) -> Result<()> {
        let t = self.theme;
        cr.save()?;
        cr.scale(1. / t.scale.0, 1. / t.scale.1);
        cr.translate(self.at.0, self.at.1);
        cr.scale(self.fit, self.fit);
        let count = ((progress * self.glyphs.len() as f64).ceil() as usize).max(1);
        let unit = f64::from(SCALE);
        self.mist(cr, count)?;
        cr.save()?;
        if count < self.glyphs.len() {
            for (_, rect) in &self.glyphs[..count] {
                cr.rectangle(
                    rect.x() as f64 / unit - 1.,
                    rect.y() as f64 / unit - 1.,
                    rect.width() as f64 / unit + 2.,
                    rect.height() as f64 / unit + 2.,
                );
            }
            cr.clip();
        }
        cr.move_to(0., 0.);
        pangocairo::functions::layout_path(cr, &self.label);
        cr.set_line_join(LineJoin::Round);
        // Halo follows the actual glyph contours, with no window behind the letters.
        let Color(r, g, b, _) = t.paper;
        for (width, alpha) in [(0.53, 0.09), (0.39, 0.18), (0.28, 0.46), (0.18, 0.99)] {
            cr.set_source_rgba(r, g, b, alpha);
            cr.set_line_width(self.px * width);
            cr.stroke_preserve()?;
        }
        let gradient = cairo::LinearGradient::new(0., 0., 0., self.px * 1.1);
        let Color(r, g, b, _) = t.text;
        let Color(u, v, w, _) = self.mark;
        gradient.add_color_stop_rgb(
            0.,
            r * 0.73 + u * 0.27,
            g * 0.73 + v * 0.27,
            b * 0.73 + w * 0.27,
        );
        gradient.add_color_stop_rgb(1., r, g, b);
        cr.set_source(&gradient)?;
        cr.fill()?;
        cr.restore()?;
        if count < self.glyphs.len() {
            let pos = self.label.index_to_pos(self.glyphs[count].0);
            let x = pos.x() as f64 / unit;
            let y = pos.y() as f64 / unit;
            cr.move_to(x, y + self.px * 0.19);
            cr.rel_line_to(0., self.px * 0.9);
            cr.set_line_cap(LineCap::Round);
            t.paper.set(cr);
            cr.set_line_width(5.);
            cr.stroke_preserve()?;
            self.mark.set(cr);
            cr.set_line_width(2.7);
            cr.stroke()?;
        }
        cr.restore()?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::time::Duration;

    fn fixture() -> Captions {
        Captions {
            video: (1280, 720),
            background: None,
            typing: None,
            theme: Theme::parse("", (1., 1.)),
        }
    }
    fn message(x: i32, y: i32, text: &str) -> Value {
        json!({"type":"computer.ink","tool":"text1","size":26,"points":[[x,y]],"text":text,"_center":524.0})
    }
    #[test]
    fn general_reply_centers_over_window_and_subject_label_keeps_its_anchor() -> Result<()> {
        let mut ink = fixture();
        let mut base = Ink::new(1280, 720);
        ink.apply(&mut base, &message(0, 0, "Voice control"))?;
        let first = ink.typing.as_ref().unwrap();
        assert!((first.at.0 + first.label.pixel_size().0 as f64 / 2. - 524.).abs() < 1.);
        assert_eq!(first.at.1, 40.);
        ink.apply(&mut base, &message(240, 190, "Near this button"))?;
        let next = ink.typing.as_ref().unwrap();
        assert_eq!(next.at, (240., 190.));
        assert_eq!(next.label.text().as_str(), "Near this button");
        ink.apply(&mut base, &json!({"type":"annotations.clear"}))?;
        assert!(ink.delay().is_none());
        Ok(())
    }
    #[test]
    fn fades_then_releases_text_without_erasing_pointer_ink() -> Result<()> {
        let mut ink = fixture();
        let mut base = Ink::new(1280, 720);
        ink.apply(
            &mut base,
            &json!({"type":"computer.ink","tool":"pen","points":[[50,50],[140,50]]}),
        )?;
        ink.apply(&mut base, &message(0, 0, "שלום café ✦"))?;
        let line = ink.typing.as_mut().unwrap();
        assert_eq!(line.hold, 4.);
        line.start -= Duration::from_secs_f64(line.duration + line.hold + 0.13);
        let img = ImageSurface::create(Format::ARgb32, 1280, 720)?;
        line.paint(&Context::new(&img)?)?;
        let data = img.take_data()?;
        assert!(data.iter().any(|&v| v > 0));
        assert!(data.iter().all(|&v| v < 240));
        line.start -= Duration::from_secs(1);
        ink.tick();
        assert!(ink.typing.is_none() && !base.is_empty());
        Ok(())
    }
    #[test]
    fn blocked_result_is_immediate_and_survives_routine_updates() -> Result<()> {
        let mut ink = fixture();
        let mut base = Ink::new(1280, 720);
        ink.apply(&mut base, &message(0, 0, "Existing reply"))?;
        ink.status("Safety check…", StatusKind::SafetyCheck)?;
        ink.status("", StatusKind::SafetyFinished)?;
        assert_eq!(
            ink.typing.as_ref().unwrap().label.text().as_str(),
            "Existing reply"
        );
        ink.status("Blocked:   Example  ", StatusKind::SafetyBlocked)?;
        ink.caption("", Tone::Info)?;
        ink.caption("Ready", Tone::Info)?;
        let line = ink.typing.as_mut().unwrap();
        assert!(line.error && line.status);
        assert_eq!(line.label.text().as_str(), "Blocked — Example");
        assert_eq!(line.duration, 0.);
        line.start -= Duration::from_secs(6);
        ink.tick();
        assert!(ink.typing.is_none());
        ink.caption("Ready", Tone::Info)?;
        assert_eq!(ink.typing.as_ref().unwrap().label.text().as_str(), "Ready");
        ink.apply(&mut base, &message(0, 0, "Reply"))?;
        ink.caption("", Tone::Info)?;
        assert_eq!(ink.typing.as_ref().unwrap().label.text().as_str(), "Reply");
        Ok(())
    }
    #[test]
    fn fractional_scale_keeps_strokes_after_a_block_and_clears_both_layers() -> Result<()> {
        let mut ink = fixture();
        let mut base = Ink::new(1280, 720);
        ink.theme.density = 1.25;
        let render = |ink: &mut Captions, base: &Ink| ink.frame(base, (1280, 720), (1600, 900));
        render(&mut ink, &base)?;
        ink.apply(
            &mut base,
            &json!({"type":"computer.ink","tool":"pen","color":"blue","points":[[50,50],[140,50]]}),
        )?;
        let initial = render(&mut ink, &base)?.take_data()?;
        let pixel = (62 * 1600 + 100) * 4;
        assert!(initial[pixel] > initial[pixel + 2] && initial[pixel + 3] > 100);
        ink.status("Blocked:   ", StatusKind::SafetyBlocked)?;
        assert_eq!(
            ink.typing.as_ref().unwrap().label.text().as_str(),
            "Action blocked"
        );
        let blocked = render(&mut ink, &base)?.take_data()?;
        assert!(
            blocked
                .chunks_exact(4)
                .any(|p| p[2] > 90 && p[1] < 45 && p[3] > 220)
        );
        ink.typing.as_mut().unwrap().start -= Duration::from_secs(6);
        ink.tick();
        assert_eq!(&*render(&mut ink, &base)?.take_data()?, &*initial);
        ink.apply(&mut base, &json!({"type":"annotations.clear"}))?;
        assert!(
            render(&mut ink, &base)?
                .take_data()?
                .iter()
                .all(|&b| b == 0)
        );
        Ok(())
    }

    #[test]
    fn mist_has_opaque_center_and_feathered_edges() -> Result<()> {
        let mut ink = fixture();
        let mut base = Ink::new(1280, 720);
        ink.apply(&mut base, &message(100, 200, "Hello"))?;
        let img = ImageSurface::create(Format::ARgb32, 1280, 720)?;
        let line = ink.typing.as_ref().unwrap();
        let cr = Context::new(&img)?;
        cr.translate(line.at.0, line.at.1);
        line.mist(&cr, line.glyphs.len())?;
        drop(cr);
        let data = img.take_data()?;
        let alpha = |x: usize| data[(215 * 1280 + x) * 4 + 3];
        assert_eq!(alpha(40), 0);
        assert!(alpha(70) > 0 && alpha(70) < alpha(85));
        assert_eq!(alpha(115), 255);
        Ok(())
    }
}
