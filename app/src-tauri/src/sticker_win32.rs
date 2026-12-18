//! Win32 windowing helpers for the Windows floating sticker stack.
//!
//! Pure coordinate math and path validation live outside `#[cfg(windows)]` so
//! they compile and can be unit-tested on Linux as well.

use std::path::{Component, PathBuf};

#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct LogicalRect {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct Display {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
    pub work_x: f64,
    pub work_y: f64,
    pub work_width: f64,
    pub work_height: f64,
    pub scale: f64,
    pub primary: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct RegionShape {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
    pub radius: f64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct PhysicalRect {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct PhysicalRegionRect {
    pub left: i32,
    pub top: i32,
    pub right: i32,
    pub bottom: i32,
    pub ellipse: i32,
}

pub(crate) fn display_from_physical(
    pos_x: i32,
    pos_y: i32,
    width: u32,
    height: u32,
    work_x: i32,
    work_y: i32,
    work_width: u32,
    work_height: u32,
    scale: f64,
    primary: bool,
) -> Display {
    let s = if scale.is_finite() && scale > 0.0 { scale } else { 1.0 };
    Display {
        x: pos_x as f64 / s,
        y: pos_y as f64 / s,
        width: width as f64 / s,
        height: height as f64 / s,
        work_x: work_x as f64 / s,
        work_y: work_y as f64 / s,
        work_width: work_width as f64 / s,
        work_height: work_height as f64 / s,
        scale: s,
        primary,
    }
}

fn overlap_area(a: LogicalRect, bx: f64, by: f64, bw: f64, bh: f64) -> f64 {
    let x1 = a.x.max(bx);
    let y1 = a.y.max(by);
    let x2 = (a.x + a.width).min(bx + bw);
    let y2 = (a.y + a.height).min(by + bh);
    if x2 > x1 && y2 > y1 {
        (x2 - x1) * (y2 - y1)
    } else {
        0.0
    }
}

/// Pick the monitor scale that best matches `bounds` in logical global coordinates.
/// Prefers the monitor with the largest overlap with `bounds` (breaking ties in
/// favor of `current_index` so mixed-DPI edge overlaps do not jump monitors).
pub(crate) fn pick_scale_for_bounds(
    displays: &[Display],
    bounds: LogicalRect,
    current_index: Option<usize>,
) -> f64 {
    if displays.is_empty() {
        return 1.0;
    }
    let mut best_idx = current_index.filter(|&i| i < displays.len()).unwrap_or(0);
    let mut best_area = -1.0_f64;

    if let Some(cur) = current_index.filter(|&i| i < displays.len()) {
        let d = displays[cur];
        let area = overlap_area(bounds, d.x, d.y, d.width, d.height);
        if area > 0.0 {
            best_area = area;
            best_idx = cur;
        }
    }

    for (idx, d) in displays.iter().enumerate() {
        let area = overlap_area(bounds, d.x, d.y, d.width, d.height);
        if area > best_area + 0.5 {
            best_area = area;
            best_idx = idx;
        }
    }

    if best_area > 0.0 {
        return displays[best_idx].scale;
    }

    // Fallback when `bounds` lies outside all monitors: closest monitor center.
    let cx = bounds.x + bounds.width * 0.5;
    let cy = bounds.y + bounds.height * 0.5;
    let mut best_dist = f64::INFINITY;
    for (idx, d) in displays.iter().enumerate() {
        let mx = d.x + d.width * 0.5;
        let my = d.y + d.height * 0.5;
        let dist = (cx - mx).powi(2) + (cy - my).powi(2);
        if dist < best_dist {
            best_dist = dist;
            best_idx = idx;
        }
    }
    displays[best_idx].scale
}

/// Clamp `bounds` inside the work area of the best-matching available display
/// (preserving size up to the monitor's work area) after display changes.
pub(crate) fn clamp_bounds_to_displays(displays: &[Display], bounds: LogicalRect) -> LogicalRect {
    if displays.is_empty() {
        return bounds;
    }
    let scale = pick_scale_for_bounds(displays, bounds, None);
    let target = displays
        .iter()
        .find(|d| (d.scale - scale).abs() < 1e-6 && overlap_area(bounds, d.x, d.y, d.width, d.height) > 0.0)
        .or_else(|| displays.iter().find(|d| d.primary))
        .unwrap_or(&displays[0]);
    let w = bounds.width.min(target.work_width).max(1.0);
    let h = bounds.height.min(target.work_height).max(1.0);
    let max_x = (target.work_x + target.work_width - w).max(target.work_x);
    let max_y = (target.work_y + target.work_height - h).max(target.work_y);
    LogicalRect {
        x: bounds.x.clamp(target.work_x, max_x),
        y: bounds.y.clamp(target.work_y, max_y),
        width: w,
        height: h,
    }
}

pub(crate) fn bounds_to_physical(bounds: LogicalRect, scale: f64) -> PhysicalRect {
    let s = if scale.is_finite() && scale > 0.0 { scale } else { 1.0 };
    PhysicalRect {
        x: (bounds.x * s).round() as i32,
        y: (bounds.y * s).round() as i32,
        width: (bounds.width * s).round().max(1.0) as i32,
        height: (bounds.height * s).round().max(1.0) as i32,
    }
}

pub(crate) fn region_shape_to_physical(shape: RegionShape, scale: f64) -> Option<PhysicalRegionRect> {
    if !shape.x.is_finite()
        || !shape.y.is_finite()
        || !shape.width.is_finite()
        || !shape.height.is_finite()
        || shape.width <= 0.0
        || shape.height <= 0.0
    {
        return None;
    }
    let s = if scale.is_finite() && scale > 0.0 { scale } else { 1.0 };
    let left = (shape.x * s).round() as i32;
    let top = (shape.y * s).round() as i32;
    let right = ((shape.x + shape.width) * s).round() as i32;
    let bottom = ((shape.y + shape.height) * s).round() as i32;
    if right <= left || bottom <= top {
        return None;
    }
    let radius = if shape.radius.is_finite() && shape.radius > 0.0 {
        shape.radius
    } else {
        0.0
    };
    let ellipse = (radius * 2.0 * s)
        .round()
        .clamp(0.0, (right - left).min(bottom - top) as f64) as i32;
    Some(PhysicalRegionRect {
        left,
        top,
        right,
        bottom,
        ellipse,
    })
}

pub(crate) fn normalize_explorer_path(raw: &str) -> Result<PathBuf, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed.len() > 4096 || trimmed.chars().any(|c| c.is_control()) {
        return Err("Invalid file path".to_owned());
    }
    if let Some(rest) = trimmed.strip_prefix("/mnt/") {
        let bytes = rest.as_bytes();
        if bytes.len() >= 2 && bytes[0].is_ascii_alphabetic() && bytes[1] == b'/' {
            let drive = (bytes[0] as char).to_ascii_uppercase();
            let tail = rest[2..].trim_start_matches('/').replace('/', "\\");
            let candidate = format!("{drive}:\\{tail}");
            let pb = PathBuf::from(&candidate);
            if pb.components().any(|c| matches!(c, Component::ParentDir)) {
                return Err("Parent traversal not allowed".to_owned());
            }
            return Ok(pb);
        }
    }
    let is_windows_abs = {
        let b = trimmed.as_bytes();
        (b.len() >= 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && (b[2] == b'\\' || b[2] == b'/'))
            || trimmed.starts_with("\\\\")
    };
    if !is_windows_abs {
        return Err("Expected an absolute local path".to_owned());
    }
    let pb = PathBuf::from(trimmed.replace('/', "\\"));
    if pb.components().any(|c| matches!(c, Component::ParentDir)) {
        return Err("Parent traversal not allowed".to_owned());
    }
    Ok(pb)
}

#[cfg(windows)]
mod imp {
    use super::*;
    use std::ffi::c_void;
    use std::process::{Command, Stdio};
    use std::sync::Arc;
    use tauri::{AppHandle, Monitor, WebviewWindow};
    use windows::Win32::Foundation::{GlobalFree, HANDLE, HGLOBAL, HWND, LPARAM, LRESULT, WPARAM};
    use windows::Win32::Graphics::Dwm::{
        DwmSetWindowAttribute, DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE,
        DWMWA_TRANSITIONS_FORCEDISABLED, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND,
    };
    use windows::Win32::Graphics::Gdi::{
        CombineRgn, CreateRoundRectRgn, DeleteObject, GDI_REGION_TYPE, HRGN, RGN_OR, SetWindowRgn,
    };
    use windows::Win32::System::DataExchange::{
        CloseClipboard, EmptyClipboard, OpenClipboard, SetClipboardData,
    };
    use windows::Win32::System::Memory::{GlobalAlloc, GlobalLock, GlobalUnlock, GMEM_MOVEABLE};
    use windows::Win32::UI::Shell::{DefSubclassProc, GetWindowSubclass, RemoveWindowSubclass, SetWindowSubclass};
    use windows::Win32::UI::WindowsAndMessaging::{
        GetWindowLongPtrW, SetWindowLongPtrW, SetWindowPos, ShowWindow, GWL_EXSTYLE, GWL_STYLE,
        HWND_TOPMOST, SPI_SETWORKAREA, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOMOVE,
        SWP_NOOWNERZORDER, SWP_NOSIZE, SWP_SHOWWINDOW, SW_SHOWNOACTIVATE, WM_DISPLAYCHANGE,
        WM_NCDESTROY, WM_SETTINGCHANGE, WS_BORDER, WS_CAPTION, WS_DLGFRAME, WS_EX_APPWINDOW,
        WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_WINDOWEDGE, WS_MAXIMIZEBOX, WS_MINIMIZEBOX,
        WS_POPUP, WS_SYSMENU, WS_THICKFRAME,
    };

    const DISPLAY_SUBCLASS_ID: usize = 0x4F52_5259; // "ORRY"
    const CF_UNICODETEXT_ID: u32 = 13;
    const SPI_SETLOGICALDPIOVERRIDE_RAW: usize = 0x009E;

    fn window_hwnd(window: &WebviewWindow) -> Result<HWND, String> {
        let raw = window.hwnd().map_err(|e| e.to_string())?;
        Ok(HWND(raw.0 as _))
    }

    fn monitor_to_display(m: &Monitor, primary: Option<&Monitor>) -> Display {
        let pos = m.position();
        let size = m.size();
        let work = m.work_area();
        let is_primary = primary.is_some_and(|p| {
            p.position().x == pos.x
                && p.position().y == pos.y
                && p.size().width == size.width
                && p.size().height == size.height
        });
        display_from_physical(
            pos.x,
            pos.y,
            size.width,
            size.height,
            work.position.x,
            work.position.y,
            work.size.width,
            work.size.height,
            m.scale_factor(),
            is_primary,
        )
    }

    fn collect_monitors(window: &WebviewWindow) -> (Vec<Display>, Option<usize>) {
        let primary = window.primary_monitor().ok().flatten();
        let current = window.current_monitor().ok().flatten();
        let list = window.available_monitors().unwrap_or_default();
        let mut current_idx = None;
        let displays: Vec<Display> = list
            .iter()
            .enumerate()
            .map(|(i, m)| {
                if let Some(cur) = current.as_ref() {
                    if cur.position().x == m.position().x
                        && cur.position().y == m.position().y
                        && cur.size().width == m.size().width
                        && cur.size().height == m.size().height
                    {
                        current_idx = Some(i);
                    }
                }
                monitor_to_display(m, primary.as_ref())
            })
            .collect();
        (displays, current_idx)
    }

    pub(crate) fn displays(app: &AppHandle) -> Vec<Display> {
        let primary = app.primary_monitor().ok().flatten();
        let list = app.available_monitors().unwrap_or_default();
        if list.is_empty() {
            return primary
                .as_ref()
                .map(|p| vec![monitor_to_display(p, Some(p))])
                .unwrap_or_default();
        }
        list.iter()
            .map(|m| monitor_to_display(m, primary.as_ref()))
            .collect()
    }

    pub(crate) fn prepare_window(window: &WebviewWindow) -> Result<(), String> {
        let hwnd = window_hwnd(window)?;
        unsafe {
            let style = GetWindowLongPtrW(hwnd, GWL_STYLE);
            let frame_mask = (WS_CAPTION.0
                | WS_THICKFRAME.0
                | WS_SYSMENU.0
                | WS_MINIMIZEBOX.0
                | WS_MAXIMIZEBOX.0
                | WS_BORDER.0
                | WS_DLGFRAME.0) as isize;
            let next_style = (style & !frame_mask) | (WS_POPUP.0 as isize);
            if next_style != style {
                SetWindowLongPtrW(hwnd, GWL_STYLE, next_style);
            }

            let ex_style = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
            let next_ex = (ex_style
                & !((WS_EX_WINDOWEDGE.0 | WS_EX_APPWINDOW.0) as isize))
                | ((WS_EX_NOACTIVATE.0 | WS_EX_TOOLWINDOW.0) as isize);
            if next_ex != ex_style {
                SetWindowLongPtrW(hwnd, GWL_EXSTYLE, next_ex);
            }

            SetWindowPos(
                hwnd,
                Some(HWND_TOPMOST),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_FRAMECHANGED,
            )
            .map_err(|e| format!("SetWindowPos failed: {e}"))?;

            let round_pref = DWMWCP_ROUND.0;
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_WINDOW_CORNER_PREFERENCE,
                &round_pref as *const _ as *const c_void,
                core::mem::size_of_val(&round_pref) as u32,
            );
            let border_none = DWMWA_COLOR_NONE;
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_BORDER_COLOR,
                &border_none as *const _ as *const c_void,
                core::mem::size_of_val(&border_none) as u32,
            );
            let no_transition: i32 = 1;
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_TRANSITIONS_FORCEDISABLED,
                &no_transition as *const _ as *const c_void,
                core::mem::size_of_val(&no_transition) as u32,
            );
        }
        Ok(())
    }

    pub(crate) fn show_noactivate(window: &WebviewWindow) -> Result<(), String> {
        let hwnd = window_hwnd(window)?;
        unsafe {
            let _ = ShowWindow(hwnd, SW_SHOWNOACTIVATE);
            SetWindowPos(
                hwnd,
                Some(HWND_TOPMOST),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_SHOWWINDOW,
            )
            .map_err(|e| format!("SetWindowPos show failed: {e}"))?;
        }
        Ok(())
    }

    fn os_scale_for_window(window: &WebviewWindow) -> f64 {
        let (displays, current_idx) = collect_monitors(window);
        if let Some(d) = current_idx.and_then(|i| displays.get(i)) {
            return d.scale;
        }
        if let Ok(Some(primary)) = window.primary_monitor() {
            return primary.scale_factor();
        }
        window.scale_factor().unwrap_or(1.0)
    }

    pub(crate) fn set_bounds(window: &WebviewWindow, bounds: LogicalRect) -> Result<(), String> {
        let hwnd = window_hwnd(window)?;
        let (displays, current_idx) = collect_monitors(window);
        let scale = if displays.is_empty() {
            window.scale_factor().unwrap_or(1.0)
        } else {
            pick_scale_for_bounds(&displays, bounds, current_idx)
        };
        let phys = bounds_to_physical(bounds, scale);
        unsafe {
            SetWindowPos(
                hwnd,
                Some(HWND_TOPMOST),
                phys.x,
                phys.y,
                phys.width,
                phys.height,
                SWP_NOACTIVATE | SWP_NOOWNERZORDER,
            )
            .map_err(|e| format!("SetWindowPos failed: {e}"))?;

            // Only re-apply if the window moved to a monitor whose OS scale differs
            // from `scale`; avoid `window.scale_factor()` so WebView text scaling
            // (e.g. dpr=2.4 on a 2.0x monitor) never causes double scaling.
            let (after_displays, after_idx) = collect_monitors(window);
            if let Some(after_scale) = after_idx.and_then(|i| after_displays.get(i)).map(|d| d.scale) {
                if after_idx != current_idx && (after_scale - scale).abs() > 0.01 {
                    let phys2 = bounds_to_physical(bounds, after_scale);
                    SetWindowPos(
                        hwnd,
                        Some(HWND_TOPMOST),
                        phys2.x,
                        phys2.y,
                        phys2.width,
                        phys2.height,
                        SWP_NOACTIVATE | SWP_NOOWNERZORDER,
                    )
                    .map_err(|e| format!("SetWindowPos DPI adjust failed: {e}"))?;
                }
            }
        }
        Ok(())
    }

    pub(crate) fn clear_region(window: &WebviewWindow) -> Result<(), String> {
        let hwnd = window_hwnd(window)?;
        unsafe {
            let ok = SetWindowRgn(hwnd, None, true);
            if ok == 0 {
                return Err("SetWindowRgn(None) failed".to_owned());
            }
        }
        Ok(())
    }

    pub(crate) fn set_region(window: &WebviewWindow, rects: &[RegionShape]) -> Result<(), String> {
        let shapes: Vec<RegionShape> = rects.iter().copied().collect();
        let scale = os_scale_for_window(window);
        let phys_rects: Vec<PhysicalRegionRect> = shapes
            .into_iter()
            .filter_map(|r| region_shape_to_physical(r, scale))
            .collect();
        if phys_rects.is_empty() {
            return clear_region(window);
        }

        let hwnd = window_hwnd(window)?;
        unsafe {
            let mut acc: Option<HRGN> = None;
            for r in phys_rects {
                let next = CreateRoundRectRgn(r.left, r.top, r.right, r.bottom, r.ellipse, r.ellipse);
                if next.is_invalid() {
                    if let Some(prev) = acc {
                        let _ = DeleteObject(prev.into());
                    }
                    return Err("CreateRoundRectRgn failed".to_owned());
                }
                match acc {
                    None => acc = Some(next),
                    Some(prev) => {
                        let res = CombineRgn(Some(prev), Some(prev), Some(next), RGN_OR);
                        let _ = DeleteObject(next.into());
                        if res == GDI_REGION_TYPE(0) {
                            let _ = DeleteObject(prev.into());
                            return Err("CombineRgn failed".to_owned());
                        }
                    }
                }
            }
            if let Some(region) = acc {
                let ok = SetWindowRgn(hwnd, Some(region), true);
                if ok == 0 {
                    // OS only takes ownership on success; delete on failure.
                    let _ = DeleteObject(region.into());
                    return Err("SetWindowRgn failed".to_owned());
                }
            }
        }
        Ok(())
    }

    fn apply_noactivate(window: &WebviewWindow, enable: bool) -> Result<(), String> {
        let hwnd = window_hwnd(window)?;
        unsafe {
            let ex_style = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
            let flag = WS_EX_NOACTIVATE.0 as isize;
            let next_style = if enable {
                ex_style | flag
            } else {
                ex_style & !flag
            };
            if next_style != ex_style {
                SetWindowLongPtrW(hwnd, GWL_EXSTYLE, next_style);
            }
            SetWindowPos(
                hwnd,
                Some(HWND_TOPMOST),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_FRAMECHANGED,
            )
            .map_err(|e| format!("SetWindowPos failed: {e}"))?;
        }
        Ok(())
    }

    pub(crate) fn set_reply_focus(window: &WebviewWindow, focused: bool) -> Result<(), String> {
        if focused {
            apply_noactivate(window, false)?;
            window.set_focus().map_err(|e| e.to_string())
        } else {
            apply_noactivate(window, true)
        }
    }

    pub(crate) fn rearm_noactivate(window: &WebviewWindow) -> Result<(), String> {
        apply_noactivate(window, true)
    }

    type DisplayCallback = Arc<dyn Fn() + Send + Sync + 'static>;

    unsafe extern "system" fn display_subclass_proc(
        hwnd: HWND,
        msg: u32,
        wparam: WPARAM,
        lparam: LPARAM,
        uid: usize,
        dw_ref_data: usize,
    ) -> LRESULT {
        if dw_ref_data != 0 {
            if msg == WM_DISPLAYCHANGE
                || (msg == WM_SETTINGCHANGE
                    && (wparam.0 == SPI_SETWORKAREA.0 as usize
                        || wparam.0 == SPI_SETLOGICALDPIOVERRIDE_RAW))
            {
                let ptr = dw_ref_data as *const DisplayCallback;
                let cb = Arc::clone(&*ptr);
                cb();
            } else if msg == WM_NCDESTROY {
                let _ = RemoveWindowSubclass(hwnd, Some(display_subclass_proc), uid);
                drop(Box::from_raw(dw_ref_data as *mut DisplayCallback));
                return DefSubclassProc(hwnd, msg, wparam, lparam);
            }
        }
        DefSubclassProc(hwnd, msg, wparam, lparam)
    }

    pub(crate) fn watch_display_changes(
        window: &WebviewWindow,
        callback: Box<dyn Fn() + Send + Sync + 'static>,
    ) -> Result<(), String> {
        let hwnd = window_hwnd(window)?;
        let shared: DisplayCallback = Arc::from(callback);
        unsafe {
            let mut old_data: usize = 0;
            if GetWindowSubclass(hwnd, Some(display_subclass_proc), DISPLAY_SUBCLASS_ID, Some(&mut old_data)).as_bool() {
                let _ = RemoveWindowSubclass(hwnd, Some(display_subclass_proc), DISPLAY_SUBCLASS_ID);
                if old_data != 0 {
                    drop(Box::from_raw(old_data as *mut DisplayCallback));
                }
            }
            let boxed = Box::into_raw(Box::new(shared));
            if !SetWindowSubclass(
                hwnd,
                Some(display_subclass_proc),
                DISPLAY_SUBCLASS_ID,
                boxed as usize,
            )
            .as_bool()
            {
                drop(Box::from_raw(boxed));
                return Err("SetWindowSubclass failed".to_owned());
            }
        }
        Ok(())
    }

    pub(crate) fn reveal_in_explorer(path: &str) -> Result<(), String> {
        let normalized = normalize_explorer_path(path)?;
        let meta = std::fs::symlink_metadata(&normalized)
            .map_err(|_| "Local file unavailable".to_owned())?;
        if meta.file_type().is_symlink() || !meta.is_file() {
            return Err("Local file unavailable".to_owned());
        }
        let target = normalized.to_string_lossy().into_owned();
        Command::new("explorer.exe")
            .arg(format!("/select,{target}"))
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("Failed to launch Explorer: {e}"))?;
        Ok(())
    }

    pub(crate) fn set_clipboard_text(text: &str) -> Result<(), String> {
        let utf16: Vec<u16> = text.encode_utf16().chain(std::iter::once(0)).collect();
        let byte_len = utf16
            .len()
            .checked_mul(std::mem::size_of::<u16>())
            .ok_or_else(|| "Clipboard text too large".to_owned())?;
        unsafe {
            let hmem: HGLOBAL = GlobalAlloc(GMEM_MOVEABLE, byte_len)
                .map_err(|e| format!("GlobalAlloc failed: {e}"))?;
            let ptr = GlobalLock(hmem);
            if ptr.is_null() {
                let _ = GlobalFree(Some(hmem));
                return Err("GlobalLock failed".to_owned());
            }
            std::ptr::copy_nonoverlapping(utf16.as_ptr(), ptr as *mut u16, utf16.len());
            let _ = GlobalUnlock(hmem);

            if OpenClipboard(None).is_err() {
                let _ = GlobalFree(Some(hmem));
                return Err("OpenClipboard failed".to_owned());
            }
            if EmptyClipboard().is_err() {
                let _ = CloseClipboard();
                let _ = GlobalFree(Some(hmem));
                return Err("EmptyClipboard failed".to_owned());
            }
            if SetClipboardData(CF_UNICODETEXT_ID, Some(HANDLE(hmem.0))).is_err() {
                let _ = CloseClipboard();
                let _ = GlobalFree(Some(hmem));
                return Err("SetClipboardData failed".to_owned());
            }
            let _ = CloseClipboard();
        }
        Ok(())
    }
}

#[cfg(not(windows))]
mod imp {
    use super::*;
    use tauri::{AppHandle, WebviewWindow};

    pub(crate) fn displays(_app: &AppHandle) -> Vec<Display> {
        Vec::new()
    }

    pub(crate) fn prepare_window(_window: &WebviewWindow) -> Result<(), String> {
        Ok(())
    }

    pub(crate) fn show_noactivate(_window: &WebviewWindow) -> Result<(), String> {
        Ok(())
    }

    pub(crate) fn set_bounds(_window: &WebviewWindow, _bounds: LogicalRect) -> Result<(), String> {
        Ok(())
    }

    pub(crate) fn set_region(_window: &WebviewWindow, _rects: &[RegionShape]) -> Result<(), String> {
        Ok(())
    }

    pub(crate) fn clear_region(_window: &WebviewWindow) -> Result<(), String> {
        Ok(())
    }

    pub(crate) fn set_reply_focus(window: &WebviewWindow, focused: bool) -> Result<(), String> {
        if focused {
            window.set_focus().map_err(|e| e.to_string())
        } else {
            Ok(())
        }
    }

    pub(crate) fn rearm_noactivate(_window: &WebviewWindow) -> Result<(), String> {
        Ok(())
    }

    pub(crate) fn watch_display_changes(
        _window: &WebviewWindow,
        _callback: Box<dyn Fn() + Send + Sync + 'static>,
    ) -> Result<(), String> {
        Ok(())
    }

    pub(crate) fn reveal_in_explorer(_path: &str) -> Result<(), String> {
        Err("Explorer is only available on Windows".to_owned())
    }

    pub(crate) fn set_clipboard_text(_text: &str) -> Result<(), String> {
        Err("Win32 clipboard helper is only available on Windows".to_owned())
    }
}

pub(crate) use imp::{
    clear_region, displays, prepare_window, rearm_noactivate, reveal_in_explorer, set_bounds,
    set_clipboard_text, set_region, set_reply_focus, show_noactivate, watch_display_changes,
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mixed_dpi_and_negative_monitor_roundtrip() {
        let primary = display_from_physical(0, 0, 3840, 2160, 0, 0, 3840, 2064, 2.0, true);
        let left = display_from_physical(-1920, 0, 1920, 1080, -1920, 0, 1920, 1040, 1.0, false);
        let right = display_from_physical(3840, 0, 1920, 1080, 3840, 0, 1920, 1040, 1.0, false);
        let list = [primary, left, right];

        // Top-right on 2.0x primary
        let b1 = LogicalRect {
            x: primary.work_x + primary.work_width - 402.0 - 10.0,
            y: primary.work_y + 12.0,
            width: 402.0,
            height: 220.0,
        };
        let s1 = pick_scale_for_bounds(&list, b1, Some(0));
        assert_eq!(s1, 2.0);
        let p1 = bounds_to_physical(b1, s1);
        assert_eq!(p1, PhysicalRect { x: 3840 - 804 - 20, y: 24, width: 804, height: 440 });

        // Top-right on negative-coordinate 1.0x left monitor
        let b2 = LogicalRect {
            x: left.work_x + left.work_width - 402.0 - 10.0,
            y: left.work_y + 12.0,
            width: 402.0,
            height: 180.0,
        };
        let s2 = pick_scale_for_bounds(&list, b2, Some(0));
        assert_eq!(s2, 1.0);
        let p2 = bounds_to_physical(b2, s2);
        assert_eq!(p2, PhysicalRect { x: -412, y: 12, width: 402, height: 180 });
    }

    #[test]
    fn region_conversion_scales_and_filters_empty() {
        let valid = region_shape_to_physical(
            RegionShape { x: 0.0, y: 45.0, width: 402.0, height: 80.0, radius: 15.0 },
            1.5,
        )
        .unwrap();
        assert_eq!(
            valid,
            PhysicalRegionRect {
                left: 0,
                top: 68,
                right: 603,
                bottom: 188,
                ellipse: 45,
            }
        );
        assert!(region_shape_to_physical(
            RegionShape { x: 0.0, y: 0.0, width: 0.0, height: 40.0, radius: 15.0 },
            1.0
        )
        .is_none());
    }

    #[test]
    fn explorer_path_normalization_and_validation() {
        assert_eq!(
            normalize_explorer_path("/mnt/c/Users/sample/report.pdf").unwrap(),
            PathBuf::from("C:\\Users\\sample\\report.pdf")
        );
        assert_eq!(
            normalize_explorer_path("C:/work/notes.md").unwrap(),
            PathBuf::from("C:\\work\\notes.md")
        );
        assert!(normalize_explorer_path("https://example.invalid/a").is_err());
        assert!(normalize_explorer_path("C:\\a\\..\\b").is_err());
        assert!(normalize_explorer_path("relative\\path.txt").is_err());
    }

    #[test]
    fn clamp_bounds_keeps_window_on_screen_after_monitor_unplug() {
        let primary = display_from_physical(0, 0, 1920, 1080, 0, 0, 1920, 1040, 1.0, true);
        let offscreen = LogicalRect { x: 2400.0, y: 1200.0, width: 402.0, height: 300.0 };
        let clamped = clamp_bounds_to_displays(&[primary], offscreen);
        assert_eq!(
            clamped,
            LogicalRect { x: 1518.0, y: 740.0, width: 402.0, height: 300.0 }
        );
    }
}

#[cfg(any(windows, test))]
fn elapsed_seconds(now: u32, last: u32) -> f64 {
    f64::from(now.wrapping_sub(last)) / 1000.0
}

#[test]
fn elapsed_across_tick_wrap() {
    assert_eq!(elapsed_seconds(500, u32::MAX - 499), 1.0);
}

/// Outer None means unavailable desktop, inner None means unknown input time.
#[cfg(windows)]
pub(crate) fn screen_idle() -> Option<Option<f64>> {
    use std::mem::size_of;
    use windows::core::PWSTR;
    use windows::Win32::Foundation::HANDLE;
    use windows::Win32::System::RemoteDesktop::{
        WTSActive, WTSConnectState, WTSFreeMemory, WTSQuerySessionInformationW,
        WTS_CONNECTSTATE_CLASS, WTS_CURRENT_SESSION,
    };
    use windows::Win32::System::StationsAndDesktops::{
        GetThreadDesktop, GetUserObjectInformationW, UOI_IO,
    };
    use windows::Win32::System::SystemInformation::GetTickCount;
    use windows::Win32::System::Threading::GetCurrentThreadId;
    use windows::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};

    unsafe {
        let mut buffer = PWSTR::null();
        let mut bytes = 0;
        WTSQuerySessionInformationW(
            None, WTS_CURRENT_SESSION, WTSConnectState, &mut buffer, &mut bytes,
        ).ok()?;
        if buffer.0.is_null() {
            return None;
        }
        // WTSConnectState returns a binary enum in a WTS-owned allocation.
        let active = bytes as usize == size_of::<WTS_CONNECTSTATE_CLASS>()
            && buffer.0.cast::<WTS_CONNECTSTATE_CLASS>().read_unaligned() == WTSActive;
        WTSFreeMemory(buffer.0.cast());
        if !active {
            return None;
        }

        // The thread desktop is borrowed. During lock or secure prompts it
        // no longer receives input, even if the session is still connected.
        let desktop = GetThreadDesktop(GetCurrentThreadId()).ok()?;
        let mut input = 0i32;
        GetUserObjectInformationW(
            HANDLE(desktop.0), UOI_IO, Some(std::ptr::addr_of_mut!(input).cast()),
            size_of::<i32>() as u32, None,
        ).ok()?;
        if input == 0 {
            return None;
        }
        let mut info = LASTINPUTINFO {
            cbSize: size_of::<LASTINPUTINFO>() as u32,
            ..Default::default()
        };
        Some(GetLastInputInfo(&mut info).as_bool()
            .then(|| elapsed_seconds(GetTickCount(), info.dwTime)))
    }
}
