import datetime
import os
import subprocess
import sys
import threading
import time
from pathlib import Path, WindowsPath
from tkinter import BOTH, Button, END, Frame, LEFT, messagebox, RIGHT, Scrollbar, Text, Tk, ttk, Y

from constant import NOTE_DIR
from db_funcs import prepare_database
from db_model import CutFilm, DatabaseContextManager, VideoFile
from tkinter_utils import setup_tk_env_windows


def open_windows_player_and_wait(video_path: str) -> None:
    """
    Открывает видео в ассоциированном приложении Windows и ждет его закрытия.
    Использует: cmd /c start /wait "" "<file>"
    """
    # Пустая строка после /wait — это заголовок окна команды start
    subprocess.run(["cmd", "/c", "start", "/wait", "", video_path], check=False)


def open_windows_player_and_wait_with_process(video_path: str):
    """
    Открывает видео в ассоциированном приложении Windows и возвращает процесс.
    Использует: cmd /c start "" "<file>"
    """
    # Запускаем без /wait, чтобы получить контроль над процессом
    process = subprocess.Popen(["cmd", "/c", "start", "", video_path], shell=False)
    return process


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

    def __init__(self, db_context: DatabaseContextManager, video_path: Path, start_time: float, on_close_callback=None):
        self.db_context = db_context
        self.video_path = video_path
        self.start_time = start_time
        self.is_start = True
        self.on_close_callback = on_close_callback  # Callback для обновления родительского окна
        self.player_process = None  # Для отслеживания процесса видеоплеера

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

    def set_player_process(self, process):
        """Устанавливает процесс видеоплеера для возможности его закрытия"""
        self.player_process = process

    def close_video_player(self):
        """Закрывает видеоплеер если он запущен"""
        try:
            if self.player_process is not None:
                self.player_process.kill()
                self.player_process = None

            # Пытаемся закрыть все процессы видеоплееров Windows
            subprocess.run(["taskkill", "/f", "/im", "wmplayer.exe"],
                           capture_output=True, check=False)
            subprocess.run(["taskkill", "/f", "/im", "mpc-hc.exe"],
                           capture_output=True, check=False)
            subprocess.run(["taskkill", "/f", "/im", "mpc-hc64.exe"],
                           capture_output=True, check=False)
            subprocess.run(["taskkill", "/f", "/im", "vlc.exe"],
                           capture_output=True, check=False)
            # Добавляем другие популярные видеоплееры при необходимости
        except Exception as e:
            print(f"Ошибка при закрытии видеоплеера: {e}")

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

                # Закрываем видеоплеер
                self.close_video_player()

                message = f"Заметки сохранены: {out_path}"
                messagebox.showinfo("Сохранено", message)
                print(message)

                # Вызываем callback для обновления родительского окна
                if self.on_close_callback:
                    self.on_close_callback()

            except Exception as e:
                messagebox.showerror("Ошибка сохранения", str(e))
            finally:
                self.root.destroy()

    def auto_close(self):
        self.root.after(0, self.save_and_close)

    def run(self):
        self.root.mainloop()


class MainApplication:
    """Главное приложение с переключением между различными экранами"""

    def __init__(self):
        self.root = Tk()
        self.root.title("Видео Менеджер")
        self.root.geometry("800x600")

        # Центрируем окно
        self.root.update_idletasks()
        x = (self.root.winfo_screenwidth() // 2) - (800 // 2)
        y = (self.root.winfo_screenheight() // 2) - (600 // 2)
        self.root.geometry(f"800x600+{x}+{y}")

        # Инициализируем базу данных
        self.db_context = DatabaseContextManager()
        prepare_database(self.db_context, from_scratch=False, no_print=True)

        # Контейнер для всех фреймов
        self.container = Frame(self.root)
        self.container.pack(fill=BOTH, expand=True)

        # Словарь для хранения фреймов
        self.frames = {}

        # Создаем все фреймы
        self.create_frames()

        # Показываем главное меню
        self.show_frame("MainMenuFrame")

    def create_frames(self):
        """Создает все фреймы приложения"""
        for frame_class in (MainMenuFrame, ReadyVideosFrame, WatchedVideosFrame, NotesTableFrame, CutFilmsFrame):
            frame = frame_class(parent=self.container, controller=self)
            self.frames[frame_class.__name__] = frame
            frame.grid(row=0, column=0, sticky="nsew")

        # Настройка grid weights
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

    def show_frame(self, frame_name):
        """Показывает указанный фрейм"""
        frame = self.frames[frame_name]
        frame.tkraise()

        # Обновляем данные при необходимости
        if hasattr(frame, 'refresh_data'):
            frame.refresh_data()

    def run(self):
        """Запускает приложение"""
        self.root.mainloop()


class MainMenuFrame(Frame):
    """Фрейм главного меню"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.setup_ui()

    def setup_ui(self):
        # Заголовок
        title_label = ttk.Label(self, text="Выберите действие",
                                font=("Arial", 16, "bold"))
        title_label.pack(pady=20)

        # Кнопки меню
        btn_frame = Frame(self)
        btn_frame.pack(expand=True)

        btn1 = ttk.Button(btn_frame, text="Список готовых для обзора видео",
                          command=lambda: self.controller.show_frame("ReadyVideosFrame"),
                          width=35)
        btn1.pack(pady=10)

        btn2 = ttk.Button(btn_frame, text="Список отсмотренных видео",
                          command=lambda: self.controller.show_frame("WatchedVideosFrame"),
                          width=35)
        btn2.pack(pady=10)

        btn3 = ttk.Button(btn_frame, text="Таблица с отнотированными фильмами",
                          command=lambda: self.controller.show_frame("NotesTableFrame"),
                          width=35)
        btn3.pack(pady=10)

        btn4 = ttk.Button(btn_frame, text="Нарезанные видео",
                          command=lambda: self.controller.show_frame("CutFilmsFrame"),
                          width=35)
        btn4.pack(pady=10)

        # Кнопка выхода
        btn_exit = ttk.Button(btn_frame, text="Выход",
                              command=self.controller.root.quit,
                              width=15)
        btn_exit.pack(pady=20)


class ReadyVideosFrame(Frame):
    """Фрейм для готовых к просмотру видео"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.setup_ui()

    def setup_ui(self):
        # Заголовок
        title_label = ttk.Label(self, text="Готовые для обзора видео",
                                font=("Arial", 14, "bold"))
        title_label.pack(pady=10)

        # Фрейм для таблицы
        table_frame = Frame(self)
        table_frame.pack(fill=BOTH, expand=True, padx=20, pady=10)

        columns = ("Название", "Отметки", "Размер", "Дата получения", "Путь к файлу")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="extended")

        for col in columns:
            self.tree.heading(col, text=col)
            if col == "Путь к файлу":
                self.tree.column(col, width=250)
            elif col == "Название":
                self.tree.column(col, width=200)
            elif col == "Отметки":
                self.tree.column(col, width=150)
            elif col == "Размер":
                self.tree.column(col, width=100)
            elif col == "Дата получения":
                self.tree.column(col, width=120)

        # Двойной щелчок для запуска
        self.tree.bind("<Double-Button-1>", self.play_selected_video)

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Фрейм для кнопок
        btn_frame = Frame(self)
        btn_frame.pack(pady=10)

        btn_play = ttk.Button(btn_frame, text="Воспроизвести выбранное",
                              command=self.play_selected_video)
        btn_play.pack(side=LEFT, padx=5)

        btn_back = ttk.Button(btn_frame, text="Назад",
                              command=lambda: self.controller.show_frame("MainMenuFrame"))
        btn_back.pack(side=LEFT, padx=5)

    def refresh_data(self):
        """Обновляет таблицу готовых видео"""
        # Очищаем таблицу
        for item in self.tree.get_children():
            self.tree.delete(item)

        with self.controller.db_context as session:
            videos = VideoFile.get_all(session)
            self.ready_videos = [v for v in videos if not v.is_noted]

            if not self.ready_videos:
                # Добавляем информационную строку
                self.tree.insert("", "end", values=("Нет готовых для обзора видео", "", "", "", ""))
                return

            # Заполняем таблицу данными
            for video in self.ready_videos:
                # Форматируем размер файла
                if video.file_size:
                    file_size_mb = video.file_size / (1024 * 1024)
                    size_str = f"{file_size_mb:.1f} MB"
                else:
                    size_str = "Неизвестно"

                self.tree.insert(
                    "",
                    "end",
                    values=(
                        video.filename,
                        '/'.join(video.tags) if video.tags else "Нет отметок",
                        size_str,
                        video.created_at.strftime('%Y-%m-%d %H:%M'),
                        video.file_path,
                    )
                )

    def play_selected_video(self, event=None):
        """Запускает выбранное видео"""
        selection = self.tree.selection()

        with self.controller.db_context as session:
            ready_videos = [v for v in VideoFile.get_all(session) if not v.is_noted]
            if not selection or not ready_videos:
                messagebox.showwarning("Предупреждение", "Выберите видео для воспроизведения")
                return

            # Получаем данные выбранного элемента
            item = self.tree.item(selection[0])
            values = item['values']

            if len(values) < 5 or values[0] == "Нет готовых для обзора видео":
                messagebox.showwarning("Предупреждение", "Выберите корректное видео для воспроизведения")
                return

            # Находим соответствующее видео по пути к файлу
            file_path = values[4]  # Путь к файлу находится в 5-й колонке (индекс 4)
            selected_video = None

            for video in ready_videos:
                if video.file_path == file_path:
                    selected_video = video
                    break

            if not selected_video:
                messagebox.showerror("Ошибка", "Не удалось найти выбранное видео")
                return

        # Проверяем, существует ли файл
        if not Path(file_path).exists():
            messagebox.showerror("Ошибка", f"Файл не найден: {file_path}")
            return

        start_time = time.time()

        # Создаем callback для обновления данных
        def on_notes_close():
            # Используем after для выполнения в основном потоке GUI
            self.controller.root.after(100, self.refresh_data)

        def player_thread():
            # Сначала открываем видео и ждем его завершения
            process = open_windows_player_and_wait_with_process(file_path)
            try:
                process.wait()  # Ждем пока пользователь не закроет видео
            except:
                pass
            
            # После закрытия видео открываем окно заметок
            def show_notes_app():
                app = OverlayNotesApp(
                    self.controller.db_context,
                    WindowsPath(file_path),
                    start_time=start_time,
                    on_close_callback=on_notes_close
                )
                app.run()
            
            # Запускаем окно заметок в основном потоке
            self.controller.root.after(0, show_notes_app)

        t = threading.Thread(target=player_thread, daemon=True)
        t.start()


class WatchedVideosFrame(Frame):
    """Фрейм для отсмотренных видео"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.setup_ui()

    def setup_ui(self):
        # Заголовок
        title_label = ttk.Label(self, text="Отсмотренные видео",
                                font=("Arial", 14, "bold"))
        title_label.pack(pady=10)

        # Фрейм для таблицы
        table_frame = Frame(self)
        table_frame.pack(fill=BOTH, expand=True, padx=20, pady=10)

        columns = ("Название", "Отметки", "Дата получения", "Дата обработки", "Путь к файлу")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="none")

        for col in columns:
            self.tree.heading(col, text=col)
            if col in ("Путь к файлу",):
                self.tree.column(col, width=200)
            elif col in ("Дата получения", "Дата обработки"):
                self.tree.column(col, width=100)
            else:
                self.tree.column(col, width=150)

        # Отключаем возможность выделения и взаимодействия
        self.tree.configure(selectmode="none")
        self.tree.bind("<Button-1>", lambda e: "break")
        self.tree.bind("<Double-Button-1>", lambda e: "break")
        self.tree.bind("<ButtonRelease-1>", lambda e: "break")
        self.tree.bind("<Key>", lambda e: "break")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Фрейм для кнопок
        btn_frame = Frame(self)
        btn_frame.pack(pady=10)

        btn_back = ttk.Button(btn_frame, text="Назад",
                              command=lambda: self.controller.show_frame("MainMenuFrame"))
        btn_back.pack(side=LEFT, padx=5)

    def refresh_data(self):
        """Обновляет таблицу отсмотренных видео"""
        # Очищаем таблицу
        for item in self.tree.get_children():
            self.tree.delete(item)

        with self.controller.db_context as session:
            watched_videos = [v for v in VideoFile.get_all(session) if v.is_noted]

            if not watched_videos:
                # Добавляем информационную строку
                self.tree.insert("", "end", values=("Нет отсмотренных видео", "", ""))
                return

            # Заполняем таблицу данными
            for video in watched_videos:
                self.tree.insert(
                    "",
                    "end",
                    values=(
                        video.filename,
                        '/'.join(video.tags),
                        video.created_at.strftime('%Y-%m-%d %H:%M'),
                        video.updated_at.strftime('%Y-%m-%d %H:%M'),
                        video.file_path,
                    )
                )


class CutFilmsFrame(Frame):
    """Фрейм для нарезанных видео"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.setup_ui()

    def setup_ui(self):
        # Заголовок
        title_label = ttk.Label(self, text="Нарезанные видео",
                                font=("Arial", 14, "bold"))
        title_label.pack(pady=10)

        # Фрейм для таблицы
        table_frame = Frame(self)
        table_frame.pack(fill=BOTH, expand=True, padx=20, pady=10)

        columns = ("ID", "Исходное видео", "Имя файла", "Время начала", "Время конца", "Размер", "Путь к файлу")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="extended")

        for col in columns:
            self.tree.heading(col, text=col)
            if col == "Путь к файлу":
                self.tree.column(col, width=250)
            elif col == "Исходное видео":
                self.tree.column(col, width=200)
            elif col == "Имя файла":
                self.tree.column(col, width=180)
            elif col in ("Время начала", "Время конца"):
                self.tree.column(col, width=100)
            elif col == "Размер":
                self.tree.column(col, width=80)
            else:
                self.tree.column(col, width=50)

        # Добавляем возможность выделения для воспроизведения
        self.tree.bind("<Double-Button-1>", self.play_selected_cut_film)

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Фрейм для кнопок
        btn_frame = Frame(self)
        btn_frame.pack(pady=10)

        btn_play = ttk.Button(btn_frame, text="Воспроизвести выбранное",
                              command=self.play_selected_cut_film)
        btn_play.pack(side=LEFT, padx=5)

        btn_open_folder = ttk.Button(btn_frame, text="Открыть папку с файлом",
                                     command=self.open_file_folder)
        btn_open_folder.pack(side=LEFT, padx=5)

        btn_back = ttk.Button(btn_frame, text="Назад",
                              command=lambda: self.controller.show_frame("MainMenuFrame"))
        btn_back.pack(side=LEFT, padx=5)

    def refresh_data(self):
        """Обновляет таблицу нарезанных видео"""
        # Очищаем таблицу
        for item in self.tree.get_children():
            self.tree.delete(item)

        with self.controller.db_context as session:
            cut_films = session.query(CutFilm).join(VideoFile).all()

            if not cut_films:
                # Добавляем информационную строку
                self.tree.insert("", "end", values=("", "Нет нарезанных видео", "", "", "", "", ""))
                return

            # Заполняем таблицу данными
            for cut_film in cut_films:
                # Форматируем размер файла
                file_size_mb = cut_film.file_size / (1024 * 1024)
                size_str = f"{file_size_mb:.1f} MB"

                self.tree.insert(
                    "",
                    "end",
                    values=(
                        cut_film.id,
                        cut_film.video_file.filename,
                        cut_film.file_name,
                        cut_film.start_time.strftime('%H:%M:%S'),
                        cut_film.end_time.strftime('%H:%M:%S'),
                        size_str,
                        cut_film.file_path,
                    )
                )

    def play_selected_cut_film(self, event=None):
        """Воспроизводит выбранный нарезанный фильм"""
        selection = self.tree.selection()
        if not selection:
            messagebox.showwarning("Предупреждение", "Выберите видео для воспроизведения")
            return

        # Получаем данные выбранного элемента
        item = self.tree.item(selection[0])
        values = item['values']

        if len(values) < 7 or not values[0]:  # Проверяем, что это не информационная строка
            messagebox.showwarning("Предупреждение", "Выберите корректное видео для воспроизведения")
            return

        file_path = values[6]  # Путь к файлу находится в 7-й колонке (индекс 6)

        # Проверяем, существует ли файл
        if not Path(file_path).exists():
            messagebox.showerror("Ошибка", f"Файл не найден: {file_path}")
            return

        # Запускаем видео
        try:
            threading.Thread(
                target=lambda: open_windows_player_and_wait_with_process(file_path),
                daemon=True
            ).start()
        except Exception as e:
            messagebox.showerror("Ошибка воспроизведения", f"Не удалось запустить видео: {str(e)}")

    def open_file_folder(self):
        """Открывает папку с выбранным файлом"""
        selection = self.tree.selection()
        if not selection:
            messagebox.showwarning("Предупреждение", "Выберите видео")
            return

        # Получаем данные выбранного элемента
        item = self.tree.item(selection[0])
        values = item['values']

        if len(values) < 7 or not values[0]:  # Проверяем, что это не информационная строка
            messagebox.showwarning("Предупреждение", "Выберите корректное видео")
            return

        file_path = Path(values[6]).parent  # Путь к файлу находится в 7-й колонке (индекс 6)

        # Проверяем, существует ли файл
        if not file_path.exists():
            messagebox.showerror("Ошибка", f"Файл не найден: {file_path}")
            return

        # Открываем папку с файлом в проводнике Windows
        try:
            subprocess.run(["explorer", "/select,", str(file_path)], check=False)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось открыть папку: {str(e)}")


class NotesTableFrame(Frame):
    """Фрейм для таблицы с отнотированными фильмами"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.setup_ui()

    def setup_ui(self):
        # Заголовок
        title_label = ttk.Label(self, text="Таблица отнотированных фильмов",
                                font=("Arial", 14, "bold"))
        title_label.pack(pady=10)

        # Фрейм для таблицы
        table_frame = Frame(self)
        table_frame.pack(fill=BOTH, expand=True, padx=20, pady=10)

        columns = ("ID", "Название", "Файл заметок", "Размер", "Дата создания")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="none")

        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=150)

        # Отключаем возможность выделения и взаимодействия
        self.tree.configure(selectmode="none")
        self.tree.bind("<Button-1>", lambda e: "break")
        self.tree.bind("<Double-Button-1>", lambda e: "break")
        self.tree.bind("<ButtonRelease-1>", lambda e: "break")
        self.tree.bind("<Key>", lambda e: "break")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Фрейм для кнопок
        btn_frame = Frame(self)
        btn_frame.pack(pady=10)

        btn_back = ttk.Button(btn_frame, text="Назад",
                              command=lambda: self.controller.show_frame("MainMenuFrame"))
        btn_back.pack(side=LEFT, padx=5)

    def refresh_data(self):
        """Обновляет таблицу файлов с заметками"""
        # Очищаем таблицу
        for item in self.tree.get_children():
            self.tree.delete(item)

        if not NOTE_DIR.exists():
            self.tree.insert("", "end", values=("Ошибка", f"Папка не найдена: {NOTE_DIR}", "", "", ""))
            return

        notes_files = list(NOTE_DIR.glob("*.notes.txt"))
        if not notes_files:
            self.tree.insert("", "end", values=("", "Нет файлов с заметками", "", "", ""))
            return

        # Заполняем таблицу данными
        for note_file in notes_files:
            try:
                # Парсим имя файла: {video_id}_{video_name}_{count}.notes.txt
                parts = note_file.stem.split('_')
                if len(parts) >= 3 and parts[0].isdigit():
                    video_id = parts[0]
                    video_name = '_'.join(parts[1:-1])  # все части между ID и счетчиком
                    file_size = f"{note_file.stat().st_size} байт"
                    creation_date = datetime.datetime.fromtimestamp(note_file.stat().st_ctime).strftime(
                        '%Y-%m-%d %H:%M')

                    self.tree.insert("", "end", values=(video_id, video_name, note_file.name, file_size, creation_date))
            except Exception as e:
                print(f"Ошибка обработки файла {note_file}: {e}")


def main():
    # Настройка Tkinter для Windows
    setup_tk_env_windows()

    try:
        # Создаем и запускаем главное приложение
        app = MainApplication()
        app.run()
    except Exception as e:
        print("Не удалось инициализировать приложение.", file=sys.stderr)
        print(f"Ошибка: {e}", file=sys.stderr)
        print("Проверьте, что Tcl/Tk установлен и доступны файлы init.tcl/tk.tcl.", file=sys.stderr)
        print("Подсказка: должны существовать каталоги, похожие на:", file=sys.stderr)
        print(f"  {os.path.join(sys.base_prefix, 'tcl', 'tcl8.6')}", file=sys.stderr)
        print(f"  {os.path.join(sys.base_prefix, 'tcl', 'tk8.6')}", file=sys.stderr)
        print("Также можно явно проставить переменные окружения TCL_LIBRARY и TK_LIBRARY.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    # Скрипт ориентирован на Windows
    main()
