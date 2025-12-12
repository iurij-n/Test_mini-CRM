from sqlalchemy.orm import Session, joinedload
from . import models, schemas
from .services import distributor
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError


def get_current_operator_load(db: Session, operator_id: int) -> int:
    """Считает текущую активную нагрузку оператора."""
    load = (
        db.query(func.count(models.Contact.id))
        .filter(models.Contact.operator_id == operator_id)
        .filter(models.Contact.is_active_load == True)
        .scalar()
    )
    return load if load is not None else 0


def create_operator(db: Session, operator: schemas.OperatorCreate) -> models.Operator:
    """Создание нового оператора."""
    db_operator = models.Operator(
        name=operator.name,
        max_load=operator.max_load
    )
    db.add(db_operator)
    db.commit()
    db.refresh(db_operator)
    return db_operator


def get_operators(db: Session, skip: int = 0, limit: int = 100) -> list[models.Operator]:
    """Просмотр списка операторов."""
    return db.query(models.Operator).offset(skip).limit(limit).all()


def get_operator(db: Session, operator_id: int) -> models.Operator | None:
    """Получение одного оператора по ID."""
    return db.query(models.Operator).filter(models.Operator.id == operator_id).first()


def update_operator(
    db: Session, operator_id: int, operator_update: schemas.OperatorUpdate
) -> models.Operator | None:
    """Управление лимитом нагрузки и активностью оператора."""
    db_operator = get_operator(db, operator_id)
    if not db_operator:
        return None

    update_data = operator_update.model_dump(exclude_unset=True)

    for key, value in update_data.items():
        setattr(db_operator, key, value)

    db.add(db_operator)
    db.commit()
    db.refresh(db_operator)
    return db_operator


def create_source(db: Session, source: schemas.SourceCreate) -> models.Source:
    """Создание нового источника (бота)."""
    db_source = models.Source(name=source.name)
    try:
        db.add(db_source)
        db.commit()
        db.refresh(db_source)
        return db_source
    except IntegrityError:
        db.rollback()
        raise ValueError("Source with this name already exists")


def get_sources(db: Session, skip: int = 0, limit: int = 100) -> list[models.Source]:
    """Просмотр списка источников."""
    return db.query(models.Source).offset(skip).limit(limit).all()


def get_source(db: Session, source_id: int) -> models.Source | None:
    """Получение одного источника по ID."""
    return db.query(models.Source).filter(models.Source.id == source_id).first()


def set_source_distribution_config(
    db: Session, source_id: int, configs: list[schemas.ConfigItem]
) -> list[models.SourceOperatorConfig]:
    """
    Устанавливает или обновляет конфигурацию весов операторов для заданного источника.

    Сначала удаляет все существующие настройки для source_id, затем создает новые.
    """
    # 1. Проверяем, существует ли источник
    if not get_source(db, source_id):
        raise ValueError(f"Source with ID {source_id} not found")

    # 2. Удаляем все старые конфигурации для этого источника
    db.query(models.SourceOperatorConfig).filter(
        models.SourceOperatorConfig.source_id == source_id
    ).delete(synchronize_session=False)

    db.commit()

    # 3. Создаем новые конфигурации
    new_configs = []
    for item in configs:
        # Проверяем, существует ли оператор
        if not db.get(models.Operator, item.operator_id):
            raise ValueError(f"Operator with ID {item.operator_id} not found")

        db_config = models.SourceOperatorConfig(
            source_id=source_id,
            operator_id=item.operator_id,
            weight=item.weight
        )
        new_configs.append(db_config)

    db.add_all(new_configs)
    db.commit()

    return new_configs


def get_or_create_lead(db: Session, lead_email: str) -> models.Lead:
    """Находит лида по email или создает нового"""
    lead = db.query(models.Lead).filter(models.Lead.email == lead_email).first()
    if lead:
        return lead

    new_lead = models.Lead(email=lead_email)
    db.add(new_lead)
    db.commit()
    db.refresh(new_lead)
    return new_lead


def create_contact_and_assign_operator(
    db: Session, contact_data: schemas.ContactCreate
) -> models.Contact:
    """
    Создает обращение, попутно определяя лида и назначая оператора.
    """
    # 1. Определить лида
    lead = get_or_create_lead(db, contact_data.lead_email)

    # 2. Выбрать оператора
    # operator_id = get_operator_id = distributor.assign_operator_to_contact(db, contact_data.source_id)
    operator_id = distributor.assign_operator_to_contact(db, contact_data.source_id)

    # 3. Создать обращение
    db_contact = models.Contact(
        lead_id=lead.id,
        source_id=contact_data.source_id,
        operator_id=operator_id,
        is_active_load=True
    )
    db.add(db_contact)
    db.commit()
    db.refresh(db_contact)

    return db_contact


def get_all_contacts_detailed(db: Session) -> list[schemas.DetailedContactResponse]:
    """Получает детальный список всех обращений с именами лидов, источников и операторов."""

    contacts = (
        db.query(models.Contact)
        .options(
            joinedload(models.Contact.lead),
            joinedload(models.Contact.source),
            joinedload(models.Contact.operator)
        )
        .all()
    )

    return [
        schemas.DetailedContactResponse(
            id=c.id,
            lead_email=c.lead.email,
            source_name=c.source.name,
            operator_name=c.operator.name if c.operator else "Не назначен",
            is_active_load=c.is_active_load
        ) for c in contacts
    ]


def get_source_distribution_config(
    db: Session, source_id: int
) -> list[schemas.ConfigResponse]:
    """Получает текущие веса и имена операторов для источника."""

    # 1. Выполняем JOIN для получения имени оператора
    configs = (
        db.query(
            models.SourceOperatorConfig.operator_id,
            models.SourceOperatorConfig.weight,
            models.Operator.name.label('operator_name') # Псевдоним 'operator_name' необходим!
        )
        .join(models.Operator, models.SourceOperatorConfig.operator_id == models.Operator.id)
        .filter(models.SourceOperatorConfig.source_id == source_id)
        .all()
    )

    # 2. Преобразуем результаты запроса в Pydantic-схемы
    return [
        schemas.ConfigResponse(
            operator_id=c.operator_id,
            operator_name=c.operator_name,
            weight=c.weight
        ) for c in configs
    ]


def get_operator_load_summary(db: Session) -> list[schemas.OperatorLoadSummary]:
    """
    Получает детальную сводку по нагрузке для всех операторов.
    Включает общую нагрузку и нагрузку в разрезе источников.
    """

    # 1. Получаем всех операторов
    operators = db.query(models.Operator).all()

    summaries = []

    for op in operators:
        # 2. Общая активная нагрузка (текущий total_load)
        total_load = get_current_operator_load(db, op.id)

        # 3. Агрегация нагрузки по источникам
        load_details = (
            db.query(
                models.Source.name.label("source_name"), 
                func.count(models.Contact.id).label("active_contacts")
            )
            .join(models.Contact, models.Contact.source_id == models.Source.id)
            .filter(models.Contact.operator_id == op.id)
            .filter(models.Contact.is_active_load == True)
            .group_by(models.Source.name)
            .all()
        )

        load_by_source = [
            schemas.LoadBySource(
                source_name=detail.source_name, 
                active_contacts=detail.active_contacts
            ) for detail in load_details
        ]

        summaries.append(schemas.OperatorLoadSummary(
            id=op.id,
            name=op.name,
            is_active=op.is_active,
            max_load=op.max_load,
            current_total_load=total_load,
            load_by_source=load_by_source
        ))

    return summaries
