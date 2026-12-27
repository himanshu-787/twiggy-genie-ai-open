from typing import Dict, List
from sqlalchemy.orm import Session, joinedload

from app.models.commerce import Order


def get_past_order_memory(db: Session, user_id: str, limit: int = 5) -> List[Dict]:
    """Retrieve completed or active past orders for preference memory ('your usual')."""
    orders = (
        db.query(Order)
        .options(joinedload(Order.items))
        .filter(Order.user_id == user_id, Order.status != "CANCELLED")
        .order_by(Order.created_at.desc())
        .limit(limit)
        .all()
    )
    memories = []
    for o in orders:
        memories.append(
            {
                "order_id": o.id,
                "restaurant_id": o.restaurant_id,
                "restaurant_name": o.restaurant_name,
                "status": o.status,
                "total_amount": o.total_amount,
                "items": [
                    {
                        "dish_id": it.dish_id,
                        "dish_name": it.dish_name,
                        "quantity": it.quantity,
                        "unit_price": it.unit_price,
                    }
                    for it in o.items
                ],
                "placed_at": o.placed_at.isoformat(),
            }
        )
    return memories
