from sqlalchemy.orm import Session
from app import crud, models, schemas


def initialize_db_data(db: Session):
    # 1. Проверяем, есть ли операторы
    if db.query(models.Operator).count() == 0:
        print("--- Инициализация моковых данных: Операторы ---")

        # Создаем Оператора A (средняя нагрузка)
        op_a = crud.create_operator(db, schemas.OperatorCreate(name="Op A", max_load=3, is_active=True))
        # Создаем Оператора B (высокая нагрузка)
        op_b = crud.create_operator(db, schemas.OperatorCreate(name="Op B", max_load=5, is_active=True))

        print("--- Инициализация моковых данных: Источники ---")

        # Создаем Источник 1
        source_web = crud.create_source(db, schemas.SourceCreate(name="Web Form"))
        # Создаем Источник 2
        source_tg = crud.create_source(db, schemas.SourceCreate(name="Telegram Bot"))

        print("--- Инициализация моковых данных: Конфигурация ---")

        # Конфигурация для 'Web Form' (Op B получает в 2 раза больше трафика)
        crud.set_source_distribution_config(db, source_web.id, [
            schemas.ConfigItem(operator_id=op_a.id, weight=1),
            schemas.ConfigItem(operator_id=op_b.id, weight=2),
        ])

        # Конфигурация для 'Telegram Bot' (только Op A)
        crud.set_source_distribution_config(db, source_tg.id, [
            schemas.ConfigItem(operator_id=op_a.id, weight=1),
        ])

        db.commit()
        print("База данных успешно инициализирована моковыми данными.")
