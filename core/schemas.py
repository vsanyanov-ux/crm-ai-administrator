from pydantic import BaseModel

class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None
    business_type: str = "salon"
    cart: list | None = None # list of {"sku": int, "kol": int, "name": str}

class ResetRequest(BaseModel):
    session_id: str
