"""Small native Tk views. One draw item per surface, one native label per text.
Keep CustomTkinter for its DPI-aware top-level, image, selector and slider controls.
"""

import ctypes
import sys
from contextlib import contextmanager
import tkinter as tk
from tkinter import font as tkfont
from tkinter import StringVar as StringVar
from customtkinter import (
    CTk as CTk,
    CTkToplevel as CTkToplevel,
    CTkSlider as CTkSlider,
    CTkOptionMenu as CTkOptionMenu,
    CTkImage as CTkImage,
    CTkSegmentedButton as CTkSegmentedButton,
    set_appearance_mode as set_appearance_mode,
)
from desktop_app import theme as T


def _scale(master):
    return master.winfo_toplevel()._get_window_scaling()


def _font(master, value):
    if not isinstance(value, tuple):
        return value
    family, px, *style = value
    root = master._root()
    if not hasattr(root, "_fast_fonts"):
        root._fast_fonts = {}
    key = family, -round(abs(px) * _scale(master)), *style
    if key not in root._fast_fonts:
        root._fast_fonts[key] = tkfont.Font(root=root, font=key)
    return root._fast_fonts[key]


def _parent_color(master):
    if hasattr(master, "surface_color"):
        return master.surface_color
    try:
        value = master.cget("bg")
        if isinstance(value, (list, tuple)):
            value = value[0]
        return value
    except (tk.TclError, ValueError):
        return T.BG_BASE


def _corners(w, h, r, thin):
    x, y = thin, thin
    w, h = max(x, w - 1 - thin), max(y, h - 1 - thin)
    r = max(0, min(r, (w - x) / 2, (h - y) / 2))
    # Tk smooths each control point; a doubled vertex makes a hard corner.
    return (x+r,y, w-r,y, w,y, w,y+r, w,h-r, w,h, w-r,h,
            x+r,h, x,h, x,h-r, x,y+r, x,y)


class CTkFrame(tk.Canvas):
    """Tk canvas is also a geometry master; no separate bitmap canvas or nested label frame."""

    def __init__(
        self,
        master,
        *,
        fg_color="transparent",
        corner_radius=0,
        border_color=None,
        border_width=0,
        width=1,
        height=1,
        **kw,
    ):
        self.scale = _scale(master)
        self._transparent = fg_color == "transparent"
        self._outside = _parent_color(master)
        self.surface_color = self._outside if self._transparent else fg_color
        self._border = border_color or self.surface_color
        self._thickness = border_width
        self._radius = corner_radius
        self._panel = None
        super().__init__(
            master,
            bg=self._outside if corner_radius else self.surface_color,
            highlightthickness=0,
            bd=0,
            width=max(1, round(width * self.scale)),
            height=max(1, round(height * self.scale)),
            **kw,
        )
        if corner_radius or border_width:
            self._panel = self.create_polygon(
                0,
                0,
                1,
                1,
                0,
                1,
                fill=self.surface_color,
                outline=self._border if border_width else "",
                width=border_width,
                smooth=True,
                splinesteps=8,
            )
            self.bind("<Configure>", self._sized, add="+")
        self._size = (0, 0)

    def _sized(self, event):
        if self._size != (event.width, event.height):
            self._size = event.width, event.height
            self._redraw_geometry()

    def _redraw_geometry(self):
        if self._panel:
            self.coords(self._panel, *_corners(*self._size, self._radius * self.scale, self._thickness / 2))

    def _get_widget_scaling(self):
        return self.scale

    def _inherit(self, color):
        self._outside = color
        if self._transparent:
            self.configure(fg_color=color)
        elif self._radius:
            tk.Canvas.configure(self, bg=color)

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        color = kw.pop("fg_color", self.surface_color)
        border = kw.pop("border_color", self._border)
        width = kw.pop("border_width", self._thickness)
        if color == "transparent":
            color = self._outside
        if color != self.surface_color:
            self.surface_color = color
            if self._panel:
                self.itemconfigure(self._panel, fill=color)
            if not self._radius:
                kw["bg"] = color
            for child in self.children.values():
                if hasattr(child, "_inherit"):
                    child._inherit(color)
        if border != self._border or width != self._thickness:
            self._border, self._thickness = border, width
            if self._panel:
                self.itemconfigure(self._panel, width=width, outline=border if width else "")
                self._redraw_geometry()
        if kw:
            return super().configure(**kw)

    config = configure

    def cget(self, key):
        if key == "fg_color":
            return self.surface_color
        if key == "border_color":
            return self._border
        if key == "border_width":
            return self._thickness
        return super().cget(key)

    lift = tk.Misc.lift
    lower = tk.Misc.lower


class CTkLabel(tk.Label):
    def __init__(
        self,
        master,
        *,
        text="",
        font=T.FONT_SMALL,
        fg_color="transparent",
        text_color=T.TEXT_PRIMARY,
        width=0,
        height=28,
        corner_radius=0,
        image=None,
        **kw,
    ):
        self.scale = _scale(master)
        self._transparent = fg_color == "transparent"
        background = _parent_color(master) if self._transparent else fg_color
        self._image_obj = image
        self._wrap = kw.get("wraplength", 0)
        if self._wrap:
            kw["wraplength"] = round(self._wrap * self.scale)
        f = _font(master, font)
        if image:
            kw["image"] = image.create_scaled_photo_image(self.scale, "light")
        elif width:
            root = master._root()
            if not hasattr(root, "_pixel"):
                root._pixel = tk.PhotoImage(master=root, width=1, height=1)
            kw.update(
                image=root._pixel,
                compound="center",
                width=round(width * self.scale),
                height=round(height * self.scale),
            )
        else:
            line = f.metrics("linespace") if hasattr(f, "metrics") else 20
            kw.setdefault("pady", max(0, round((height * self.scale - line) / 2)))
        kw.setdefault("padx", 0)
        super().__init__(
            master, text=text, font=f, bg=background, fg=text_color, bd=0, highlightthickness=0, **kw
        )
        if image:
            image.add_configure_callback(self._redraw_image)

    def _redraw_image(self):
        self.configure(image=self._image_obj.create_scaled_photo_image(self.scale, "light"))

    def destroy(self):
        if self._image_obj:
            self._image_obj.remove_configure_callback(self._redraw_image)
        super().destroy()

    def _inherit(self, color):
        if self._transparent:
            self.configure(bg=color)

    def _get_widget_scaling(self):
        return self.scale

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        if "fg_color" in kw:
            fg = kw.pop("fg_color")
            self._transparent = fg == "transparent"
            kw["bg"] = _parent_color(self.master) if self._transparent else fg
        if "text_color" in kw:
            kw["fg"] = kw.pop("text_color")
        if "font" in kw:
            kw["font"] = _font(self, kw["font"])
        if "wraplength" in kw:
            self._wrap = kw["wraplength"]
            kw["wraplength"] = round(self.scale * self._wrap)
        return super().configure(**kw)

    config = configure

    def cget(self, key):
        if key == "wraplength":
            return self._wrap
        return super().cget({"text_color": "fg", "fg_color": "bg"}.get(key, key))


class CTkButton(CTkFrame):
    def __init__(
        self,
        master,
        *,
        text,
        command,
        font=T.FONT_SMALL,
        anchor="center",
        text_color=T.TEXT_PRIMARY,
        hover_color=T.BG_HOVER,
        width=140,
        height=44,
        **kw,
    ):
        self._label = text
        self._fn = command
        self._state = "normal"
        self._ink = text_color
        self._disabled = "#85858A"
        self._hover = hover_color
        self._anchor = anchor
        self._over = False
        f = _font(master, font)
        desired = max(round(width * _scale(master)), f.measure(text) + 16)
        super().__init__(master, width=desired / _scale(master), height=height, cursor="hand2", **kw)
        self._line = self.create_text(0, 0, font=f, text=text, anchor=anchor, fill=text_color)
        # Borderless square buttons have no polygon, but their text still needs layout.
        if not self._panel:
            self.bind("<Configure>", self._sized, add="+")
        self.bind("<Enter>", lambda e: self._paint(True))
        self.bind("<Leave>", lambda e: self._paint(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self._armed = False

    def _press(self, e):
        if self._state != "disabled":
            self._armed = True
            self._paint(True)

    def _release(self, e):
        armed, self._armed = self._armed, False
        if armed:self._paint(self._over)
        if armed and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.focus_set()
            self.invoke()

    def _paint(self, hover):
        self._over = hover
        face = self._hover if hover and self._state == "normal" else self.surface_color
        if self._panel:
            self.itemconfigure(self._panel, fill=face)
        else:
            tk.Canvas.configure(self, bg=face)

    def _sized(self, event):
        super()._sized(event)
        self.coords(self._line, 12 if self._anchor == "w" else event.width / 2, event.height / 2)

    def invoke(self):
        if self._state == "normal" and self._fn:
            return self._fn()

    def cget(self, key):
        if key == "state":
            return self._state
        if key == "text":
            return self._label
        return super().cget(key)

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        if "text" in kw:
            self._label = kw.pop("text")
            self.itemconfigure(self._line, text=self._label)
        if "command" in kw:
            self._fn = kw.pop("command")
        if "state" in kw or "text_color" in kw or "text_color_disabled" in kw:
            self._ink = kw.pop("text_color", self._ink)
            self._disabled = kw.pop("text_color_disabled", self._disabled)
            self._state = kw.pop("state", self._state)
            kw["cursor"] = "hand2" if self._state == "normal" else "arrow"
            self.itemconfigure(self._line, fill=self._ink if self._state == "normal" else self._disabled)
        super().configure(**kw)
        self._paint(self._over)

    config = configure


class CTkEntry(tk.Frame):
    def __init__(
        self,
        master,
        *,
        width=140,
        height=36,
        fg_color=T.BG_INPUT,
        text_color=T.TEXT_PRIMARY,
        font=T.FONT_BODY,
        placeholder_text="",
        placeholder_text_color=T.TEXT_MUTED,
        corner_radius=0,
        border_width=1,
        border_color=T.BORDER_DEFAULT,
        textvariable=None,
        **kw,
    ):
        scale = _scale(master)
        super().__init__(
            master,
            width=round(width * scale),
            height=round(height * scale),
            bg=fg_color,
            highlightthickness=border_width,
            highlightbackground=border_color,
        )
        self.pack_propagate(False)
        self._value = textvariable or tk.StringVar(self)
        self._entry = tk.Entry(
            self,
            textvariable=self._value,
            bg=fg_color,
            fg=text_color,
            insertbackground=text_color,
            bd=0,
            relief="flat",
            font=_font(self, font),
            highlightthickness=0,
            **kw,
        )
        self._entry.pack(fill="both", expand=True, padx=8, pady=2)
        self._entry.bind(
            "<FocusIn>", lambda e: tk.Frame.configure(self, highlightbackground="#7DE3E0"), add="+"
        )
        self._entry.bind(
            "<FocusOut>", lambda e: tk.Frame.configure(self, highlightbackground=border_color), add="+"
        )
        self._hint = None
        if placeholder_text:
            self._hint = tk.Label(
                self,
                text=placeholder_text,
                bg=fg_color,
                fg=placeholder_text_color,
                font=_font(self, T.FONT_CAPTION),
                anchor="w",
                bd=0,
            )
            self._hint.bind("<Button-1>", lambda e: self._entry.focus_set())
            self._entry.bind("<FocusIn>", lambda e: self._hint.place_forget(), add="+")
            self._entry.bind("<FocusOut>", self._refresh, add="+")
            self._trace = self._value.trace_add("write", self._refresh)
            self._refresh()

    def destroy(self):
        if self._hint is not None:
            self._value.trace_remove("write", self._trace)
        self._value = None
        super().destroy()

    def _refresh(self, *_):
        if self._value.get() or self.focus_get() == self._entry:
            self._hint.place_forget()
        else:
            self._hint.place(x=8, rely=0.5, anchor="w", relwidth=0.94)

    def get(self):
        return self._entry.get()

    def insert(self, *args):
        return self._entry.insert(*args)

    def delete(self, *args):
        return self._entry.delete(*args)

    def focus_set(self):
        self._entry.focus_set()

    def bind(self, *a, **kw):
        return self._entry.bind(*a, **kw)

    def configure(self, **kw):
        if "textvariable" in kw and kw["textvariable"] is not self._value:
            if self._hint is not None and self._value is not None:
                self._value.trace_remove("write", self._trace)
            self._value = kw["textvariable"]
            if self._hint is not None and self._value is not None:
                self._trace = self._value.trace_add("write", self._refresh)
        self._entry.configure(**kw)
        if "textvariable" in kw and self._hint is not None:
            self._refresh()


class CTkTextbox(tk.Frame):
    def __init__(
        self,
        master,
        *,
        height=100,
        width=200,
        font=T.FONT_BODY,
        fg_color=T.BG_INPUT,
        text_color=T.TEXT_PRIMARY,
        border_width=1,
        border_color=T.BORDER_DEFAULT,
        corner_radius=0,
        scrollbar_button_color=None,
        scrollbar_button_hover_color=None,
        **kw,
    ):
        scale = _scale(master)
        super().__init__(
            master,
            bg=fg_color,
            width=round(width * scale),
            height=round(height * scale),
            highlightthickness=border_width,
            highlightbackground=border_color,
        )
        self.pack_propagate(False)
        self._textbox = tk.Text(
            self,
            wrap="char",
            font=_font(self, font),
            fg=text_color,
            insertbackground=text_color,
            bg=fg_color,
            width=1,
            height=1,
            bd=0,
            highlightthickness=0,
            padx=9,
            pady=7,
            undo=True,
            **kw,
        )
        self._bar = tk.Scrollbar(
            self, orient="vertical", width=10, command=self._textbox.yview, takefocus=False
        )
        self._textbox.configure(yscrollcommand=self._scroll)
        self._textbox.pack(side="left", fill="both", expand=True)
        self._textbox.bind("<FocusIn>", lambda e: tk.Frame.configure(self, highlightbackground="#7DE3E0"))
        self._textbox.bind("<FocusOut>", lambda e: tk.Frame.configure(self, highlightbackground=border_color))
        self._shown = False

    def _scroll(self, a, b):
        self._bar.set(a, b)
        if not self._shown and float(b) - float(a) < 0.999:
            self._shown = True
            self._bar.pack(side="right", fill="y", before=self._textbox)
        elif self._shown and float(b) - float(a) >= 0.999:
            self._shown = False
            self._bar.pack_forget()

    def get(self, *a):
        return self._textbox.get(*a)

    def insert(self, *a):
        return self._textbox.insert(*a)

    def delete(self, *a):
        return self._textbox.delete(*a)

    def see(self, *a):
        self._textbox.see(*a)

    def focus_set(self):
        self._textbox.focus_set()

    def configure(self, **kw):
        if "font" in kw:
            kw["font"] = _font(self, kw["font"])
        self._textbox.configure(**kw)


class CTkScrollableFrame(tk.Frame):
    """Single content window. Tk drives one layout pass, never flushes inside a scrollbar callback."""

    def __init__(
        self,
        master,
        *,
        fg_color="transparent",
        height=200,
        width=200,
        corner_radius=0,
        scrollbar_fg_color=None,
        scrollbar_button_color=None,
        scrollbar_button_hover_color=None,
        **kw,
    ):
        bg = _parent_color(master) if fg_color == "transparent" else fg_color
        self.surface_color = bg
        self._shell = tk.Frame(master, bg=bg, bd=0)
        canvas = self._parent_canvas = tk.Canvas(
            self._shell, bd=0, bg=bg, highlightthickness=0, height=height, width=width, yscrollincrement=22
        )
        self._scrollbar = tk.Scrollbar(
            self._shell, orient="vertical", width=10, takefocus=False, command=canvas.yview
        )
        self._scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        super().__init__(canvas, bg=bg, bd=0)
        self._item = canvas.create_window(0, 0, anchor="nw", window=self)
        self._last = (0, 0)
        self._full = True
        canvas.configure(yscrollcommand=self._scroll)
        self.bind("<Configure>", self._region, add="+")
        canvas.bind("<Configure>", self._size, add="+")
        root = self.winfo_toplevel()
        if not hasattr(root, "_scroll_wheel_bound"):
            root._scroll_wheel_bound = True
            root.bind_all("<MouseWheel>", self._wheel, add="+")

    def _size(self, e):
        self._parent_canvas.itemconfigure(self._item, width=e.width)

    def _region(self, e):
        if (e.width, e.height) != self._last:
            self._last = (e.width, e.height)
            self._parent_canvas.configure(scrollregion=(0, 0, e.width, e.height))

    def _scroll(self, a, b):
        self._scrollbar.set(a, b)
        full = float(b) - float(a) >= 0.999
        if full and (not self._full or self._scrollbar.winfo_manager()):
            self._scrollbar.pack_forget()
        elif not full and self._full:
            self._scrollbar.pack(side="right", fill="y", before=self._parent_canvas)
        self._full = full

    @staticmethod
    def _wheel(e):
        child = e.widget
        while child:
            if isinstance(child, tk.Text):
                a, b = child.yview()
                if b - a < 0.999:
                    return
            if isinstance(child, CTkScrollableFrame):
                canvas = child._parent_canvas
                a, b = canvas.yview()
                if (e.delta > 0 and a > 0) or (e.delta < 0 and b < 1):
                    canvas.yview_scroll(-int(e.delta / 120) * 3, "units")
                    return "break"
            child = getattr(child, "master", None)

    def grid(self, *a, **kw):
        self._shell.grid(*a, **kw)

    def grid_remove(self):
        self._shell.grid_remove()

    def pack(self, *a, **kw):
        self._shell.pack(*a, **kw)


@contextmanager
def present(root):
    """Batch native layout, maps and focus changes. Always restore paint on exceptions."""
    hwnd = None
    if sys.platform == "win32" and root.winfo_ismapped():
        user = ctypes.windll.user32
        window = ctypes.c_void_p(root.winfo_id())
        if user.IsWindowVisible(window):
            hwnd = window
            user.SendMessageW(hwnd, 0x000B, 0, 0)  # WM_SETREDRAW on our own client only
    try:
        yield
        if root.winfo_ismapped() or isinstance(root, tk.Tk):
            root.update_idletasks()
    finally:
        if hwnd is not None:
            user.SendMessageW(hwnd, 0x000B, 1, 0)
            user.RedrawWindow(hwnd, None, None, 0x0181)  # INVALIDATE | ALLCHILDREN | UPDATENOW
