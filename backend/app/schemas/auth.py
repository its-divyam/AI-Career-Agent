from pydantic import BaseModel, EmailStr, Field


class AuthSignup(BaseModel):
    email: EmailStr
    # 8–72 bytes: bcrypt's effective limit (longer inputs are truncated by
    # some versions and rejected by bcrypt>=5), so enforce it up front
    # instead of letting the hash call fail (security.md §2).
    password: str = Field(min_length=8, max_length=72)


class AuthLogin(BaseModel):
    email: EmailStr
    password: str  # no policy on login — old accounts must keep working


class AuthResponse(BaseModel):
    user_id: str
    email: str
    access_token: str
    token_type: str = "bearer"
