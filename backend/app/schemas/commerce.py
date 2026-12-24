from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


OrderStatus = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str | None = None
    lat: float
    lng: float
    rating: float
    open_hours: str | None = None
    is_open: bool
    price_band: int
    eta_minutes: int | None = None


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: float
    prep_minutes: int
    rating: float


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]


class SearchRestaurantsRequest(BaseModel):
    query: str | None = None
    city: str | None = None
    cuisine: str | None = None
    veg_only: bool = False
    min_rating: float | None = None
    max_price: float | None = None  # dish/meal price cap filter
    max_eta_minutes: int | None = None
    limit: int = Field(default=10, ge=1, le=50)


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class UpdateCartItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(ge=0, le=20)


class CartItemOut(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    quantity: int
    unit_price: float
    line_total: float
    veg_type: str
    jain_friendly: bool = False
    allergens: list[str]


class CartOut(BaseModel):
    cart_id: str | None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartItemOut]
    item_count: int
    subtotal: float


class PreviewOrderRequest(BaseModel):
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)


class PreviewOrderOut(BaseModel):
    confirmation_id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemOut]
    subtotal: float
    eta_minutes: int
    expires_at: datetime
    requires_budget_confirmation: bool = False
    budget_warning: str | None = None
    max_eta_minutes: int | None = None
    message: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    budget_confirmed: bool = False
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float


class OrderStatusEventOut(BaseModel):
    status: str
    note: str | None = None
    created_at: datetime


class OrderOut(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str | None = None
    status: str
    status_progress: int = 0
    total: float
    eta_minutes: int | None = None
    remaining_eta_minutes: int | None = None
    estimated_delivery_at: datetime | None = None
    is_terminal: bool = False
    confirmation_id: str
    items: list[OrderItemOut]
    events: list[OrderStatusEventOut] = []
    created_at: datetime
    updated_at: datetime
