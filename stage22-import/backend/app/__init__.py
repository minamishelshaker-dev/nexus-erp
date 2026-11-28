"""
Nexus ERP Backend Application Package
"""

from app.core.orm_serialization import install as _install_safe_orm_serialization

_install_safe_orm_serialization()
