"""
app/api/schemas.py — Pydantic models untuk request/response
"""

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class F0Method(str, Enum):
    RMVPE   = "rmvpe"
    HARVEST = "harvest"
    CREPE   = "crepe"
    PM      = "pm"


class OutputFormat(str, Enum):
    WAV  = "wav"
    MP3  = "mp3"
    BOTH = "both"


class ConversionRequest(BaseModel):
    """Parameter yang bisa di-override saat submit job."""
    pitch:          int        = Field(default=0,    ge=-12, le=12,   description="Transpose semitones")
    f0_method:      F0Method   = Field(default=F0Method.RMVPE,         description="Pitch extraction method")
    index_rate:     float      = Field(default=0.75, ge=0.0, le=1.0,  description="Index rate")
    filter_radius:  int        = Field(default=3,    ge=1,   le=7,    description="Median filter radius")
    rms_mix_rate:   float      = Field(default=0.25, ge=0.0, le=1.0,  description="RMS mix rate")
    protect:        float      = Field(default=0.33, ge=0.0, le=0.5,  description="Consonant protection")
    chunk_duration: int        = Field(default=30,   ge=5,   le=300,  description="Chunk duration seconds")
    output_format:  OutputFormat = Field(default=OutputFormat.BOTH,   description="Output format")
    output_name:    Optional[str] = Field(default=None, description="Output filename (without extension)")


class JobResponse(BaseModel):
    """Response saat job dibuat."""
    job_id:  str
    message: str


class ProgressResponse(BaseModel):
    """Progress polling response."""
    job_id:        str
    status:        str
    percent:       float
    stage:         str
    current_chunk: int
    total_chunks:  int
    elapsed:       str
    eta:           str
    error:         Optional[str]
    output_wav:    Optional[str]
    output_mp3:    Optional[str]


class ErrorResponse(BaseModel):
    """Standard error response."""
    error:   str
    detail:  Optional[str] = None
