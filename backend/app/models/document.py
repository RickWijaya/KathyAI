"""
SQLAlchemy models for documents, admins, and processing logs.
"""

import uuid
from datetime import datetime
from enum import Enum as PyEnum

from numpy import ufunc

from sqlalchemy import Column, String, Integer, Float, DateTime, Text, Enum, ForeignKey, Boolean, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base


class DocumentStatus(PyEnum):
    """Document processing status enum."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ModelType(PyEnum):
    """Model type enum for LLM selection."""
    API = "api"
    LOCAL = "local"


class Admin(Base):
    __tablename__ = "admins"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    tenant_id = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    documents = relationship("Document", back_populates="uploaded_by_admin")

class TenantSettings(Base):
    __tablename__ = "tenant_settings"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(100), unique=True, nullable=False, index=True)
    
    # Model Selection
    model_type = Column(String(20), default="api")
    api_model = Column(String(100), default="llama-3.3-70b-versatile")
    local_model = Column(String(100), default="tinyllama")
    
    # Generation Parameters
    temperature = Column(Float, default=0.7)
    max_new_tokens = Column(Integer, default=512)
    top_p = Column(Float, default=0.9)
    top_k = Column(Integer, default=50)
    min_p = Column(Float, default=0.0)
    repetition_penalty = Column(Float, default=1.1)
    
    # Prompt Customization
    system_prompt = Column(Text, default="")
    no_context_prompt = Column(Text, default="")
    
    # Retrieval Settings
    top_k_chunks = Column(Integer, default=5)
    relevance_threshold = Column(Float, default=0.1)
    
    # Web Search Settings
    allow_web_search = Column(Boolean, default=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f"<TenantSettings(tenant_id={self.tenant_id}, model_type={self.model_type})>"

class Document(Base):
    __tablename__ = "documents"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(100), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_type = Column(String(50), nullable=False)
    file_size = Column(Integer, nullable=False)
    file_path = Column(String(500), nullable=False)
    
    version = Column(Integer, default=1)
    status = Column(Enum(DocumentStatus), default=DocumentStatus.PENDING)
    error_message = Column(Text, nullable=True)
    
    chunk_count = Column(Integer, default=0)
    
    uploaded_by_id = Column(UUID(as_uuid=True), ForeignKey("admins.id"), nullable=False)
    uploaded_by_admin = relationship("Admin", back_populates="documents")
    
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    processed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationship to processing logs
    processing_logs = relationship("ProcessingLog", back_populates="document", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<Document(filename={self.filename}, status={self.status}, version={self.version})>"

class ProcessingLog(Base):
    __tablename__ = "processing_logs"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False)
    
    step = Column(String(100), nullable=False)
    status = Column(String(50), nullable=False)
    message = Column(Text, nullable=True)
    
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    
    document = relationship("Document", back_populates="processing_logs")
    
    def __repr__(self):
        return f"<ProcessingLog(step={self.step}, status={self.status})>"

class ChatMessage(Base):
    """Individual chat message in a session."""
    __tablename__ = "chat_messages"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    role = Column(String(20), nullable=False)  # "user" or "assistant"
    content = Column(Text, nullable=False)
    
    # Metadata for RAG responses
    chunks_used = Column(Integer, default=0)  # Number of context chunks used
    model_used = Column(String(100), nullable=True)  # Which model generated this response
    
    # Source citations (JSON array of {doc_id, chunk_index, filename, excerpt})
    source_citations = Column(JSON, nullable=True)
    
    # Suggested follow-up questions (JSON array of strings)
    suggested_questions = Column(JSON, nullable=True)
    
    # User feedback (thumbs_up, thumbs_down, or null)
    feedback = Column(String(20), nullable=True)
    
    # Content moderation
    moderation_flagged = Column(Boolean, default=False)
    moderation_reason = Column(Text, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship to chat attachments
    attachments = relationship("ChatAttachment", back_populates="message", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<ChatMessage(role={self.role}, content={self.content})>"




class AnalyticsEvent(Base):
    """Analytics event for tracking usage."""
    __tablename__ = "analytics_events"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(100), nullable=False, index=True)
    event_type = Column(String(50), nullable=False, index=True)  # chat, login, upload, etc.
    user_id = Column(UUID(as_uuid=True), nullable=True)  # Optional user reference
    event_data = Column(JSON, nullable=True)  # Additional event data (renamed from metadata)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    def __repr__(self):
        return f"<AnalyticsEvent(type={self.event_type}, tenant={self.tenant_id})>"


class ChatAttachment(Base):
    """File attachment in chat messages."""
    __tablename__ = "chat_attachments"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(UUID(as_uuid=True), ForeignKey("chat_messages.id"), nullable=False)
    filename = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_type = Column(String(50), nullable=False)  # image, pdf, txt, etc.
    file_size = Column(Integer, nullable=False)  # bytes
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship
    message = relationship("ChatMessage", back_populates="attachments")
    
    def __repr__(self):
        return f"<ChatAttachment(filename={self.filename}, message_id={self.message_id})>"

