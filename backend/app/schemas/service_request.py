from pydantic import BaseModel, Field, field_serializer
from typing import Optional, List, Any, Dict, Literal
from datetime import datetime

class ServiceRequestCreate(BaseModel):
    # Длины совпадают с колонками таблицы: иначе PostgreSQL ответил бы гостю ошибкой 500
    table_number: str = Field(min_length=1, max_length=32)
    table_token: Optional[str] = Field(None, max_length=64) # HMAC-SHA256 signature from QR code
    guest_session_id: Optional[str] = Field(None, max_length=64)
    client_key: Optional[str] = Field(None, min_length=8, max_length=64) # один на отправку: повтор не создаёт второй заказ
    request_type: str = Field(min_length=1, max_length=32) # "call_waiter", "request_bill_cash", "request_bill_card", "order", "repeat_order"
    guest_comment: Optional[str] = Field(None, max_length=2000)
    cart_items: Optional[List[Dict[str, Any]]] = Field([], max_length=100)
    nps_score: Optional[int] = Field(None, ge=1, le=5)
    split_type: Optional[str] = None
    whole_table: bool = False      # отправить и то, что выбрали остальные телефоны стола
    tip_percent: Optional[float] = Field(None, ge=0, le=100, allow_inf_nan=False)
    tip_amount: Optional[float] = Field(None, ge=0, le=99999999, allow_inf_nan=False)

class ServiceRequestStatusUpdate(BaseModel):
    status: Literal["PENDING", "ACKNOWLEDGED", "COOKING", "READY", "COMPLETED", "CANCELLED"]
    acknowledged_by: Optional[str] = Field(None, max_length=64)

class KitchenStatusUpdate(BaseModel):
    """Статус с экрана кухни. Отмены здесь нет: её оформляют в кассе или диспетчере."""
    status: Literal["PENDING", "COOKING", "READY", "COMPLETED"]
    chef_name: Optional[str] = Field(None, max_length=64)

class ServiceRequestResponse(BaseModel):
    id: int
    restaurant_id: int
    table_number: str
    request_type: str
    guest_session_id: Optional[str] = None
    guest_comment: Optional[str] = None
    cart_items: Optional[List[Any]] = []
    subtotal_amount: Optional[float] = 0.0
    service_charge_amount: Optional[float] = 0.0
    tip_percent: Optional[float] = 0.0
    tip_amount: Optional[float] = 0.0
    total_amount: Optional[float] = 0.0
    currency: Optional[str] = "TJS"
    nps_score: Optional[int] = None
    status: str
    acknowledged_by: Optional[str] = None
    created_at: datetime
    responded_at: Optional[datetime] = None

    @field_serializer("created_at", "responded_at")
    def utc(self, value: Optional[datetime]) -> Optional[str]:
        # В базе UTC без tzinfo: без Z браузер принял бы его за местное время
        return value.isoformat() + "Z" if value else None

    class Config:
        from_attributes = True
