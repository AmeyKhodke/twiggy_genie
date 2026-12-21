"""FastAPI entrypoint for Twiggy Genie.

Day 1 scope: runnable skeleton with locked contract endpoints reserved.
Business logic is added in later steps; no secrets are read from source.
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(
    title="Twiggy Genie API",
    version="0.1.0",
    description="Commerce API + MCP server for Twiggy Genie.",
)


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class EvalProfile(BaseModel):
    """Required automated-test profile contract."""
    diet: str = Field(pattern=r"^(veg|jain|eggetarian|nonveg)$")
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: float = 500


class TokenResponse(BaseModel):
    token: str


class ContractStub(BaseModel):
    status: str
    detail: str


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="twiggy-genie", version="0.1.0")


@app.post("/api/eval/token", response_model=TokenResponse)
def eval_token(profile: EvalProfile) -> TokenResponse:
    """Contract placeholder.

    Step 2 replaces this with: create fresh user+profile, return signed bearer token.
    Kept callable now so the required request/response shape is locked.
    """
    raise HTTPException(status_code=501, detail="auth storage not implemented yet")


@app.api_route("/mcp", methods=["GET", "POST"])
def mcp_placeholder() -> ContractStub:
    """Reserved required MCP endpoint. Streamable HTTP server replaces this."""
    return ContractStub(status="stub", detail="MCP Streamable HTTP server not wired yet")


@app.get("/mcp/tools", response_model=list[str])
def mcp_tools() -> list[str]:
    """Lock required tool names for the eval harness / documentation."""
    return [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    ]
