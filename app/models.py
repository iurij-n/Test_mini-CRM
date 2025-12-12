from sqlalchemy import Column, Integer, String, Boolean, ForeignKey
from sqlalchemy.orm import relationship, Mapped
from .database import Base


class Operator(Base):
    """Оператор (Может или не может получать новые обращения)"""
    __tablename__ = "operators"

    id: Mapped[int] = Column(Integer, primary_key=True, index=True)
    name: Mapped[str] = Column(String, index=True)
    is_active: Mapped[bool] = Column(Boolean, default=True)
    max_load: Mapped[int] = Column(Integer, default=5)
    assigned_contacts = relationship("Contact", back_populates="operator")
    configs = relationship("SourceOperatorConfig", back_populates="operator")


class Lead(Base):
    """Лид (Конечный клиент)"""
    __tablename__ = "leads"

    id: Mapped[int] = Column(Integer, primary_key=True, index=True)
    email: Mapped[str] = Column(String, unique=True, index=True)
    contacts = relationship("Contact", back_populates="lead")


class Source(Base):
    """Источник / Бот"""
    __tablename__ = "sources"

    id: Mapped[int] = Column(Integer, primary_key=True, index=True)
    name: Mapped[str] = Column(String, unique=True, index=True)
    configs = relationship("SourceOperatorConfig", back_populates="source")
    contacts = relationship("Contact", back_populates="source")


class SourceOperatorConfig(Base):
    """Настройка распределения: вес оператора для конкретного источника"""
    __tablename__ = "source_operator_configs"

    id: Mapped[int] = Column(Integer, primary_key=True, index=True)
    source_id: Mapped[int] = Column(Integer, ForeignKey("sources.id"))
    operator_id: Mapped[int] = Column(Integer, ForeignKey("operators.id"))
    weight: Mapped[int] = Column(Integer, default=1)
    source = relationship("Source", back_populates="configs")
    operator = relationship("Operator", back_populates="configs")


class Contact(Base):
    """Обращение / Контакт (Конкретный факт, что лид написал)"""
    __tablename__ = "contacts"

    id: Mapped[int] = Column(Integer, primary_key=True, index=True)
    lead_id: Mapped[int] = Column(Integer, ForeignKey("leads.id"))
    source_id: Mapped[int] = Column(Integer, ForeignKey("sources.id"))
    operator_id: Mapped[int | None] = Column(Integer, ForeignKey("operators.id"), nullable=True)
    is_active_load: Mapped[bool] = Column(Boolean, default=True)

    lead = relationship("Lead", back_populates="contacts")
    source = relationship("Source", back_populates="contacts")
    operator = relationship("Operator", back_populates="assigned_contacts")
