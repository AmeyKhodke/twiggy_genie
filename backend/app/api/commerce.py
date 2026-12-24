from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database import get_db
from app.models import User
from app.schemas.commerce import (
    AddToCartRequest,
    CartOut,
    MenuOut,
    OrderOut,
    PlaceOrderRequest,
    PreviewOrderRequest,
    PreviewOrderOut,
    RestaurantOut,
    SearchRestaurantsRequest,
)
from app.services import commerce_service

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants/search", response_model=list[RestaurantOut])
def search_restaurants(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    min_rating: float | None = Query(default=None),
    max_price: float | None = Query(default=None),
    max_eta_minutes: int | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    req = SearchRestaurantsRequest(
        query=query,
        city=city,
        cuisine=cuisine,
        veg_only=veg_only,
        min_rating=min_rating,
        max_price=max_price,
        max_eta_minutes=max_eta_minutes,
        limit=limit,
    )
    return commerce_service.search_restaurants(db, current_user, req)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuOut)
def get_menu(
    restaurant_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return commerce_service.get_menu(db, restaurant_id, current_user)


@router.get("/cart", response_model=CartOut)
def view_cart(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return commerce_service.view_cart(db, current_user)


@router.post("/cart/items", response_model=CartOut)
def add_to_cart(
    payload: AddToCartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return commerce_service.add_to_cart(db, current_user, payload)


@router.delete("/cart", response_model=dict)
def clear_cart(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return commerce_service.clear_cart(db, current_user)


@router.post("/orders/preview", response_model=PreviewOrderOut)
def preview_order(
    payload: PreviewOrderRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    max_eta = payload.max_eta_minutes if payload else None
    return commerce_service.preview_order(db, current_user, max_eta_minutes=max_eta)


@router.post("/orders/place", response_model=OrderOut)
def place_order(
    payload: PlaceOrderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return commerce_service.place_order(db, current_user, payload.confirmation_id, payload.budget_confirmed, payload.max_eta_minutes)


@router.get("/orders/{order_id}", response_model=OrderOut)
def track_order(
    order_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return commerce_service.get_order(db, current_user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return commerce_service.cancel_order(db, current_user, order_id)
