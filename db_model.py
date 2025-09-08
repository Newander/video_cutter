from datetime import datetime
from pathlib import Path
from typing import Literal, Self

from sqlalchemy import Boolean, Column, create_engine, DateTime, ForeignKey, Integer, JSON, String, Time
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import declarative_base, relationship, Session, sessionmaker

from constant import DB_NAME

# Базовый класс для всех моделей
Base = declarative_base()


class BaseAbstract(Base):
    __abstract__ = True

    @classmethod
    def get_all(cls, session: Session) -> list[Self]:
        result = session.query(cls).all()
        return list(result)

    @classmethod
    def clean(cls, session: Session) -> int:
        """ Remove all records"""
        result = session.query(cls).delete()
        return result


class VideoFile(BaseAbstract):
    """Модель для хранения информации о видеофайлах"""
    __tablename__ = 'video_file'

    id = Column(Integer, primary_key=True, autoincrement=True)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False, unique=True)
    file_size = Column(Integer)  # размер в байтаx
    tags = Column(MutableList.as_mutable(JSON), default=list)

    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    is_noted = Column(Boolean, default=False)
    is_processed = Column(Boolean, default=False)

    cut_films = relationship(
        'CutFilm',
        back_populates='video_file',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return (f"<VideoFile(id={self.id}, "
                f"filename='{self.filename}', "
                f"size={self.file_size}, "
                f"tags={','.join(self.tags)})>")

    @classmethod
    def add(
            cls, session: Session, filename: str, file_path: Path, file_size: int, tags: list[str]
    ) -> None:
        """Добавление нового видеофайла"""
        session.add(
            cls(
                filename=filename,
                file_path=str(file_path),
                file_size=file_size,
                tags=tags
            )
        )

    def fmt_file_size(self, amount: Literal["MB", "GB"]) -> str:
        corrected_size = self.file_size / {"MB": 2 ** 20, "GB": 2 ** 30}[amount]
        return f"{corrected_size:.2f} {amount}"


class CutFilm(BaseAbstract):
    """Нарезанные видеоролики, готовые до транспортации"""
    __tablename__ = 'cut_film'

    id = Column(Integer, primary_key=True, autoincrement=True)

    video_file_id = Column(Integer, ForeignKey('video_file.id'), nullable=False)
    video_file = relationship('VideoFile', back_populates='cut_films')

    start_time = Column(Time, nullable=False)  # "HH:MM:SS[.ffffff]"
    end_time = Column(Time, nullable=False)
    file_path = Column(String, nullable=False)
    file_name = Column(String, nullable=False)
    file_size = Column(Integer, nullable=False)

    def __repr__(self):
        return f"<CutFilm(id={self.id}, source='{self.video_file}')>"


class DatabaseContextManager:
    """
    Контекстный менеджер для SQLAlchemy-сессий.
    - Создает сессию при входе.
    - Делает commit при отсутствии исключений.
    - Делает rollback при исключениях.
    - Всегда закрывает сессию.
    Пример:
        with DatabaseContextManager(session_factory) as session:
            session.add(obj)
            # commit произойдет автоматически при выходе
    """

    def __init__(self):
        self.engine = create_engine(
            f'sqlite:///{DB_NAME}',
            echo=False,  # Установите True для отладки SQL запросов
        )
        self.session_factory = sessionmaker(bind=self.engine)
        self.session = None

    def __enter__(self):
        self.session = self.session_factory()
        return self.session

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.session.commit()
            else:
                self.session.rollback()
        finally:
            self.session.close()
        # Не подавляем исключения
        return False

    def init_database(self, *, drop_before: bool = False) -> None:
        """Инициализация базы данных"""
        print('Connecting DB...')
        self.engine.connect()
        if drop_before:
            Base.metadata.drop_all(self.engine)

        # Создаем все таблицы
        Base.metadata.create_all(self.engine)
        print(f"База данных инициализирована: {DB_NAME}")
