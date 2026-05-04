"""All Pydantic request/response models for Deipneus API."""
from pydantic import BaseModel
from typing import Optional, List

class ItemCreate(BaseModel):
    name: str
    description: str = ""
    parent_id: Optional[int] = None
    tags: str = ""
    quantity: int = 1
    unit: str = ""
    item_type: str = "item"
    scanned_name: Optional[str] = None

class ItemUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    parent_id: Optional[int] = None
    tags: Optional[str] = None
    quantity: Optional[int] = None
    unit: Optional[str] = None
    item_type: Optional[str] = None

class ItemMove(BaseModel):
    new_parent_id: Optional[int] = None

class IngredientIn(BaseModel):
    name: str
    quantity: str = ""
    unit: str = ""
    optional: bool = False

class RecipeCreate(BaseModel):
    name: str
    category: str = ""
    prep_time: str = ""
    cook_time: str = ""
    cook_temp: str = ""
    servings: str = ""
    instructions: str = ""
    notes: str = ""
    source: str = ""
    ingredients: Optional[List[IngredientIn]] = None

class RecipeUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    prep_time: Optional[str] = None
    cook_time: Optional[str] = None
    cook_temp: Optional[str] = None
    servings: Optional[str] = None
    instructions: Optional[str] = None
    notes: Optional[str] = None
    source: Optional[str] = None
    ingredients: Optional[List[IngredientIn]] = None

class VisionExtractRequest(BaseModel):
    image_base64: str

class BookCreate(BaseModel):
    name: str
    description: str = ""

class SectionCreate(BaseModel):
    name: str = ""

class BookUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None

class SectionUpdate(BaseModel):
    name: str

class AliasIn(BaseModel):
    alias: str
    item_id: int

class AliasUpdate(BaseModel):
    alias: str

class VariantCreateRequest(BaseModel):
    target_diet: str
