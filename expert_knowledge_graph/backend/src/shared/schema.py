from pydantic import BaseModel, Field
from typing import List, Optional

class Role(BaseModel):
    title_raw: str = Field(..., description="The exact job title as written in the resume")
    company_raw: str = Field(..., description="The company name as written")
    start_date: str = Field(..., description="ISO 8601 format YYYY-MM or YYYY")
    end_date: Optional[str] = Field(None, description="ISO 8601 format, or 'Present'")
    description_bullets: List[str] = Field(..., description="List of bullet points describing responsibilities and achievements")

class CandidateProfile(BaseModel):
    full_name: str
    email: Optional[str] = None
    summary: str = Field(..., description="A short professional summary extracted or synthesized")
    roles: List[Role]
    skills: List[str] = Field(..., description="List of technical or functional skills")
    
    # Validation helper to ensure strict schema compliance
    class Config:
        extra = "forbid"