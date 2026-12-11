import tkinter as tk
from tkinter import ttk
import jams
import re
from tkinter import filedialog, messagebox
import numpy as np
import sounddevice as sd
import soundfile as sf
from pathlib import Path
from selenium import webdriver
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options

SAMPLE_RATE = 22050
CHANNELS = 1

class DataCollectorApp(tk.Tk):
    
    def __init__(self):
        super().__init__()
        self.title("Data Collection Tool")
        self.width = self.winfo_screenwidth()//2
        self.height = self.winfo_screenheight()
        self.geometry(f"{self.width}x{self.height}+0+0")

        self.chords = []
        self.is_recording = False
        self.is_playing = False
        self.cursor_id = None
        self.current_frame = 0
        self.recorded_chunks = [] # used for recording
        self.audio_data = [] # used for drawing
        self.stream = None

        self.user_entry = ttk.Entry(self)
        self.user_entry.pack(pady=2)

        self.browse_buttons_frame = tk.Frame(self)
        self.browse_buttons_frame.pack()
        self.browse_btn = tk.Button(self.browse_buttons_frame, text="Browse", command=self.openSongSelect)
        self.browse_btn.pack(pady=20)

        #====================================
        # CHORD MARKER SECTION
        #====================================

        self.title_of_song = tk.StringVar(value="")

        self.song_title = tk.Label(self, textvariable=self.title_of_song)
        self.song_title.pack(pady=1)
        self.marker_btns_line = tk.Frame(self)
        self.marker_btns_line.pack(pady=1)
        self.undo_btn = tk.Button(self.marker_btns_line, text="Undo", command=self.undo_marker)
        self.undo_btn.pack(padx=3, side=tk.LEFT)
        self.reset_btn = tk.Button(self.marker_btns_line, text="Reset", command=self.reset_markers)
        self.reset_btn.pack(padx=3, side=tk.LEFT)
        self.add_marker_btn = tk.Button(self.marker_btns_line, text="Add Marker", command=self.add_marker)
        self.add_marker_btn.pack(padx=3, side=tk.LEFT)


        self.tree = ttk.Treeview(self, columns=("chord", "timestamp"), show="headings", selectmode="browse", height=15)
        y_scroll = tk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.heading("chord", text="Chord")
        self.tree.heading("timestamp", text="Timestamp")
        self.tree.column("chord", width=50)
        self.tree.column("timestamp", width=100)
        self.tree.pack(padx=10, pady=10)

        #====================================
        # AUDIO PROCESSING SECTION
        #====================================
        self.audio_processing_frame = tk.Frame(self)
        self.audio_processing_frame.pack(pady=5)

        self.audio_btns_line = tk.Frame(self.audio_processing_frame)
        self.audio_btns_line.pack(pady=1)
        self.record_btn = tk.Button(self.audio_btns_line, text="● Record", command=self.start_stop_record)
        self.record_btn.pack(padx=3, side=tk.LEFT)
        self.play_btn = tk.Button(self.audio_btns_line, text="▶ Play", command=self.play_pause)
        self.play_btn.pack(padx=3, side=tk.LEFT)
        self.save_btn = tk.Button(self.audio_btns_line, text="💾 Save Audio and Labels", command=self.save)
        self.save_btn.pack(padx=3, side=tk.LEFT)

        self.audio_rep_frame = tk.Frame(self.audio_processing_frame)
        self.audio_rep_frame.pack(pady=1)
    
        self.audio_rep = tk.Canvas(self.audio_rep_frame, height=110, width=700, bg="#dfdbdb")
        self.audio_rep.pack(side="top")

        # focus on whatever widget is click and unfocus any widget that isn't
        self.bind_all("<Button-1>", lambda event: event.widget.focus_set())
        self.bind("<space>", self.on_space)
        self.audio_rep.bind("<Button-1>", self.seek)
        self.audio_rep.bind("<B1-Motion>", self.seek)
        self.bind("<Left>", lambda event: self.move_cursor_by(-1))
        self.bind("<Right>", lambda event: self.move_cursor_by(1))
        self.bind("<m>", self.on_add_marker)
        self.bind("<u>", self.on_undo_marker)
        self.bind("<r>", self.on_reset_markers)

    def on_add_marker(self, event):
        self.add_marker()

    def on_undo_marker(self, event):
        self.undo_marker()

    def on_reset_markers(self, event):
        self.reset_markers()

    def validate_marker(self, curr_timestamp):
        prev_marker = self.get_previous_marker()
        if (prev_marker):
            prev_timestamp = float(self.tree.item(prev_marker, "values")[1])
            if (prev_timestamp >= curr_timestamp):
                return False
            else:
                return True
        
        return True

    def undo_marker(self):
        item_id = self.get_previous_marker()
        if (item_id):
            last_timestamp = self.tree.item(item_id, "values")[1]
            self.current_frame = int(float(last_timestamp) * SAMPLE_RATE)
            self.move_cursor_to_frame(self.current_frame)
            self.tree.set(item_id, column="timestamp", value="-")
        return item_id

    def reset_markers(self):
        while (self.undo_marker()):
            self.undo_marker()
        self.current_frame = 0
        self.move_cursor_to_frame(self.current_frame)

    def get_previous_marker(self):
        for i in range(len(self.tree.get_children())):
            if (self.tree.item(self.tree.get_children()[i], "values")[1] == "-"):
                if (i > 0):
                    return self.tree.get_children()[i - 1]
                else:
                    return None

        return self.tree.get_children()[len(self.tree.get_children()) - 1]

    def get_current_row(self):
        for item_id in self.tree.get_children():
            # Retrieve the row's cell values as a tuple
            row_values = self.tree.item(item_id, "values")
            if (row_values[1] == "-"):
                self.tree.selection_set(item_id)  # Highlight the row
                self.tree.see(item_id)            # Scroll the row into view
                return item_id

    def add_marker(self):
        curr_chord = self.get_current_row()
        timestamp = self.current_frame / SAMPLE_RATE
        if (self.validate_marker(timestamp)):
            self.tree.set(curr_chord, column="timestamp", value=timestamp)
        else:
            self.pause()
            messagebox.showwarning("Invalid Marker", "The marker you tried to add has a timestamp earlier than your previous marker. Undo your last marker or reset all markers to adjust previous times.")

    def move_cursor_by(self, direction):
        # (forward/backward * samplerate * fraction of second) = number of seconds skipping
        self.current_frame = max(0, min(self.current_frame + (direction * SAMPLE_RATE * 1), len(self.audio_data)))
        self.move_cursor_to_frame(self.current_frame)

    def on_space(self, event):
        self.play_pause()
        return "break"

    def show_chords(self, rows):
        self.clear_table()
        for row in rows:
            self.tree.insert("", tk.END, values=(row, "-"))
        
    def clear_table(self):
        self.tree.delete(*self.tree.get_children())
        self.rows = []

    def format_chord(self, chord):
        # Match Root (A-G + optional # or b) and the remaining quality/bass string
        match = re.match(r"^([A-G](?:#|b)?)(.*)$", chord)
        if not match:
            raise ValueError(f"Invalid chord string: {chord}")
        root, remainder = match.groups()

        bass = ""
        if "/" in remainder:
            remainder, bass_note = remainder.split("/", 1)
            bass = f"/{bass_note}"

        # Map common shorthand qualities to JAMS/Harte standard qualities
        quality_map = {
            "": "maj",
            "M": "maj",
            "maj": "maj",
            "m": "min",
            "-": "min",
            "min": "min",
            "dim": "dim",
            "o": "dim",
            "aug": "aug",
            "+": "aug",
            "7": "7",
            "dom7": "7",
            "maj7": "maj7",
            "M7": "maj7",
            "Δ7": "maj7",
            "Δ": "maj7",
            "m7": "min7",
            "-7": "min7",
            "min7": "min7",
            "dim7": "dim7",
            "o7": "dim7",
            "m7b5": "hdim7",
            "ø": "hdim7",
            "ø7": "hdim7",
            "hdim7": "hdim7",
            "mMaj7": "minmaj7",
            "minmaj7": "minmaj7",
            "6": "maj6",
            "maj6": "maj6",
            "m6": "min6",
            "min6": "min6",
            "9": "9",
            "maj9": "maj9",
            "m9": "min9",
            "min9": "min9",
            "sus4": "sus4",
            "sus": "sus4",
            "sus2": "sus2",
        }

        # Default to the cleaned remainder if it's already in a valid custom extension format
        jams_quality = quality_map.get(remainder, remainder)

        return f"{root}:{jams_quality}{bass}"

    def format_markers_to_jams(self):
        # check that all markers have a timestamp
        # 1. Initialize the JAMS object and set required file metadata
        jam = jams.JAMS()
        duration = len(self.audio_data) / SAMPLE_RATE
        jam.file_metadata.duration = duration  # Total audio duration in seconds

        # 2. Create an annotation object with a valid namespace (e.g., 'chord', 'beat', 'segment_open')
        ann = jams.Annotation(namespace='chord')
        # ann.time = 0.0
        # ann.duration = len(self.audio_data) / SAMPLE_RATE

        for i in range(len(self.tree.get_children())):
            item_id = self.tree.get_children()[i]
            timestamp = float(self.tree.item(item_id, "values")[1])
            chord = self.tree.item(item_id, "values")[0]
            if (timestamp != "-"):
                if (i != len(self.tree.get_children()) - 1):
                    ann.append(time=timestamp, duration=float(self.tree.item(self.tree.get_children()[i+1], "values")[1]) - timestamp, value=self.format_chord(chord), confidence=1.0)
                else:
                    ann.append(time=timestamp, duration=duration - timestamp, value=self.format_chord(chord), confidence=1.0)
            else:
                return None
            
        jam.annotations.append(ann)
        return jam

    def save(self):
        print("save")
        username = self.user_entry.get()
        if (username == ""):
            messagebox.showwarning("No Username", "Please enter a username in the text field.")
            return

        jams_file = self.format_markers_to_jams()
        if (not jams_file):
            messagebox.showwarning("Could Not Save", "Could not save data because not all markers were populated with data or something went wrong with jams file conversion.")
            return
        
        filename = username + "_" + self.title_of_song.get()

        jams_file.save(f"resultsLabels\{filename}.jams")

        output_dir = Path("resultsAudio")
        file_path = output_dir / f"{filename}.wav"
        sf.write(file_path, self.audio_data, SAMPLE_RATE)
        messagebox.showinfo("Saved files.", "Saved files successfully.")

    def play_pause(self):
        if self.is_playing:
            self.pause()
        else:
            self.play()

    def play(self):
        if self.current_frame >= len(self.audio_data):
            self.current_frame = 0
        self.is_playing = True
        self.play_btn.config(text="⏸ Pause")

        self.stream = sd.OutputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            callback=self.audio_callback,
            finished_callback=self.on_playback_finished
        )
        self.stream.start()
        self.update_cursor()

    def pause(self):
        self.is_playing = False
        self.play_btn.config(text="▶ Play")
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None

    def stop(self):
        self.pause()
        self.current_frame = 0
        self.move_cursor_to_frame(0)

    def audio_callback(self, outdata, frames, time_info, status):
        remaining = len(self.audio_data) - self.current_frame
        if remaining <= 0:
            outdata.fill(0)
            raise sd.CallbackStop()

        chunk_size = min(frames, remaining)
        outdata[:chunk_size, 0] = self.audio_data[self.current_frame : self.current_frame + chunk_size]
        if chunk_size < frames:
            outdata[chunk_size:] = 0

        self.current_frame += chunk_size

    def on_playback_finished(self):
        # Safely schedule UI reset on the main Tkinter thread
        if self.is_playing:
            self.after(0, self.stop)

    def seek(self, event):
        # Clamp click position to canvas bounds and map to sample index
        x = max(0, min(event.x, 700)) # width of canvas
        self.current_frame = int((x / 700) * len(self.audio_data))
        self.move_cursor_to_frame(self.current_frame)

    def start_stop_record(self):
        if not self.is_recording:
            self.is_recording = True
            self.recorded_chunks = []
            self.record_btn.config(text="■ Stop")

            def callback(indata, frames, time, status):
                if self.is_recording:
                    self.recorded_chunks.append(indata.copy())

            self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS, callback=callback)
            self.stream.start()
        else:
            self.is_recording = False
            self.stream.stop()
            self.stream.close()
            self.record_btn.config(text="● Record")

            if self.recorded_chunks:
                self.audio_data = np.concatenate(self.recorded_chunks, axis=0).flatten()
                self.draw_audio()
                self.cursor_id = self.audio_rep.create_line(
                    0, 0, 0, 110, fill="#ff4d4d"
                )

    def draw_audio(self):
        self.audio_rep.delete("all")
        if len(self.audio_data) == 0:
            return

        mid_y = 55 # half of audio_rep height, will replace with self.canvas_height
        self.audio_rep.create_line(0, mid_y, self.winfo_screenwidth() * 0.9, mid_y, fill="#333333") # Center line

        #canvas width is 700, will replace with self.canvas_width
        samples_per_pixel = max(1, len(self.audio_data) // 700)
        for x in range(700):
            start = x * samples_per_pixel
            end = start + samples_per_pixel
            if start >= len(self.audio_data):
                break
            chunk = self.audio_data[start:end]
            peak = np.max(np.abs(chunk))
            y_offset = peak * (110 * 0.45)
            self.audio_rep.create_line(x, mid_y - y_offset, x, mid_y + y_offset, fill="#00d4ff")

    def move_cursor_to_frame(self, frame):
        x = (frame / len(self.audio_data)) * 700 # width of canvas
        self.audio_rep.coords(self.cursor_id, x, 0, x, 110) # 110 is height of canvas

    def update_cursor(self):
        if self.is_playing:
            self.move_cursor_to_frame(self.current_frame)
            # Refresh ~60 times per second (every 16 ms)
            self.after(16, self.update_cursor)

    def openSongSelect(self):
        SongSelect(self, callback=self.set_chords)

    def set_chords(self, crds, song_title):
        self.audio_data = []
        self.recorded_chunks = []
        self.draw_audio()
        self.chords[:] = crds
        self.show_chords(crds)
        self.title_of_song.set(song_title)
        print(self.chords)




class SongSelect(tk.Toplevel):
    SONGS = [
        ("Happy Birthday", "https://guitarscribble.com/chord-sheets/happy-birthday"),
        ("Buffalo Gals", "https://guitarscribble.com/chord-sheets/buffalo-gals"),
        ("Amazing Grace", "https://guitarscribble.com/chord-sheets/amazing-grace"),
        ("Come Thou Fount of Every Blessing", "https://guitarscribble.com/chord-sheets/come-thou-fount")
    ]

    def __init__(self, root, callback):
        super().__init__(root)
        self.geometry("400x300")

        self.callback = callback

        self.grab_set()
        self.transient(root)
        self.focus_set()

        self.song_btns = []
        self.btn_pressed = False

        self.label = tk.Label(self, text="Open song")
        self.label.pack(pady=20)

        self.tree = ttk.Treeview(self, columns=("song", "link"), show="headings", selectmode="browse", height=15)
        y_scroll = tk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.heading("song", text="Song")
        self.tree.heading("link", text="Link")
        self.tree["displaycolumns"] = ("song")
        self.tree.pack(padx=10, pady=10)

        self.build_song_btns()

        self.tree.bind("<Double-1>", self.on_select)

    def on_select(self, event):
        row_id = self.tree.identify_row(event.y)

        if (not row_id):
            return

        self.open_link(self.tree.item(row_id, "values")[1], str(self.tree.item(row_id, "values")[0]))

    def build_song_btns(self):
        # self.song_frame = tk.Frame(self)
        # for title, link in self.SONGS:
        #     btn = tk.Button(self, text=title, command=lambda l=link: self.open_link(l))
        #     btn.pack(pady=20)
        #     self.song_btns.append(btn)
        for song in self.SONGS:
            self.tree.insert("", tk.END, values=song)
        

    def open_link(self, link, title):
        if self.btn_pressed == False:
            self.btn_pressed = True
            options = Options()
            options.add_experimental_option("detach", True)
            options.add_argument(f"--window-size={self.winfo_screenwidth()//2},{self.winfo_screenheight()}")
            options.add_argument(f"--window-position={self.winfo_screenwidth()//2},0")

            driver = webdriver.Chrome(options=options)

            driver.get(link)
            table = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.CLASS_NAME, "chord-chart"))
            )
            chords = table.find_elements(By.CLASS_NAME, "cc-chord")
            actual_chords = []
            for c in chords:
                if c.text != "":
                    actual_chords.append(c.text)

            self.callback(actual_chords, title)
            self.destroy()



        


if __name__ == "__main__":
    app = DataCollectorApp()
    app.mainloop()