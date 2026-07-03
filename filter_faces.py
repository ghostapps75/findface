import os
import shutil
from pathlib import Path
import logging
import gc
import threading
import queue
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import ttk

import face_recognition

class QueueHandler(logging.Handler):
    """Class to send logging records to a queue
    It can be used from different threads
    """
    def __init__(self, log_queue):
        super().__init__()
        self.log_queue = log_queue

    def emit(self, record):
        self.log_queue.put(('log', self.format(record)))

class FaceFilterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Privacy-First Photo Filter")
        self.root.geometry("650x550")
        
        self.msg_queue = queue.Queue()
        
        # Setup GUI elements
        self._setup_ui()
        
        # Setup logging to queue
        logger = logging.getLogger()
        logger.setLevel(logging.INFO)
        # Remove any existing handlers
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            
        queue_handler = QueueHandler(self.msg_queue)
        queue_handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
        logger.addHandler(queue_handler)
        
        self.is_running = False

    def _setup_ui(self):
        # Frame for inputs
        input_frame = ttk.Frame(self.root, padding="10")
        input_frame.pack(fill=tk.X)

        # Reference Images
        ttk.Label(input_frame, text="Reference Images (Max 4):").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.ref_files = []
        self.ref_var = tk.StringVar(value="0 files selected")
        ttk.Entry(input_frame, textvariable=self.ref_var, width=50, state='readonly').grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(input_frame, text="Select", command=self._browse_files).grid(row=0, column=2, pady=5)

        # Target Dir
        ttk.Label(input_frame, text="Target Directory:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.target_var = tk.StringVar()
        ttk.Entry(input_frame, textvariable=self.target_var, width=50).grid(row=1, column=1, padx=5, pady=5)
        ttk.Button(input_frame, text="Browse", command=lambda: self._browse_dir(self.target_var)).grid(row=1, column=2, pady=5)

        # Output Dir
        ttk.Label(input_frame, text="Output Directory:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.out_var = tk.StringVar()
        ttk.Entry(input_frame, textvariable=self.out_var, width=50).grid(row=2, column=1, padx=5, pady=5)
        ttk.Button(input_frame, text="Browse", command=lambda: self._browse_dir(self.out_var)).grid(row=2, column=2, pady=5)

        # Tolerance
        ttk.Label(input_frame, text="Match Tolerance:").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.tol_var = tk.DoubleVar(value=0.6)
        ttk.Spinbox(input_frame, from_=0.1, to=1.0, increment=0.05, textvariable=self.tol_var, width=10).grid(row=3, column=1, sticky=tk.W, padx=5, pady=5)

        # Start Button
        self.start_btn = ttk.Button(self.root, text="Start Filtering", command=self.start_processing)
        self.start_btn.pack(pady=10)

        # Progress Bar
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(self.root, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(fill=tk.X, padx=20, pady=5)
        
        self.progress_label = ttk.Label(self.root, text="")
        self.progress_label.pack(pady=2)

        # Log Text Area
        log_frame = ttk.LabelFrame(self.root, text="Processing Logs", padding="10")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        self.log_text = tk.Text(log_frame, state='disabled', wrap='word', height=10)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        scrollbar = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text['yscrollcommand'] = scrollbar.set

        # Start queue checker
        self.root.after(100, self.check_queue)

    def _browse_dir(self, var):
        directory = filedialog.askdirectory()
        if directory:
            var.set(directory)

    def _browse_files(self):
        files = filedialog.askopenfilenames(
            title="Select Reference Images",
            filetypes=[("Image Files", "*.jpg *.jpeg *.png *.bmp *.webp")]
        )
        if files:
            if len(files) > 4:
                messagebox.showwarning("Warning", "Maximum 4 images allowed. Only the first 4 will be used.")
                self.ref_files = list(files)[:4]
            else:
                self.ref_files = list(files)
            self.ref_var.set(f"{len(self.ref_files)} files selected")

    def log_message(self, msg):
        self.log_text.config(state='normal')
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state='disabled')

    def check_queue(self):
        while not self.msg_queue.empty():
            msg_type, msg_data = self.msg_queue.get()
            if msg_type == 'log':
                self.log_message(msg_data)
            elif msg_type == 'progress':
                current, total, label = msg_data
                if total > 0:
                    self.progress_var.set((current / total) * 100)
                self.progress_label.config(text=label)
            elif msg_type == 'done':
                self.is_running = False
                self.start_btn.config(state='normal')
                messagebox.showinfo("Completed", "Processing has finished. Check the logs for details.")
                self.progress_label.config(text="Finished")
            elif msg_type == 'error':
                self.is_running = False
                self.start_btn.config(state='normal')
                messagebox.showerror("Error", msg_data)
                self.progress_label.config(text="Error occurred")
                
        self.root.after(100, self.check_queue)

    def start_processing(self):
        if self.is_running:
            return

        ref_files = self.ref_files
        target_dir = self.target_var.get()
        out_dir = self.out_var.get()
        tolerance = self.tol_var.get()

        if not ref_files:
            messagebox.showerror("Error", "Please select at least one reference image.")
            return
        if not target_dir or not out_dir:
            messagebox.showerror("Error", "Please specify target and output directories.")
            return

        self.is_running = True
        self.start_btn.config(state='disabled')
        self.progress_var.set(0)
        self.progress_label.config(text="Starting...")
        
        # Clear log
        self.log_text.config(state='normal')
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state='disabled')

        thread = threading.Thread(target=self.process_thread, args=(ref_files, target_dir, out_dir, tolerance))
        thread.daemon = True
        thread.start()

    def process_thread(self, ref_files, target_dir, out_dir, tolerance):
        try:
            encodings = self.load_reference_encodings(ref_files)
            if not encodings:
                logging.error("No valid reference encodings could be generated. Stopping.")
                self.msg_queue.put(('error', "No valid reference encodings found. Processing stopped."))
                return

            self.filter_images(target_dir, out_dir, encodings, tolerance)
            self.msg_queue.put(('done', ''))
        except Exception as e:
            logging.error(f"Unexpected error: {e}")
            self.msg_queue.put(('error', str(e)))

    def load_reference_encodings(self, ref_files):
        encodings = []
        logging.info(f"Loading reference faces from {len(ref_files)} images...")

        total_files = len(ref_files)
        for i, file_path_str in enumerate(ref_files):
            file_path = Path(file_path_str)
            self.msg_queue.put(('progress', (i, total_files, f"Processing references: {i}/{total_files}")))
            try:
                image = face_recognition.load_image_file(file_path)
                face_encodings = face_recognition.face_encodings(image)

                if len(face_encodings) == 0:
                    logging.warning(f"No face found in reference image: {file_path.name}. Skipping.")
                else:
                    if len(face_encodings) > 1:
                        logging.info(f"Multiple faces ({len(face_encodings)}) found in {file_path.name}. Adding all.")
                    encodings.extend(face_encodings)
                    
                del image
                del face_encodings
                gc.collect()

            except Exception as e:
                logging.error(f"Error processing reference image {file_path.name}: {e}")

        self.msg_queue.put(('progress', (total_files, total_files, f"Finished loading references ({len(encodings)} valid)")))
        logging.info(f"Successfully loaded {len(encodings)} reference encodings.")
        return encodings

    def filter_images(self, target_dir, output_dir, reference_encodings, tolerance):
        target_path = Path(target_dir)
        output_path = Path(output_dir)

        if not target_path.is_dir():
            logging.error(f"Target directory '{target_dir}' does not exist or is not a directory.")
            return

        output_path.mkdir(parents=True, exist_ok=True)

        valid_extensions = {'.jpg', '.jpeg', '.png', '.bmp', '.webp'}
        target_files = [f for f in target_path.rglob('*') if f.is_file() and f.suffix.lower() in valid_extensions]

        if not target_files:
            logging.warning(f"No valid image files found in target directory '{target_dir}'.")
            return

        total_files = len(target_files)
        logging.info(f"Scanning {total_files} target images...")

        stats = {'scanned': 0, 'matches': 0, 'corrupted': 0}

        for i, file_path in enumerate(target_files):
            stats['scanned'] += 1
            self.msg_queue.put(('progress', (i, total_files, f"Scanning images: {i}/{total_files} - Found {stats['matches']} matches")))
            try:
                image = face_recognition.load_image_file(file_path)
                face_encodings = face_recognition.face_encodings(image)

                match_found = False
                for face_encoding in face_encodings:
                    matches = face_recognition.compare_faces(reference_encodings, face_encoding, tolerance=tolerance)
                    if True in matches:
                        match_found = True
                        break

                if match_found:
                    output_file_path = output_path / file_path.name
                    shutil.copy2(file_path, output_file_path)
                    stats['matches'] += 1

                del image
                del face_encodings
                gc.collect()

            except Exception as e:
                logging.error(f"Error processing target image {file_path.name}: {e}")
                stats['corrupted'] += 1

        self.msg_queue.put(('progress', (total_files, total_files, f"Finished scanning. Found {stats['matches']} matches.")))
        
        logging.info("="*40)
        logging.info("FINAL SUMMARY REPORT")
        logging.info("="*40)
        logging.info(f"Scanned {stats['scanned']} images.")
        logging.info(f"Found {stats['matches']} matches.")
        logging.info(f"Encountered {stats['corrupted']} corrupted files/errors.")
        logging.info("="*40)

if __name__ == "__main__":
    root = tk.Tk()
    app = FaceFilterApp(root)
    root.mainloop()
