import time
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.document import TenantSettings, Document, Admin
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    RetrievedChunk,
    SourceCitation,
    PublicChatRequest,
)
from app.modules.retrieval import retriever
from app.modules.prompt import prompt_assembler
from app.modules.llm import llm_generator
from app.modules.local_llm import local_llm_generator
from app.modules.moderation import check_content
from app.modules.suggestions import generate_suggestions
from app.utils.logger import logger

router = APIRouter(prefix="/chat", tags=["Chat"])


async def get_tenant_settings_db(tenant_id: str, db: AsyncSession) -> TenantSettings:
    """Get tenant settings from database, create defaults if not exist."""
    result = await db.execute(
        select(TenantSettings).where(TenantSettings.tenant_id == tenant_id)
    )
    settings = result.scalar_one_or_none()
    
    if not settings:
        # Check if tenant exists first
        admin_result = await db.execute(
            select(Admin).where(Admin.tenant_id == tenant_id)
        )
        admin = admin_result.scalar_one_or_none()
        if not admin:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Tenant not found: {tenant_id}"
            )
        
        # Create default settings
        settings = TenantSettings(tenant_id=tenant_id)
        db.add(settings)
        await db.commit()
        await db.refresh(settings)
    
    return settings


async def generate_response(
    question: str,
    tenant_id: str,
    settings: TenantSettings,
    top_k: int = 5,
    use_hybrid: bool = False,
    enable_web_search: bool = False
) -> tuple:
    """Generate a response using tenant's model settings."""
    
    # Step 1: Retrieve relevant chunks using tenant settings
    retrieved = retriever.retrieve(
        query=question,
        tenant_id=tenant_id,
        top_k=settings.top_k_chunks,
        use_hybrid=use_hybrid,
        relevance_threshold=settings.relevance_threshold
    )
    
    # Step 1.5: Web search if enabled and allowed by admin
    web_results = []
    if enable_web_search and getattr(settings, 'allow_web_search', True):
        from app.modules.web_search import web_searcher
        web_results = await web_searcher.search_async(question, max_results=5)
    
    # Step 2: Assemble prompt with custom prompts (use prompt.py defaults if empty)
    custom_system_prompt = settings.system_prompt.strip() if settings.system_prompt else None
    custom_no_context_prompt = settings.no_context_prompt.strip() if settings.no_context_prompt else None
    
    prompt = prompt_assembler.assemble(
        query=question,
        retrieved_chunks=retrieved,
        system_prompt=custom_system_prompt or None,  # Pass None if empty to use prompt.py defaults
        no_context_prompt=custom_no_context_prompt or None,
        conversation_history=None,  # Removed session-based history
        web_results=web_results
    )
    
    # Step 3: Generate using appropriate model
    if settings.model_type == "local":
        # Use local model
        if not local_llm_generator.is_available:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Local LLM not available"
            )
        
        messages = prompt_assembler.format_for_groq(prompt)  # Same format works
        response_text = local_llm_generator.generate(
            model_key=settings.local_model,
            messages=messages,
            temperature=settings.temperature,
            max_new_tokens=settings.max_new_tokens,
            top_p=settings.top_p,
            top_k=settings.top_k,
            repetition_penalty=settings.repetition_penalty
        )
        model_used = f"local:{settings.local_model}"
        
    else:
        # Use API model (Groq)
        messages = prompt_assembler.format_for_groq(prompt)
        llm_response = llm_generator.generate(
            messages,
            model=settings.api_model,
            temperature=settings.temperature,
            max_tokens=settings.max_new_tokens
        )
        response_text = llm_response["content"]
        model_used = llm_response["model"]
    
    return response_text, retrieved, model_used, web_results


# ============================================================================ 
# Public Chat Endpoints (No Auth Required)
# ============================================================================

@router.post("/public", response_model=ChatResponse)
async def public_chat(
    request: PublicChatRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Public chat endpoint - no authentication required.
    Uses tenant_id to determine which documents and settings to use.
    """
    start_time = time.time()
    
    logger.info(f"Public chat for tenant {request.tenant_id}: {request.question[:50]}...")
    
    try:
        # Get tenant settings
        settings = await get_tenant_settings_db(request.tenant_id, db)
        
        # Check content moderation on user input
        moderation_flagged = False
        moderation_reason = None
        is_flagged, flag_reason = check_content(request.question, request.tenant_id)
        if is_flagged:
            moderation_flagged = True
            moderation_reason = flag_reason
            response_text = "I'm sorry, but I can't respond to that type of message. Please rephrase your question."
            retrieved = []
            model_used = "moderation"
            web_results = []
        else:
            # Generate response
            response_text, retrieved, model_used, web_results = await generate_response(
                question=request.question,
                tenant_id=request.tenant_id,
                settings=settings,
                use_hybrid=False,
                enable_web_search=request.enable_web_search
            )
        
        # Build source citations from retrieved chunks
        source_citations = [
            SourceCitation(
                document_id=chunk.document_id,
                chunk_index=chunk.chunk_index,
                filename=chunk.source_filename,
                excerpt=chunk.content[:150] + "..." if len(chunk.content) > 150 else chunk.content
            )
            for chunk in retrieved[:5]  # Limit to top 5 sources
        ] if retrieved else None
        
        # Generate suggested follow-up questions
        context_snippets = [chunk.content for chunk in retrieved[:3]] if retrieved else None
        suggested_questions = generate_suggestions(
            question=request.question,
            answer=response_text,
            context_snippets=context_snippets
        ) if not moderation_flagged else None
        
        # Format response
        chunks_response = [
            RetrievedChunk(
                content=chunk.content[:500] + "..." if len(chunk.content) > 500 else chunk.content,
                document_id=chunk.document_id,
                document_version=chunk.document_version,
                source_filename=chunk.source_filename,
                chunk_index=chunk.chunk_index,
                relevance_score=round(chunk.relevance_score, 4)
            )
            for chunk in retrieved
        ]
        
        # Return response
        total_time = (time.time() - start_time) * 1000  # Processing time
        return ChatResponse(
            answer=response_text,
            session_id="N/A",  # No session anymore
            retrieved_chunks=chunks_response,
            model_used=model_used,
            processing_time_ms=round(total_time, 2),
            source_citations=source_citations,
            suggested_questions=suggested_questions,
            moderation_flagged=moderation_flagged
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Public chat error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate response: {str(e)}"
        )


# ============================================================================ 
# Health Check
# ============================================================================

@router.get("/health")
async def health_check():
    """Health check endpoint for the chat service."""
    return {
        "status": "healthy",
        "service": "RAG Chat",
        "api_model": llm_generator.model,
        "local_llm_available": local_llm_generator.is_available
    }
