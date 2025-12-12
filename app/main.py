from fastapi import FastAPI, APIRouter, Depends, HTTPException, status
from contextlib import asynccontextmanager
from sqlalchemy.orm import Session
from . import models, schemas, database, crud
from typing import List
from .initial_data import initialize_db_data
from app.database import engine, Base, get_db

operator_router = APIRouter(
    prefix="/operators",
    tags=["Управление операторами"]
)
source_router = APIRouter(
    prefix="/sources",
    tags=["Настройка распределения по источникам"]
)
contact_router = APIRouter(
    prefix="/contacts",
    tags=["Регистрация обращения"]
)
status_router = APIRouter(
    prefix="/status",
    tags=["Просмотр состояния"]
)


@operator_router.post(
    "/", response_model=schemas.OperatorResponse, status_code=status.HTTP_201_CREATED
)
def create_operator(
    operator: schemas.OperatorCreate, db: Session = Depends(database.get_db)
):
    """Создание оператора."""
    db_operator = crud.create_operator(db, operator)
    response_data = schemas.OperatorResponse.model_validate(db_operator)
    response_data.current_load = crud.get_current_operator_load(db, db_operator.id)
    return response_data


@operator_router.get("/", response_model=List[schemas.OperatorResponse])
def read_operators(
    skip: int = 0, limit: int = 100, db: Session = Depends(database.get_db)
):
    """Просмотр списка операторов, включая их текущую нагрузку."""
    operators = crud.get_operators(db, skip=skip, limit=limit)

    response_list = []
    for op in operators:
        response_data = schemas.OperatorResponse.model_validate(op)
        response_data.current_load = crud.get_current_operator_load(db, op.id)
        response_list.append(response_data)

    return response_list


@operator_router.patch(
    "/{operator_id}", response_model=schemas.OperatorResponse
)
def update_operator(
    operator_id: int,
    operator_update: schemas.OperatorUpdate,
    db: Session = Depends(database.get_db)
):
    """Обновление активности и лимита нагрузки оператора."""
    db_operator = crud.update_operator(db, operator_id, operator_update)

    if db_operator is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operator not found"
        )

    response_data = schemas.OperatorResponse.model_validate(db_operator)
    response_data.current_load = crud.get_current_operator_load(db, db_operator.id)
    return response_data


@source_router.post(
    "/", response_model=schemas.SourceResponse, status_code=status.HTTP_201_CREATED
)
def create_source(source: schemas.SourceCreate, db: Session = Depends(database.get_db)):
    """Создание нового источника (бота)."""
    try:
        return crud.create_source(db, source)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e)
        )


@source_router.get("/", response_model=List[schemas.SourceResponse])
def read_sources(db: Session = Depends(database.get_db)):
    """Просмотр списка источников."""
    return crud.get_sources(db)


@source_router.post(
    "/{source_id}/config",
    response_model=List[schemas.ConfigItem],
    status_code=status.HTTP_200_OK
)
def update_source_config(
    source_id: int,
    configs: List[schemas.ConfigItem],
    db: Session = Depends(database.get_db)
):
    """
    Установка/перезапись конфигурации весов операторов для источника.

    Request body: [{"operator_id": 1, "weight": 5}, {"operator_id": 2, "weight": 1}]
    """
    try:
        db_configs = crud.set_source_distribution_config(db, source_id, configs)
        return [schemas.ConfigItem(operator_id=c.operator_id, weight=c.weight) for c in db_configs]
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Configuration error: {e}")


@source_router.get(
    "/{source_id}/config",
    response_model=List[schemas.ConfigResponse]
)
def get_source_config(
    source_id: int,
    db: Session = Depends(database.get_db)
):
    """
    Получение текущей конфигурации весов для источника.
    (Исправлена реализация, которая ранее была пропущена).
    """
    configs = crud.get_source_distribution_config(db, source_id)

    if not configs and not crud.get_source(db, source_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")

    return configs


@contact_router.post(
    "/", response_model=schemas.ContactResponse, status_code=status.HTTP_201_CREATED
)
def register_contact(
    contact: schemas.ContactCreate, db: Session = Depends(database.get_db)
):
    """
    Регистрирует новое обращение (контакт), определяет/создает лида
    и автоматически выбирает/назначает оператора по правилам распределения.
    """
    source = crud.get_source(db, contact.source_id)
    if not source:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")

    db_contact = crud.create_contact_and_assign_operator(db, contact)

    return db_contact


@status_router.get(
    "/assignments",
    response_model=list[schemas.DetailedContactResponse]
)
def get_assignments_status(db: Session = Depends(database.get_db)):
    """
    Просмотр распределения обращений по операторам,
    источникам и лидам (детализация).
    """
    return crud.get_all_contacts_detailed(db)


@status_router.get(
    "/operators/summary",
    response_model=list[schemas.OperatorLoadSummary]
)
def get_operator_load_status(db: Session = Depends(database.get_db)):
    """
    Сводка по распределению обращений:
    Текущая нагрузка каждого оператора в целом и в разрезе источников.
    """
    return crud.get_operator_load_summary(db)


@contact_router.patch(
    "/{contact_id}/status",
    response_model=schemas.ContactResponse
)
def update_contact_load_status(
    contact_id: int,
    is_active: bool,
    db: Session = Depends(database.get_db)
):
    """
    Изменение статуса активности обращения (is_active_load).
    Используется для снятия нагрузки с оператора, когда лид "закрыт".
    """
    db_contact = db.query(models.Contact).filter(models.Contact.id == contact_id).first()

    if db_contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")

    db_contact.is_active_load = is_active
    db.commit()
    db.refresh(db_contact)

    return db_contact


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Создание и инициализация базы данных при запуске и закрытии приложения.
    """
    Base.metadata.create_all(bind=engine)
    db = next(get_db())
    print("Проверка и инициализация моковых данных...")
    initialize_db_data(db)
    db.close()
    yield
    print("Сервер завершает работу...")

app = FastAPI(title="Mini-CRM Distributor", lifespan=lifespan)
models.Base.metadata.create_all(bind=database.engine)

app.include_router(operator_router)
app.include_router(source_router)
app.include_router(contact_router)
app.include_router(status_router)
