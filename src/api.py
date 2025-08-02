from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List
import asyncio
from openai import OpenAI
from dotenv import load_dotenv
import os
import logging
from datetime import datetime
import uvicorn
from websearcher import WebSearcher
from RAG import recursive_rag

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Get API keys
OPEN_ROUTER_API_KEY = os.getenv("OPEN_ROUTER_API_KEY")
SERPAPI_KEY = os.getenv("SERPAPI_KEY")

if not OPEN_ROUTER_API_KEY:
    raise ValueError("OPEN_ROUTER_API_KEY not found in environment variables")

# Initialize FastAPI app
app = FastAPI(
    title="Profile Summary Generator API",
    description="Generate comprehensive profile summaries using AI (via OpenRouter)",
    version="1.0.0"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize OpenRouter (OpenAI) client
openrouter_client = OpenAI(
    api_key=OPEN_ROUTER_API_KEY,
    base_url="https://openrouter.ai/api/v1"
)

# Pydantic models
class ProfileRequest(BaseModel):
    name: str
    organization: Optional[str] = None
    position: Optional[str] = None
    background: Optional[str] = None
    education: Optional[str] = None
    political_history: Optional[str] = None
    additional_info: Optional[str] = None

class ProfileResponse(BaseModel):
    success: bool
    profile_summary: Optional[str] = None
    sources: Optional[str] = None
    timestamp: str
    error: Optional[str] = None
    search_content: Optional[str] = None

class SearchRequest(BaseModel):
    query: str
    include_web_search: bool = True


# Initialize web searcher
web_searcher = WebSearcher()

def generate_profile_summary(profile_data: ProfileRequest, search_content: str = "") -> str:
    """Generate a comprehensive profile summary using OpenRouter (via OpenAI)"""
    
    # Build the profile information
    profile_info = f"""
    Name: {profile_data.name}
    Organization: {profile_data.organization or 'Not specified'}
    Position: {profile_data.position or 'Not specified'}
    Background: {profile_data.background or 'Not specified'}
    Education: {profile_data.education or 'Not specified'}
    Political History: {profile_data.political_history or 'Not specified'}
    Additional Information: {profile_data.additional_info or 'Not specified'}
    """
    
    if search_content:
        profile_info += f"\n\nWeb Search Results:\n{search_content}"
    
    # The system content can be used to set context if you want
    system_content = "You are a professional assistant that generates structured profile summaries."
    
    prompt = f"""Generate a comprehensive professional profile summary based on the following information:

{profile_info}

Please create a detailed profile that includes:

1. **Executive Summary**: A brief overview of the person's current role and significance
2. **Professional Background**: Career history, key positions, and achievements
3. **Education & Qualifications**: Educational background and relevant credentials
4. **Political/Public Service History**: Any political involvement or public service roles
5. **Key Accomplishments**: Notable achievements and contributions
6. **Current Focus**: Present activities and responsibilities
7. **Public Presence**: Media appearances, publications, or public statements

Guidelines:
- Be objective and factual
- Structure the information clearly
- Highlight key insights and important details
- If information is limited, note what is available and what might need further research
- Maintain a professional tone throughout
"""
    
    try:
        chat_response = openrouter_client.chat.completions.create(
            model="qwen/qwen3-14b:free",
            messages=[
                {"role": "system", "content": system_content},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=4000
        )
        return chat_response.choices[0].message.content
    except Exception as e:
        logger.error(f"Error generating profile summary: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error generating summary: {str(e)}")

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Profile Summary Generator API",
        "version": "1.0.0",
        "endpoints": {
            "generate_profile": "/generate-profile",
            "search_and_generate": "/search-and-generate",
            "health": "/health"
        }
    }

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "openrouter_api_available": bool(OPEN_ROUTER_API_KEY)
    }

@app.post("/generate-profile", response_model=ProfileResponse)
async def generate_profile(profile_request: ProfileRequest):
    """Generate a profile summary from provided information"""
    try:
        logger.info(f"Generating profile for: {profile_request.name}")
        
        # Generate the profile summary
        summary = generate_profile_summary(profile_request)
        
        return ProfileResponse(
            success=True,
            profile_summary=summary,
            timestamp=datetime.now().isoformat(),
        )
        
    except Exception as e:
        logger.error(f"Error in generate_profile: {str(e)}")
        return ProfileResponse(
            success=False,
            error=str(e),
            timestamp=datetime.now().isoformat()
        )

@app.post("/search-and-generate", response_model=ProfileResponse)
async def search_and_generate_profile(search_request: SearchRequest):
    """Search for information and generate a profile summary"""
    try:
        logger.info(f"Searching and generating profile for: {search_request.query}")
        
        search_content = ""
        sources = ""
        
        if search_request.include_web_search:
            # Perform web search
            try:
                search_result = await web_searcher.search_company_info(search_request.query)
                search_content = search_result.get('content', '')
                
                # Format sources
                if search_result.get('articles'):
                    sources = "\n".join([
                        f"- {article['source']}: {article['url']}" 
                        for article in search_result['articles']
                    ])
                    
            except Exception as search_error:
                logger.warning(f"Web search failed: {str(search_error)}")
                search_content = f"Web search unavailable for {search_request.query}"
        
        # Create a basic profile request from search query
        profile_request = ProfileRequest(
            name=search_request.query,
            additional_info="Information gathered from web search"
        )
        
        # Generate profile summary with search content
        summary = generate_profile_summary(profile_request, search_content)
        
        return ProfileResponse(
            success=True,
            profile_summary=summary,
            sources=sources,
            timestamp=datetime.now().isoformat(),
            search_content=search_content
        )
        
    except Exception as e:
        logger.error(f"Error in search_and_generate_profile: {str(e)}")
        return ProfileResponse(
            success=False,
            error=str(e),
            timestamp=datetime.now().isoformat(),
            search_content=search_content
        )

class QARequest(BaseModel):
    question: str = Field(..., min_length=1)
    subsection: Optional[str] = Field(None, min_length=1, description="Section to search in")

class QAResponse(BaseModel):
    answer: str
    contexts: List[str]

@app.post("/qa_recursive_rag/", response_model=QAResponse)
async def qa_rag(req: QARequest):
    """FastAPI endpoint: recursive RAG QA."""
    answer, contexts = await recursive_rag(req.question)  # Ensure we have a synchronous answer as well
    if not contexts:
        raise HTTPException(status_code=404, detail="No contexts found")
    return QAResponse(answer=answer, contexts=contexts)

if __name__ == "__main__":
    # uvicorn entrypoint
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
