#Responsible for defining schemas for Workstation endpoints

import uuid

from pydantic import BaseModel, Field

class WorkStationCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)

class WorkStationUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)

class WorkStationResponse(BaseModel):
    id: uuid.UUID
    name: str

    model_config = {"from_attributes": True}