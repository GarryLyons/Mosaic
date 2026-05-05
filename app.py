import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import queue
import logging
from typing import Optional
from PIL import Image, ImageTk

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAS_DND = True
except ImportError:
    HAS_DND = False
    import tkinter as TkinterDnD  # Fallback

import exporter
from image_loader import ImageLoader
from mosaic_generator import MosaicGenerator, MosaicSettings

logger = logging.getLogger(__name__)

# Setup basic logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


class MosaicApp(TkinterDnD.Tk if HAS_DND else tk.Tk):
    """Main application window for the Photo Mosaic generator."""

    def __init__(self):
        super().__init__()
        self.title("Photo Mosaic Generator")
        self.geometry("900x700")
        self.minsize(800, 600)

        self.target_path = tk.StringVar()
        self.source_folder = tk.StringVar()
        self.output_path = tk.StringVar()

        self.tile_width = tk.IntVar(value=32)
        self.tile_height = tk.IntVar(value=32)
        self.output_width = tk.IntVar(value=3000)
        self.max_usages = tk.IntVar(value=1)
        self.overlay_strength = tk.DoubleVar(value=0.0)

        # State
        self.target_img: Optional[Image.Image] = None
        self.final_mosaic: Optional[Image.Image] = None
        self._cancel_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None

        # Thread-safe queue for UI updates from worker thread
        self.msg_queue = queue.Queue()

        self._build_ui()

        # Handle messages from the worker thread periodically
        self.after(100, self._check_queue)

    def _build_ui(self):
        main_frame = ttk.Frame(self, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # --- Left Panel: Controls ---
        control_frame = ttk.Frame(main_frame, width=350)
        control_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        control_frame.pack_propagate(False)

        # 1. Inputs
        input_lf = ttk.LabelFrame(control_frame, text="Inputs", padding="10")
        input_lf.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(input_lf, text="Target Image:").pack(anchor=tk.W)
        t_row = ttk.Frame(input_lf)
        t_row.pack(fill=tk.X, pady=(0, 5))
        target_entry = ttk.Entry(t_row, textvariable=self.target_path, state="readonly")
        target_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        ttk.Button(t_row, text="Browse", width=8, command=self._browse_target).pack(side=tk.RIGHT)

        ttk.Label(input_lf, text="Source Folder:").pack(anchor=tk.W)
        s_row = ttk.Frame(input_lf)
        s_row.pack(fill=tk.X, pady=(0, 5))
        source_entry = ttk.Entry(s_row, textvariable=self.source_folder, state="readonly")
        source_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        ttk.Button(s_row, text="Browse", width=8, command=self._browse_source).pack(side=tk.RIGHT)

        if HAS_DND:
            target_entry.drop_target_register(DND_FILES)
            target_entry.dnd_bind("<<Drop>>", self._on_drop_target)
            source_entry.drop_target_register(DND_FILES)
            source_entry.dnd_bind("<<Drop>>", self._on_drop_source)

        # 2. Output File
        output_lf = ttk.LabelFrame(control_frame, text="Output", padding="10")
        output_lf.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(output_lf, text="Save To:").pack(anchor=tk.W)
        o_row = ttk.Frame(output_lf)
        o_row.pack(fill=tk.X)
        ttk.Entry(o_row, textvariable=self.output_path, state="readonly").pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5)
        )
        ttk.Button(o_row, text="Browse", width=8, command=self._browse_output).pack(side=tk.RIGHT)

        # 3. Settings
        settings_lf = ttk.LabelFrame(control_frame, text="Settings", padding="10")
        settings_lf.pack(fill=tk.X, pady=(0, 10))

        # Tile size
        size_f = ttk.Frame(settings_lf)
        size_f.pack(fill=tk.X, pady=(0, 5))
        ttk.Label(size_f, text="Tile Size (W x H):").pack(side=tk.LEFT)
        ttk.Spinbox(size_f, from_=8, to=256, textvariable=self.tile_width, width=5).pack(side=tk.LEFT, padx=5)
        ttk.Label(size_f, text="x").pack(side=tk.LEFT)
        ttk.Spinbox(size_f, from_=8, to=256, textvariable=self.tile_height, width=5).pack(side=tk.LEFT, padx=5)

        # Output Width
        ow_f = ttk.Frame(settings_lf)
        ow_f.pack(fill=tk.X, pady=(0, 5))
        ttk.Label(ow_f, text="Output Width (px):").pack(side=tk.LEFT)
        ttk.Spinbox(ow_f, from_=500, to=10000, increment=500, textvariable=self.output_width, width=8).pack(side=tk.RIGHT)

        # Options
        use_f = ttk.Frame(settings_lf)
        use_f.pack(fill=tk.X, pady=2)
        ttk.Label(use_f, text="Max uses per image:").pack(side=tk.LEFT)
        ttk.Spinbox(use_f, from_=0, to=10000, textvariable=self.max_usages, width=5).pack(side=tk.LEFT, padx=5)
        ttk.Label(use_f, text="(0 = unlimited)").pack(side=tk.LEFT)

        scale_f = ttk.Frame(settings_lf)
        scale_f.pack(fill=tk.X, pady=(5, 0))
        ttk.Label(scale_f, text="Overlay Original:\n(improves clarity)").pack(side=tk.LEFT)
        scale = ttk.Scale(scale_f, from_=0.0, to=1.0, variable=self.overlay_strength, orient="horizontal")
        scale.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(5, 0))

        # 4. Actions
        action_f = ttk.Frame(control_frame)
        action_f.pack(fill=tk.X, side=tk.BOTTOM, pady=(10, 0))

        self.btn_generate = ttk.Button(action_f, text="Generate Mosaic", command=self._start_generation)
        self.btn_generate.pack(fill=tk.X, pady=(0, 5))

        self.btn_cancel = ttk.Button(action_f, text="Cancel", command=self._cancel, state=tk.DISABLED)
        self.btn_cancel.pack(fill=tk.X, pady=(0, 5))

        self.btn_save = ttk.Button(action_f, text="Save Result", command=self._save_result, state=tk.DISABLED)
        self.btn_save.pack(fill=tk.X)

        self.progress_var = tk.DoubleVar()
        self.progress = ttk.Progressbar(control_frame, maximum=100, variable=self.progress_var)
        self.progress.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 10))

        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(control_frame, textvariable=self.status_var, font=("", 9, "italic")).pack(side=tk.BOTTOM, anchor=tk.W)

        # --- Right Panel: Preview ---
        preview_lf = ttk.LabelFrame(main_frame, text="Preview", padding="5")
        preview_lf.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.preview_canvas = tk.Canvas(preview_lf, bg="#333")
        self.preview_canvas.pack(fill=tk.BOTH, expand=True)

        # Keep a reference to the PhotoImage to prevent garbage collection
        self._preview_photo: Optional[ImageTk.PhotoImage] = None

        # Bind resize event to scale the preview
        self.preview_canvas.bind("<Configure>", self._on_canvas_resize)

    # ---------------------------------------------------------------------
    # UI Interactions
    # ---------------------------------------------------------------------

    def _browse_target(self):
        path = filedialog.askopenfilename(
            title="Select Target Image",
            filetypes=[("Image Files", "*.png *.jpg *.jpeg *.webp *.bmp")]
        )
        if path:
            self.target_path.set(path)
            self._load_target_preview()

    def _browse_source(self):
        path = filedialog.askdirectory(title="Select Source Folder")
        if path:
            self.source_folder.set(path)

    def _browse_output(self):
        path = filedialog.asksaveasfilename(
            title="Save Mosaic As",
            defaultextension=".png",
            filetypes=[("PNG Image", "*.png"), ("JPEG Image", "*.jpg *.jpeg")]
        )
        if path:
            self.output_path.set(path)

    def _on_drop_target(self, event):
        path = event.data.strip("{}")
        self.target_path.set(path)
        self._load_target_preview()

    def _on_drop_source(self, event):
        path = event.data.strip("{}")
        self.source_folder.set(path)

    def _load_target_preview(self):
        try:
            self.target_img = Image.open(self.target_path.get())
            self._update_preview(self.target_img)
            self.status_var.set("Target image loaded.")
            self.btn_save.config(state=tk.DISABLED)
            self.final_mosaic = None
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load image: {e}")

    def _on_canvas_resize(self, event):
        """Scale the image when the canvas is resized."""
        img_to_show = self.final_mosaic or self.target_img
        if img_to_show:
            self._update_preview(img_to_show)

    def _update_preview(self, img: Image.Image):
        """Draw scaled image on the canvas preserving aspect ratio."""
        self.preview_canvas.delete("all")

        cw = self.preview_canvas.winfo_width()
        ch = self.preview_canvas.winfo_height()
        if cw < 10 or ch < 10:
            return

        img_w, img_h = img.size
        scale = min(cw / img_w, ch / img_h)
        new_w = max(1, int(img_w * scale))
        new_h = max(1, int(img_h * scale))

        preview_img = img.resize((new_w, new_h), Image.LANCZOS)
        self._preview_photo = ImageTk.PhotoImage(preview_img)

        # Center on canvas
        x = cw // 2
        y = ch // 2
        self.preview_canvas.create_image(x, y, anchor=tk.CENTER, image=self._preview_photo)

    def _set_ui_state(self, is_running: bool):
        state = tk.DISABLED if is_running else tk.NORMAL
        self.btn_generate.config(state=state)
        self.btn_cancel.config(state=tk.NORMAL if is_running else tk.DISABLED)
        # Only enable save if we have a mosaic and we aren't running
        save_state = tk.NORMAL if (not is_running and self.final_mosaic) else tk.DISABLED
        self.btn_save.config(state=save_state)

    def _cancel(self):
        self.status_var.set("Cancelling...")
        self._cancel_event.set()
        self.btn_cancel.config(state=tk.DISABLED)

    # ---------------------------------------------------------------------
    # Worker Thread / Multithreading
    # ---------------------------------------------------------------------

    def _start_generation(self):
        if not self.target_img:
            messagebox.showwarning("Warning", "Please select a target image.")
            return
        if not self.source_folder.get():
            messagebox.showwarning("Warning", "Please select a source folder.")
            return

        self._cancel_event.clear()
        self._set_ui_state(True)
        self.progress_var.set(0)

        # Freeze current UI settings to pass to worker
        settings = MosaicSettings(
            tile_width=self.tile_width.get(),
            tile_height=self.tile_height.get(),
            output_width=self.output_width.get(),
            max_usages=self.max_usages.get(),
            overlay_strength=self.overlay_strength.get()
        )

        source_dir = self.source_folder.get()

        self._worker_thread = threading.Thread(
            target=self._generation_worker,
            args=(self.target_img, source_dir, settings),
            daemon=True
        )
        self._worker_thread.start()

    def _generation_worker(self, target_img: Image.Image, source_dir: str, settings: MosaicSettings):
        """Runs in separate thread to avoid freezing UI."""
        try:
            # 1. Load source images
            self._post_status("Scanning source folder...")
            loader = ImageLoader(tile_size=(settings.tile_width, settings.tile_height))
            paths = loader.scan_folder(source_dir)

            if not paths:
                self._post_done(success=False, msg="No supported images found in source folder.")
                return
            
            if self._cancel_event.is_set():
                self._post_done(success=False, msg="Cancelled.")
                return

            def on_load_progress(curr, tot):
                self._post_progress(curr, tot, f"Loading source tiles ({curr}/{tot})...")

            tiles = loader.load_tiles(
                paths,
                progress_callback=on_load_progress,
                cancel_check=self._cancel_event.is_set
            )

            if self._cancel_event.is_set() or not tiles:
                self._post_done(success=False, msg="Cancelled or no valid tiles loaded.")
                return

            self._post_status(f"Loaded {len(tiles)} source images.")

            # 2. Generate Mosaic
            generator = MosaicGenerator(settings)

            def on_gen_progress(curr, tot, phase):
                self._post_progress(curr, tot, f"{phase} ({curr}/{tot})")

            mosaic = generator.generate(
                target=target_img,
                tiles=tiles,
                progress_callback=on_gen_progress,
                cancel_event=self._cancel_event
            )

            if self._cancel_event.is_set():
                self._post_done(success=False, msg="Generation cancelled.")
            elif mosaic:
                self._post_done(success=True, result=mosaic)
            else:
                self._post_done(success=False, msg="Generation failed silently.")

        except Exception as e:
            logger.exception("Error during mosaic generation")
            self._post_done(success=False, msg=f"Error: {e}")

    # --- Threading Communication Helpers ---

    def _post_status(self, text: str):
        self.msg_queue.put(("STATUS", text))

    def _post_progress(self, current: int, total: int, text: str):
        pct = (current / max(1, total)) * 100
        self.msg_queue.put(("PROGRESS", pct, text))

    def _post_done(self, success: bool, msg: str = "", result: Optional[Image.Image] = None):
        self.msg_queue.put(("DONE", success, msg, result))

    def _check_queue(self):
        """Polls the queue for messages from the worker thread."""
        while not self.msg_queue.empty():
            try:
                msg = self.msg_queue.get_nowait()
                if msg[0] == "STATUS":
                    self.status_var.set(msg[1])
                elif msg[0] == "PROGRESS":
                    self.progress_var.set(msg[1])
                    self.status_var.set(msg[2])
                elif msg[0] == "DONE":
                    success, text, result = msg[1], msg[2], msg[3]
                    self.progress_var.set(0)
                    self._set_ui_state(False)
                    if success and result:
                        self.final_mosaic = result
                        self._update_preview(self.final_mosaic)
                        self.status_var.set("Generation complete!")
                        # Auto-enable save button
                        self.btn_save.config(state=tk.NORMAL)
                    else:
                        self.status_var.set(text)
                        
            except queue.Empty:
                break

        # Schedul next check
        self.after(100, self._check_queue)

    def _save_result(self):
        if not self.final_mosaic:
            return
        
        path = self.output_path.get()
        if not path:
            messagebox.showwarning("Warning", "Please specify an output path.")
            self._browse_output()
            path = self.output_path.get()
            if not path:
                return

        try:
            self.status_var.set("Saving image...")
            self.update_idletasks()
            exporter.save_mosaic(self.final_mosaic, path)
            self.status_var.set("Saved successfully!")
            messagebox.showinfo("Success", f"Mosaic saved to:\n{path}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save:\n{e}")
            self.status_var.set("Save failed.")
