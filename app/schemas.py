from pydantic import BaseModel, EmailStr, ConfigDict


class OperatorBase(BaseModel):
    name: str
    max_load: int = 5


class OperatorCreate(OperatorBase):
    pass


class OperatorUpdate(BaseModel):
    name: str | None = None
    is_active: bool | None = None
    max_load: int | None = None


class OperatorResponse(OperatorBase):
    id: int
    is_active: bool
    current_load: int = 0

    model_config = ConfigDict(from_attributes=True)

    # class Config:
    #     from_attributes = True


class SourceBase(BaseModel):
    name: str


class SourceCreate(SourceBase):
    pass


class SourceResponse(SourceBase):
    id: int

    model_config = ConfigDict(from_attributes=True)
    # class Config:
    #     from_attributes = True


class ConfigItem(BaseModel):
    operator_id: int
    weight: int


class SourceConfigCreate(BaseModel):
    name: str
    configs: list[ConfigItem]


class LeadBase(BaseModel):
    email: EmailStr


class LeadCreate(LeadBase):
    pass


class LeadResponse(LeadBase):
    id: int

    model_config = ConfigDict(from_attributes=True)
    # class Config:
    #     from_attributes = True


class ContactCreate(BaseModel):
    source_id: int
    lead_email: EmailStr
    data: dict | None = None


class ContactResponse(BaseModel):
    id: int
    lead_id: int
    source_id: int
    operator_id: int | None
    is_active_load: bool

    model_config = ConfigDict(from_attributes=True)
    # class Config:
    #     from_attributes = True


class DetailedContactResponse(BaseModel):
    """Схема для детального просмотра обращений"""
    id: int
    lead_email: EmailStr
    source_name: str
    operator_name: str | None
    is_active_load: bool

    model_config = ConfigDict(from_attributes=True)
    # class Config:
    #     from_attributes = True


class ConfigResponse(BaseModel):
    """Схема для ответа с настройками распределения"""
    operator_id: int
    operator_name: str
    weight: int

    model_config = ConfigDict(from_attributes=True)
    # class Config:
    #     from_attributes = True


class LoadBySource(BaseModel):
    source_name: str
    active_contacts: int


class OperatorLoadSummary(BaseModel):
    """Сводка по нагрузке оператора"""
    id: int
    name: str
    is_active: bool
    max_load: int
    current_total_load: int
    load_by_source: list[LoadBySource] = []

    model_config = ConfigDict(from_attributes=True)
    # class Config:
    #     from_attributes = True
