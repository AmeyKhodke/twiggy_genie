import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Cart, CartItem, Dish, Order, OrderItem, OrderPreview, OrderStatusEvent, Profile, Restaurant, User
from app.schemas.commerce import AddToCartRequest, SearchRestaurantsRequest, UpdateCartItemRequest
from app.utils.geo import estimate_eta_minutes

ACTIVE_ORDER_STATUSES = {"PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"}
TERMINAL_ORDER_STATUSES = {"DELIVERED", "CANCELLED"}
STATUS_FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
STATUS_PROGRESS = {
    "PLACED": 10,
    "ACCEPTED": 30,
    "PREPARING": 55,
    "OUT_FOR_DELIVERY": 80,
    "DELIVERED": 100,
    "CANCELLED": 0,
}
# Simulator timing (seconds) for demo; short so judges can see progress.
STATUS_DELAYS_SECONDS = {
    "PLACED": 20,
    "ACCEPTED": 40,
    "PREPARING": 60,
    "OUT_FOR_DELIVERY": 60,
}
ORDER_STREAM_POLL_SECONDS = 2.0


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _get_profile(db: Session, user: User) -> Profile:
    profile = db.get(Profile, user.id)
    if not profile:
        raise HTTPException(status_code=400, detail="User profile not found")
    return profile


def _restaurant_to_dict(r: Restaurant, eta_minutes: int | None = None) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "description": r.description,
        "lat": r.lat,
        "lng": r.lng,
        "rating": r.rating,
        "open_hours": r.open_hours,
        "is_open": r.is_open,
        "price_band": r.price_band,
        "eta_minutes": eta_minutes,
    }


def _dish_to_dict(d: Dish) -> dict:
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "name": d.name,
        "veg_type": d.veg_type,
        "jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": d.allergens or [],
        "price": float(d.price),
        "prep_minutes": d.prep_minutes,
        "rating": d.rating,
    }


def _diet_allows(diet: str, dish: Dish) -> bool:
    # diet: veg|jain|eggetarian|nonveg
    if diet == "nonveg":
        return True
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "eggetarian":
        return dish.veg_type in {"veg", "egg"}
    if diet == "jain":
        return dish.veg_type == "veg" and bool(dish.jain_friendly)
    return True


def _assert_dish_allowed_for_profile(profile: Profile, dish: Dish) -> None:
    diet = (profile.diet or "").lower()
    if not _diet_allows(diet, dish):
        raise HTTPException(status_code=400, detail=f"Dish '{dish.name}' is not allowed for diet '{profile.diet}'")

    user_allergens = {a.strip().lower() for a in (profile.allergens or []) if a.strip()}
    dish_allergens = {a.strip().lower() for a in (dish.allergens or []) if a.strip()}
    conflict = sorted(user_allergens.intersection(dish_allergens))
    if conflict:
        raise HTTPException(
            status_code=400,
            detail=f"Dish '{dish.name}' contains allergens not allowed for this user: {', '.join(conflict)}",
        )


def search_restaurants(db: Session, user: User, req: SearchRestaurantsRequest) -> list[dict]:
    profile = _get_profile(db, user)
    city = req.city or profile.city

    stmt = select(Restaurant).where(Restaurant.city == city)
    if req.cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == req.cuisine.lower())
    if req.min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= req.min_rating)
    if req.query:
        q = f"%{req.query.lower()}%"
        stmt = stmt.where(func.lower(Restaurant.name).like(q) | func.lower(Restaurant.cuisine).like(q))

    restaurants = db.scalars(stmt).all()
    results: list[dict] = []

    for r in restaurants:
        # Representative prep time: minimum dish prep at restaurant (fallback 20)
        min_prep = db.scalar(select(func.min(Dish.prep_minutes)).where(Dish.restaurant_id == r.id)) or 20
        eta = None
        if profile.lat is not None and profile.lng is not None:
            eta = estimate_eta_minutes(
                prep_minutes=int(min_prep),
                user_lat=profile.lat,
                user_lng=profile.lng,
                rest_lat=r.lat,
                rest_lng=r.lng,
            )

        if req.max_eta_minutes is not None and eta is not None and eta > req.max_eta_minutes:
            continue

        if req.max_price is not None:
            # keep restaurants that have at least one dish under max_price
            has_affordable = db.scalar(
                select(func.count()).select_from(Dish).where(Dish.restaurant_id == r.id, Dish.price <= req.max_price)
            )
            if not has_affordable:
                continue

        if req.veg_only:
            # restaurant must have at least one dish compatible with veg-only search
            has_veg = db.scalar(
                select(func.count()).select_from(Dish).where(Dish.restaurant_id == r.id, Dish.veg_type == "veg")
            )
            if not has_veg:
                continue

        results.append(_restaurant_to_dict(r, eta))

    # Sort by ETA then rating
    results.sort(key=lambda x: (x["eta_minutes"] if x["eta_minutes"] is not None else 9999, -x["rating"]))
    return results[: req.limit]


def get_menu(db: Session, restaurant_id: str, user: User | None = None) -> dict:
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")

    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.price.asc(), Dish.name.asc())).all()

    eta = None
    if user:
        profile = _get_profile(db, user)
        if profile.lat is not None and profile.lng is not None:
            min_prep = min((d.prep_minutes for d in dishes), default=20)
            eta = estimate_eta_minutes(
                prep_minutes=int(min_prep),
                user_lat=profile.lat,
                user_lng=profile.lng,
                rest_lat=restaurant.lat,
                rest_lng=restaurant.lng,
            )

    return {
        "restaurant": _restaurant_to_dict(restaurant, eta),
        "dishes": [_dish_to_dict(d) for d in dishes],
    }


def _get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart:
        return cart
    cart = Cart(user_id=user.id)
    db.add(cart)
    db.commit()
    db.refresh(cart)
    return cart


def view_cart(db: Session, user: User) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if not cart:
        return {"cart_id": None, "restaurant_id": None, "restaurant_name": None, "items": [], "item_count": 0, "subtotal": 0.0}

    rows = db.execute(
        select(CartItem, Dish, Restaurant)
        .join(Dish, Dish.id == CartItem.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.added_at.asc())
    ).all()

    items = []
    subtotal = 0.0
    for cart_item, dish, restaurant in rows:
        line_total = float(cart_item.unit_price_snapshot) * cart_item.quantity
        subtotal += line_total
        items.append(
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "restaurant_id": restaurant.id,
                "restaurant_name": restaurant.name,
                "quantity": cart_item.quantity,
                "unit_price": float(cart_item.unit_price_snapshot),
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "jain_friendly": bool(dish.jain_friendly),
                "allergens": dish.allergens or [],
            }
        )

    restaurant_name = items[0]["restaurant_name"] if items else None
    return {
        "cart_id": str(cart.id),
        "restaurant_id": cart.restaurant_id,
        "restaurant_name": restaurant_name,
        "items": items,
        "item_count": sum(i["quantity"] for i in items),
        "subtotal": round(subtotal, 2),
    }


def _upsert_cart_item(db: Session, user: User, dish_id: str, quantity: int, *, increment: bool) -> dict:
    profile = _get_profile(db, user)
    dish = db.get(Dish, dish_id)
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found")

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    if not restaurant.is_open:
        raise HTTPException(status_code=400, detail="Restaurant is closed and cannot take orders")

    # Guardrails in code: diet + allergen check before adding/updating.
    _assert_dish_allowed_for_profile(profile, dish)

    cart = _get_or_create_cart(db, user)

    # Single-restaurant cart for simplicity.
    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
        raise HTTPException(
            status_code=400,
            detail="Cart contains items from another restaurant. Clear cart before ordering from a different restaurant.",
        )

    existing = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id))
    if existing:
        existing.quantity = existing.quantity + quantity if increment else quantity
        existing.unit_price_snapshot = float(dish.price)
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price_snapshot=float(dish.price),
            )
        )

    cart.restaurant_id = dish.restaurant_id
    cart.updated_at = utcnow()
    db.commit()
    return view_cart(db, user)


def add_to_cart(db: Session, user: User, req: AddToCartRequest) -> dict:
    return _upsert_cart_item(db, user, req.dish_id, req.quantity, increment=True)


def update_cart_item(db: Session, user: User, req: UpdateCartItemRequest) -> dict:
    """Set exact quantity for a dish in the user's cart (quantity=0 removes it)."""
    if req.quantity <= 0:
        cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
        if not cart:
            return view_cart(db, user)
        db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.dish_id == req.dish_id).delete()
        remaining = db.scalar(select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id)) or 0
        if remaining == 0:
            cart.restaurant_id = None
        cart.updated_at = utcnow()
        db.commit()
        return view_cart(db, user)
    return _upsert_cart_item(db, user, req.dish_id, req.quantity, increment=False)


def clear_cart(db: Session, user: User) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if not cart:
        return {"status": "ok", "message": "Cart is already empty"}
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
    cart.restaurant_id = None
    cart.updated_at = utcnow()
    db.commit()
    return {"status": "ok", "message": "Cart cleared"}


def _cart_snapshot(cart: dict) -> dict:
    # stable snapshot for confirmation hash
    return {
        "restaurant_id": cart["restaurant_id"],
        "items": [
            {"dish_id": i["dish_id"], "quantity": i["quantity"], "unit_price": i["unit_price"]}
            for i in cart["items"]
        ],
        "subtotal": cart["subtotal"],
    }


def _snapshot_hash(snapshot: dict) -> str:
    raw = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def preview_order(db: Session, user: User, max_eta_minutes: int | None = None) -> dict:
    profile = _get_profile(db, user)
    cart = view_cart(db, user)
    if not cart["items"]:
        raise HTTPException(status_code=400, detail="Cart is empty")

    restaurant = db.get(Restaurant, cart["restaurant_id"])
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    if not restaurant.is_open:
        raise HTTPException(status_code=400, detail="Restaurant is closed and cannot take orders")

    # Re-validate guardrails against current profile/cart (important).
    dish_ids = [i["dish_id"] for i in cart["items"]]
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}
    for item in cart["items"]:
        dish = dishes.get(item["dish_id"])
        if not dish:
            raise HTTPException(status_code=404, detail=f"Dish not found: {item['dish_id']}")
        _assert_dish_allowed_for_profile(profile, dish)

    # ETA based on max prep time among items + travel.
    max_prep = max((dishes[i["dish_id"]].prep_minutes for i in cart["items"]), default=20)
    if profile.lat is None or profile.lng is None:
        eta_minutes = int(max_prep) + 20
    else:
        eta_minutes = estimate_eta_minutes(
            prep_minutes=int(max_prep),
            user_lat=profile.lat,
            user_lng=profile.lng,
            rest_lat=restaurant.lat,
            rest_lng=restaurant.lng,
        )

    if max_eta_minutes is not None and eta_minutes > max_eta_minutes:
        raise HTTPException(
            status_code=400,
            detail=f"Estimated delivery time ({eta_minutes} min) exceeds requested max ETA ({max_eta_minutes} min).",
        )

    snapshot = _cart_snapshot(cart)
    subtotal = float(cart["subtotal"])
    requires_budget_confirmation = subtotal > 2000
    budget_warning = None
    if requires_budget_confirmation:
        budget_warning = "Order total is above Rs 2000. Ask the user to explicitly confirm this high-value order before placing it."
    if profile.default_budget is not None and subtotal > float(profile.default_budget):
        requires_budget_confirmation = True
        over = f"Order total (Rs {subtotal:.0f}) exceeds your budget (Rs {float(profile.default_budget):.0f})."
        budget_warning = (budget_warning + " " if budget_warning else "") + over + " Ask the user to explicitly confirm before placing it."

    snapshot["requires_budget_confirmation"] = requires_budget_confirmation
    snapshot["budget_warning"] = budget_warning
    snapshot["max_eta_minutes"] = max_eta_minutes

    confirmation = OrderPreview(
        user_id=user.id,
        cart_id=UUID(cart["cart_id"]) if cart["cart_id"] else None,
        cart_snapshot_hash=_snapshot_hash(snapshot),
        cart_snapshot_json=snapshot,
        total=subtotal,
        eta_minutes=eta_minutes,
        expires_at=utcnow() + timedelta(minutes=10),
        consumed_at=None,
    )
    db.add(confirmation)
    db.commit()
    db.refresh(confirmation)

    return {
        "confirmation_id": str(confirmation.confirmation_id),
        "user_id": str(user.id),
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "items": cart["items"],
        "subtotal": cart["subtotal"],
        "eta_minutes": eta_minutes,
        "expires_at": confirmation.expires_at,
        "requires_budget_confirmation": requires_budget_confirmation,
        "budget_warning": budget_warning,
        "max_eta_minutes": max_eta_minutes,
        "message": budget_warning or "Preview created. Ask the user to confirm with 'yes' before placing the order.",
    }


def _advance_order_status_if_due(db: Session, order: Order) -> Order:
    """Simple time-based simulator: advance status when elapsed time passes delay."""
    if order.status in {"DELIVERED", "CANCELLED"}:
        return order

    last_event = db.scalar(
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id == order.id)
        .order_by(OrderStatusEvent.created_at.desc())
    )
    if not last_event:
        return order

    now = utcnow()
    current = order.status
    base_time = last_event.created_at or now
    changed = False

    while current in STATUS_DELAYS_SECONDS:
        delay = STATUS_DELAYS_SECONDS[current]
        if (now - base_time).total_seconds() < delay:
            break
        next_index = STATUS_FLOW.index(current) + 1
        if next_index >= len(STATUS_FLOW):
            break
        current = STATUS_FLOW[next_index]
        base_time = base_time + timedelta(seconds=delay)
        event = OrderStatusEvent(order_id=order.id, status=current, note="auto-advanced by simulator", created_at=base_time)
        db.add(event)
        order.status = current
        order.updated_at = now
        changed = True
        if current == "DELIVERED":
            break

    if changed:
        db.commit()
        db.refresh(order)
    return order


def place_order(db: Session, user: User, confirmation_id: str, budget_confirmed: bool = False, max_eta_minutes: int | None = None) -> dict:
    try:
        conf_uuid = UUID(confirmation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid confirmation_id") from exc

    confirmation = db.get(OrderPreview, conf_uuid)
    if not confirmation or confirmation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Confirmation not found")
    if confirmation.consumed_at is not None:
        raise HTTPException(status_code=400, detail="Confirmation already used")
    if confirmation.expires_at < utcnow():
        raise HTTPException(status_code=400, detail="Confirmation expired")

    cart = view_cart(db, user)
    if not cart["items"]:
        raise HTTPException(status_code=400, detail="Cart is empty")

    snapshot = _cart_snapshot(cart)
    # Preserve budget/constraint flags stored at preview time.
    preview_snapshot = confirmation.cart_snapshot_json or {}
    snapshot["requires_budget_confirmation"] = bool(preview_snapshot.get("requires_budget_confirmation"))
    snapshot["budget_warning"] = preview_snapshot.get("budget_warning")
    snapshot["max_eta_minutes"] = preview_snapshot.get("max_eta_minutes")
    if _snapshot_hash(snapshot) != confirmation.cart_snapshot_hash:
        raise HTTPException(status_code=400, detail="Cart changed after preview. Please preview again.")
    if round(float(cart["subtotal"]), 2) != round(float(confirmation.total), 2):
        raise HTTPException(status_code=400, detail="Cart total changed after preview. Please preview again.")

    requested_max_eta = max_eta_minutes if max_eta_minutes is not None else snapshot.get("max_eta_minutes")
    if requested_max_eta is not None and confirmation.eta_minutes is not None and confirmation.eta_minutes > int(requested_max_eta):
        raise HTTPException(status_code=400, detail=f"Estimated delivery time ({confirmation.eta_minutes} min) exceeds requested max ETA ({requested_max_eta} min).")

    if snapshot["requires_budget_confirmation"] and not budget_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Order requires explicit budget confirmation (over Rs 2000 or over your budget). Set budget_confirmed=true only after the user confirms.",
        )

    restaurant = db.get(Restaurant, cart["restaurant_id"])
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    if not restaurant.is_open:
        raise HTTPException(status_code=400, detail="Restaurant is closed and cannot take orders")

    # Re-check guardrails at place time too.
    profile = _get_profile(db, user)
    dish_ids = [i["dish_id"] for i in cart["items"]]
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}
    for item in cart["items"]:
        dish = dishes.get(item["dish_id"])
        if not dish:
            raise HTTPException(status_code=404, detail=f"Dish not found: {item['dish_id']}")
        _assert_dish_allowed_for_profile(profile, dish)

    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="PLACED",
        total=float(cart["subtotal"]),
        eta_minutes=confirmation.eta_minutes,
        confirmation_id=confirmation.confirmation_id,
    )
    db.add(order)
    db.flush()

    for item in cart["items"]:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=item["dish_id"],
                dish_name_snapshot=item["dish_name"],
                quantity=item["quantity"],
                unit_price=float(item["unit_price"]),
                line_total=float(item["line_total"]),
            )
        )

    db.add(OrderStatusEvent(order_id=order.id, status="PLACED", note="Order placed"))
    confirmation.consumed_at = utcnow()

    # clear cart
    cart_row = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart_row:
        db.query(CartItem).filter(CartItem.cart_id == cart_row.id).delete()
        cart_row.restaurant_id = None
        cart_row.updated_at = utcnow()

    db.commit()
    db.refresh(order)

    # G2: best-effort taste memory learned from this confirmed order.
    try:
        from app.services.preferences import learn_from_order
        learn_from_order(db, user, order)
    except Exception:
        pass

    return get_order(db, user, str(order.id))


def _order_events(db: Session, order: Order) -> list[dict]:
    rows = db.scalars(
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id == order.id)
        .order_by(OrderStatusEvent.created_at.asc(), OrderStatusEvent.id.asc())
    ).all()
    return [
        {"status": e.status, "note": e.note, "created_at": e.created_at}
        for e in rows
    ]


def _order_to_dict(db: Session, order: Order) -> dict:
    items = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    restaurant = db.get(Restaurant, order.restaurant_id)
    progress = STATUS_PROGRESS.get(order.status, 0)
    eta = order.eta_minutes
    remaining = round(eta * (100 - progress) / 100) if eta is not None and order.status != "CANCELLED" else None
    return {
        "id": str(order.id),
        "user_id": str(order.user_id),
        "restaurant_id": order.restaurant_id,
        "restaurant_name": restaurant.name if restaurant else None,
        "status": order.status,
        "status_progress": progress,
        "total": float(order.total),
        "eta_minutes": eta,
        "remaining_eta_minutes": remaining,
        "estimated_delivery_at": order.created_at + timedelta(minutes=eta) if eta is not None else None,
        "is_terminal": order.status in TERMINAL_ORDER_STATUSES,
        "confirmation_id": str(order.confirmation_id),
        "items": [
            {
                "dish_id": i.dish_id,
                "dish_name": i.dish_name_snapshot,
                "quantity": i.quantity,
                "unit_price": float(i.unit_price),
                "line_total": float(i.line_total),
            }
            for i in items
        ],
        "events": _order_events(db, order),
        "created_at": order.created_at,
        "updated_at": order.updated_at,
    }


def get_order(db: Session, user: User, order_id: str) -> dict:
    try:
        oid = UUID(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid order_id") from exc

    order = db.get(Order, oid)
    if not order or order.user_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found")

    order = _advance_order_status_if_due(db, order)
    return _order_to_dict(db, order)


def list_orders(db: Session, user: User, limit: int = 10) -> list[dict]:
    """Recent orders for the authenticated user (used to restore live tracking)."""
    rows = db.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(limit)
    ).all()
    results = []
    for order in rows:
        order = _advance_order_status_if_due(db, order)
        results.append(_order_to_dict(db, order))
    return results


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    try:
        oid = UUID(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid order_id") from exc
    order = db.get(Order, oid)
    if not order or order.user_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found")

    order = _advance_order_status_if_due(db, order)
    if order.status in {"DELIVERED", "CANCELLED"}:
        raise HTTPException(status_code=400, detail=f"Cannot cancel order in status {order.status}")
    if order.status != "PLACED":
        raise HTTPException(status_code=400, detail="Order can only be cancelled while PLACED")

    order.status = "CANCELLED"
    order.updated_at = utcnow()
    db.add(OrderStatusEvent(order_id=order.id, status="CANCELLED", note="Cancelled by user"))
    db.commit()
    return get_order(db, user, str(order.id))
