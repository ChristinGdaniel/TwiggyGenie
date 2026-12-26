"""Background order status lifecycle simulator."""

import threading
import time
from typing import Callable

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.order import Order

ORDER_LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
SIMULATOR_STEP_DELAY_SECONDS = 5.0


def _advance_order(
    order_id: int,
    session_factory: Callable[[], Session],
    step_delay: float,
) -> None:
    """Advance an order through lifecycle states until DELIVERED or CANCELLED."""
    for next_status in ORDER_LIFECYCLE[1:]:
        time.sleep(step_delay)
        with session_factory() as db:
            order = db.get(Order, order_id)
            if order is None or order.status == "CANCELLED" or order.status == "DELIVERED":
                return
            order.status = next_status
            db.commit()


def start_order_simulation(order_id: int, bind: Engine) -> threading.Thread:
    """Launch a daemon background thread simulating order progression."""
    factory = sessionmaker(bind=bind, autoflush=False, autocommit=False)
    thread = threading.Thread(
        target=_advance_order,
        args=(order_id, factory, SIMULATOR_STEP_DELAY_SECONDS),
        daemon=True,
    )
    thread.start()
    return thread
