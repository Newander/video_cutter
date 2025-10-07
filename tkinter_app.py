import datetime
import os
import subprocess
import sys
import threading
import time
from pathlib import Path, WindowsPath
from tkinter import BOTH, Button, END, Frame, LEFT, Listbox, messagebox, RIGHT, Scrollbar, SINGLE, Text, Tk, Toplevel, Y

from constant import NOTE_DIR
from db_funcs import prepare_database
from db_model import DatabaseContextManager, VideoFile
from tkinter_utils import setup_tk_env_windows


def open_windows_player_and_wait(video_path: str) -> None:
    """
    Открывает видео в ассоциированном приложении Windows и ждет его закрытия.
    Использует: cmd /c start /wait "" "<file>"
    """
    # Пустая строка после /wait — это заголовок окна команды start
    subprocess.run(["cmd", "/c", "start", "/wait", "", video_path], check=False)


def count_files(directory: Path, file_beginning: str) -> int:
    result = len(list(directory.glob(f"{file_beginning}*")))
    return result


class OverlayNotesApp:
    """
    Окно заметок поверх всех окон.
    - Кнопка «Вставить метку времени» добавляет время (с начала воспроизведения).
    - Кнопка «Сохранить и закрыть» сохраняет заметки в .notes.txt рядом с видео.
    - Автоматически закрывается, когда проигрыватель завершается.
    """

    def __init__(self, db_context: DatabaseContextManager, video_path: Path, start_time: float):
        self.db_context = db_context
        self.video_path = video_path
        self.start_time = start_time
        self.is_start = True

        self.root = Tk()
        self.root.title("Заметки по ролику")
        self.root.attributes("-topmost", True)
        self.root.minsize(480, 300)

        frame = Frame(self.root)
        frame.pack(fill=BOTH, expand=True)

        self.text = Text(frame, wrap="word")
        scroll = Scrollbar(frame, command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side=LEFT, fill=BOTH, expand=True)
        scroll.pack(side=RIGHT, fill=Y)

        btn_frame = Frame(self.root)
        btn_frame.pack(fill="x")

        btn_timestamp = Button(btn_frame, text="Вставить метку времени", command=self.insert_timestamp)
        btn_timestamp.pack(side=LEFT, padx=4, pady=4)

        btn_save_close = Button(btn_frame, text="Сохранить и закрыть", command=self.save_and_close)
        btn_save_close.pack(side=LEFT, padx=4, pady=4)

        self.text.insert(
            END,
            "Пишите цифры/заметки здесь.\n"
            "Нажмите «Вставить метку времени» для подстановки прошедшего времени (с).\n"
        )

        self.root.protocol("WM_DELETE_WINDOW", self.save_and_close)

        # Горячая клавиша: Ctrl+T — вставить метку
        self.root.bind("<Control-t>", lambda e: self.insert_timestamp())

    def insert_timestamp(self):
        elapsed = (
                datetime.datetime.min + datetime.timedelta(seconds=time.time() - self.start_time)
        ).time()

        self.text.insert(
            END,
            f"{'start' if self.is_start else 'end'}={elapsed:%H:%M:%S}{' ' if self.is_start else '\n'}"
        )
        self.is_start = not self.is_start

    def save_and_close(self):
        count_file = count_files(NOTE_DIR, self.video_path.name)

        with (self.db_context as session):
            video = session.query(VideoFile).where(VideoFile.file_path == str(self.video_path)).first()

            out_path = NOTE_DIR / f"{video.id}_{self.video_path.stem}_{count_file + 1}.notes.txt"
            try:
                content = self.text.get("1.0", END).rstrip()
                with open(out_path, "w", encoding="utf-8") as f:
                    f.write(content + "\n")

                video.is_noted = True

                message = f"Заметки сохранены: {out_path}"
                messagebox.showinfo("Сохранено", message)
                print(message)
            except Exception as e:
                messagebox.showerror("Ошибка сохранения", str(e))
            finally:
                self.root.destroy()

    def auto_close(self):
        self.root.after(0, self.save_and_close)

    def run(self):
        self.root.mainloop()


class Window:
    def __init__(self, parent: Tk, options: list[str]):
        self.parent = parent
        self.selected: list[str | None] = [None]

        self.win = Toplevel(parent)
        self.win.title("Выберите видео из списка")
        self.win.geometry("640x320")
        self.win.grab_set()
        self.win.lift()  # поднять поверх
        self.win.focus_force()

        self.frame = Frame(self.win)
        self.frame.pack(fill=BOTH, expand=True, padx=8, pady=8)

        self.box = Listbox(self.frame, selectmode=SINGLE)
        for opt in options:
            self.box.insert(END, opt)
        self.box.pack(side=LEFT, fill=BOTH, expand=True)

        self.scroll = Scrollbar(self.frame, command=self.box.yview)
        self.box.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side=RIGHT, fill=Y)

        self.btn_frame = Frame(self.win)
        self.btn_frame.pack(fill="x", padx=8, pady=8)

        self.btn_ok = Button(self.btn_frame, text="OK", command=self.on_ok)
        self.btn_ok.pack(side=LEFT, padx=4)
        self.btn_cancel = Button(self.btn_frame, text="Отмена", command=self.on_cancel)
        self.btn_cancel.pack(side=LEFT, padx=4)

        # Двойной щелчок как подтверждение
        self.box.bind("<Double-Button-1>", lambda e: self.on_ok())

    def on_ok(self):
        try:
            idx = self.box.curselection()
            if idx:
                self.selected[0] = self.box.get(idx[0])
        finally:
            self.win.destroy()

    def on_cancel(self):
        self.selected[0] = None
        self.win.destroy()

    def finish(self):
        self.parent.wait_window(self.win)
        return self.selected[0] or ""


def main():
    # Init database
    db_context = DatabaseContextManager()
    prepare_database(db_context, from_scratch=False, no_print=True)
    # Отдельный скрытый корень для диалога выбора файла
    setup_tk_env_windows()
    try:
        chooser_root = Tk()
    except Exception as e:
        # Развёрнутая диагностика для проблем с Tcl/Tk
        print("Не удалось инициализировать Tkinter.", file=sys.stderr)
        print(f"Ошибка: {e}", file=sys.stderr)
        print("Проверьте, что Tcl/Tk установлен и доступны файлы init.tcl/tk.tcl.", file=sys.stderr)
        print("Подсказка: должны существовать каталоги, похожие на:", file=sys.stderr)
        print(f"  {os.path.join(sys.base_prefix, 'tcl', 'tcl8.6')}", file=sys.stderr)
        print(f"  {os.path.join(sys.base_prefix, 'tcl', 'tk8.6')}", file=sys.stderr)
        print("Также можно явно проставить переменные окружения TCL_LIBRARY и TK_LIBRARY.", file=sys.stderr)
        sys.exit(1)

    # Вместо filedialog.askopenfilename — окно выбора из списка
    # Жёстко заданные варианты — замените под себя
    with db_context as session:
        videos = VideoFile.get_all(session)
        options = [v.file_path for v in videos if not v.is_noted]

    video_path = ''
    try:
        window_instance = Window(chooser_root, options)
        chooser_root.update()  # дать шанс окну отрисоваться
        chooser_root.withdraw()  # скрываем root после создания диалога
        video_path = window_instance.finish()
    finally:
        try:
            chooser_root.destroy()
        except Exception:
            pass

    if not video_path:
        return

    start_time = time.time()

    app = OverlayNotesApp(db_context, WindowsPath(video_path), start_time=start_time)

    # Запускаем проигрыватель в отдельном потоке, чтобы GUI не зависал
    def player_thread():
        open_windows_player_and_wait(video_path)
        # По завершении проигрывателя закрываем окно с автосохранением
        app.auto_close()

    t = threading.Thread(target=player_thread, daemon=True)
    t.start()

    app.run()


if __name__ == "__main__":
    # Скрипт ориентирован на Windows
    main()
