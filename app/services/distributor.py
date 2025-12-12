import random
from sqlalchemy.orm import Session
from sqlalchemy import func
from .. import models


def assign_operator_to_contact(db: Session, source_id: int) -> int | None:
    """
    Выбирает подходящего оператора для нового обращения из заданного источника.

    Логика:
    1. Найти активных операторов для источника, у которых не превышен лимит нагрузки.
    2. Выбрать оператора случайным образом с учетом их весов.
    """

    # 1. Находим текущую нагрузку для всех операторов
    # Считаем активные контакты (is_active_load=True) для каждого оператора
    active_load = (
        db.query(models.Contact.operator_id, func.count(models.Contact.id).label("count"))
        .filter(models.Contact.is_active_load == True)
        .group_by(models.Contact.operator_id)
        .all()
    )
    load_map = {item.operator_id: item.count for item in active_load}

    # 2. Находим подходящих операторов, назначенных на этот источник
    available_configs = (
        db.query(models.SourceOperatorConfig)
        .join(models.SourceOperatorConfig.operator)
        .filter(models.SourceOperatorConfig.source_id == source_id)
        .filter(models.Operator.is_active == True)
        .all()
    )

    # Фильтруем по лимиту нагрузки
    eligible_configs = []
    for config in available_configs:
        current_load = load_map.get(config.operator_id, 0)
        operator_max_load = config.operator.max_load

        # Проверяем, не превышен ли лимит
        if current_load < operator_max_load:
            eligible_configs.append(config)

    if not eligible_configs:
        # Если подходящих операторов нет
        return None

    # 3. Распределяем с учетом весов

    # Создаем список весов и соответствующих ID операторов
    weights = [config.weight for config in eligible_configs]
    operator_ids = [config.operator_id for config in eligible_configs]

    # Выбираем один ID случайным образом, используя веса как вероятности
    chosen_operator_id = random.choices(
        operator_ids,
        weights=weights,
        k=1  # Выбираем 1 элемент
    )[0]

    return chosen_operator_id
