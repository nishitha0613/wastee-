from sqlalchemy import Boolean, Column, Integer, String, Text
from sqlalchemy.sql import expression
from app.database import Base


class ItemKnowledgeBase(Base):
    __tablename__ = "item_knowledge_base"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    slug = Column(String(120), unique=True, index=True, nullable=False)
    item_name = Column(String(160), index=True, nullable=False)
    aliases = Column(Text, nullable=True)
    fine_class = Column(String(64), index=True, nullable=False)
    waste_type = Column(String(50), index=True, nullable=False)
    category = Column(String(80), nullable=False)
    india_bin = Column(String(100), nullable=False)
    recommended_bin = Column(String(100), nullable=False)
    subtype = Column(String(100), nullable=True)
    do_steps = Column(Text, nullable=True)
    dont_steps = Column(Text, nullable=True)
    recyclable = Column(Boolean, default=True, server_default=expression.true(), nullable=False)
    is_hazardous = Column(Boolean, default=False, server_default=expression.false(), nullable=False)
    india_notes = Column(Text, nullable=True)
    environmental_impact = Column(Text, nullable=True)
