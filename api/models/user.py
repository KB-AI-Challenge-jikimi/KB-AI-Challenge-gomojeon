import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Boolean
from api.database import Base


def _new_id() -> str:
    return str(uuid.uuid4())


class Customer(Base):
    __tablename__ = "customers"

    customer_id = Column(String, primary_key=True, default=_new_id)
    name = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    email = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    verified = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)

    @property
    def id(self) -> str:
        return self.customer_id

    @property
    def user_type(self) -> str:
        return "customer"


class Staff(Base):
    __tablename__ = "staff"

    staff_id = Column(String, primary_key=True, default=_new_id)
    name = Column(String, nullable=False)
    dept = Column(String, nullable=True)
    rank = Column(String, nullable=True)
    email = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)

    @property
    def id(self) -> str:
        return self.staff_id

    @property
    def user_type(self) -> str:
        return "staff"
