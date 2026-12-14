"""How people like to be reached. Shared by customers and subcontractors."""
from enum import Enum


class ContactMethod(Enum):
    PHONE = "phone"  # a call
    TEXT = "text"
    EMAIL = "email"
