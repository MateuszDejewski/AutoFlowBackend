#Responsible for defining schemas for Workstation endpoints

import uuid

from pydantic import BaseModel, Field

class WorkstationCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)

class WorkstationUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)

class WorkstationResponse(BaseModel):
    id: uuid.UUID
    name: str

    model_config = {"from_attributes": True}