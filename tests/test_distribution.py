from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app import models, schemas
from app.services import distributor
from app import crud


def setup_test_data(db: Session, source_name="Test Source"):
    """Создает базовые сущности для тестов."""

    # 1. Создаем Операторов
    op_a = models.Operator(name="Op A", max_load=5, is_active=True)
    op_b = models.Operator(name="Op B", max_load=1, is_active=True)
    op_c = models.Operator(name="Op C (Inactive)", max_load=10, is_active=False)
    db.add_all([op_a, op_b, op_c])
    db.commit()
    db.refresh(op_a)
    db.refresh(op_b)
    db.refresh(op_c)

    # 2. Создаем Источник
    source = models.Source(name=source_name)
    db.add(source)
    db.commit()
    db.refresh(source)

    # 3. Создаем Конфигурацию весов (A: 5, B: 1, C: 10 - но C неактивен)
    configs = [
        models.SourceOperatorConfig(source_id=source.id, operator_id=op_a.id, weight=5),
        models.SourceOperatorConfig(source_id=source.id, operator_id=op_b.id, weight=1),
        models.SourceOperatorConfig(source_id=source.id, operator_id=op_c.id, weight=10), # Неактивный
    ]
    db.add_all(configs)
    db.commit()

    return source, op_a, op_b, op_c

# =========================================================================
# 1. ТЕСТЫ ЛОГИКИ РАСПРЕДЕЛЕНИЯ (Модульное тестирование distributor.py)
# =========================================================================


def test_weighted_distribution_logic(db_session):
    """Тестирует, что выбор оператора происходит по заданным весам."""
    source, op_a, op_b, _ = setup_test_data(db_session)

    # Устанавливаем seed, чтобы сделать random.choices предсказуемым (или запускаем много раз)
    # random.seed(42) # Можно использовать для детерминированности, но лучше проверить статистику

    # Тестируем, что Operaтор A (вес 5) выбирается чаще, чем Оператор B (вес 1)

    results = {op_a.id: 0, op_b.id: 0}
    NUM_RUNS = 600

    for _ in range(NUM_RUNS):
        chosen_id = distributor.assign_operator_to_contact(db_session, source.id)
        if chosen_id == op_a.id:
            results[op_a.id] += 1
        elif chosen_id == op_b.id:
            results[op_b.id] += 1

    # Ожидаемое соотношение 5:1 (83.3% vs 16.7%). Допустим отклонение 5%
    expected_a = NUM_RUNS * (5 / 6)
    expected_b = NUM_RUNS * (1 / 6)

    # Проверяем, что A получил значительно больше, чем B
    assert results[op_a.id] > results[op_b.id] * 2  # A должен быть хотя бы в 2 раза больше B
    # Проверяем близость к ожиданию (5:1)
    assert abs(results[op_a.id] - expected_a) < (NUM_RUNS * 0.05)
    assert abs(results[op_b.id] - expected_b) < (NUM_RUNS * 0.05)


def test_load_limit_exclusion(db_session):
    """Тестирует, что оператор исключается из распределения при достижении max_load."""
    source, op_a, op_b, _ = setup_test_data(db_session) # A (max=5), B (max=1)

    # 1. Загружаем Оператора B до предела (1 из 1)
    db_session.add(models.Contact(lead_id=1, source_id=source.id, operator_id=op_b.id, is_active_load=True))
    db_session.commit()

    # 2. Проверяем: B должен быть перегружен. Выбрать можно только A.
    chosen_id = distributor.assign_operator_to_contact(db_session, source.id)
    assert chosen_id == op_a.id

    # 3. Загружаем Оператора A до предела (5 из 5)
    for i in range(5):
        db_session.add(models.Contact(lead_id=i+2, source_id=source.id, operator_id=op_a.id, is_active_load=True))
    db_session.commit()

    # 4. Проверяем: Оба оператора перегружены. Ни один не должен быть выбран.
    chosen_id = distributor.assign_operator_to_contact(db_session, source.id)
    assert chosen_id is None # Должен вернуть None


def test_inactive_operator_exclusion(db_session):
    """Тестирует, что неактивный оператор исключается, несмотря на вес."""
    source, op_a, op_b, op_c = setup_test_data(db_session) # C неактивен, вес 10

    # Проверяем: Выбор должен быть только между A и B
    # Проверяем, что C (вес 10) никогда не будет выбран
    chosen_id = distributor.assign_operator_to_contact(db_session, source.id)
    assert chosen_id != op_c.id


def test_no_operators_for_source(db_session):
    """Тестирует случай, когда для источника нет настроек."""
    # Создаем источник без конфигураций
    source = models.Source(name="Empty Source")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    chosen_id = distributor.assign_operator_to_contact(db_session, source.id)
    assert chosen_id is None

# =========================================================================
# 2. ИНТЕГРАЦИОННЫЕ ТЕСТЫ (FastAPI TestClient)
# =========================================================================


def test_create_and_assign_contact(client: TestClient, db_session: Session):
    """Тестирует эндпоинт POST /contacts/ и логику создания лида."""

    # Setup: создаем источник и оператора
    op = crud.create_operator(db_session, schemas.OperatorCreate(name="Test Op", max_load=5))
    op_id = op.id
    source = crud.create_source(db_session, schemas.SourceCreate(name="Web"))
    source_id = source.id
    crud.set_source_distribution_config(
        db_session, source_id, [schemas.ConfigItem(operator_id=op_id, weight=1)]
    )

    contact_data = {
        "source_id": source_id,
        "lead_email": "new.user@example.com",
    }

    # 1. Первое обращение (должно создать лида и назначить оператора)
    response = client.post("/contacts/", json=contact_data)
    assert response.status_code == 201
    assert response.json()["operator_id"] == op_id
    first_contact_id = response.json()["id"]

    # 2. Второе обращение с тем же email (должно использовать существующего лида)
    response = client.post("/contacts/", json=contact_data)
    assert response.status_code == 201

    # Проверяем, что создался только один лид
    leads_count = db_session.query(models.Lead).count()
    assert leads_count == 1

    # 3. Тестируем лимит нагрузки
    # Загружаем оператора до предела (max_load=5). У нас уже 2 контакта.
    for i in range(3):
        client.post("/contacts/", json={"source_id": source_id, "lead_email": f"user_{i}@example.com"})

    # 4. Шестое обращение (должно получить None, так как лимит 5 достигнут)
    response = client.post("/contacts/", json={"source_id": source_id, "lead_email": "user_last@example.com"})
    assert response.status_code == 201
    assert response.json()["operator_id"] is None

    # 5. Тестируем снятие нагрузки
    # Снимаем нагрузку с первого контакта
    response = client.patch(f"/contacts/{first_contact_id}/status?is_active=false")
    assert response.status_code == 200

    # 6. Седьмое обращение (должно быть назначено, так как нагрузка снова 4/5)
    response = client.post("/contacts/", json={"source_id": source_id, "lead_email": "user_reassigned@example.com"})
    assert response.status_code == 201
    assert response.json()["operator_id"] == op_id


def test_operator_crud_updates(client: TestClient):
    """Тестирует CRUD-операции оператора и отображение нагрузки."""

    # 1. Создание оператора
    response = client.post("/operators/", json={"name": "TestOp", "max_load": 2})
    assert response.status_code == 201
    op_id = response.json()["id"]
    assert response.json()["current_load"] == 0

    # 2. Создание источника и обращений для нагрузки
    source = client.post("/sources/", json={"name": "TestSource"}).json()
    client.post(f"/sources/{source['id']}/config", json=[{"operator_id": op_id, "weight": 1}])

    # Контакт 1 (Нагрузка 1/2)
    client.post("/contacts/", json={"source_id": source["id"], "lead_email": "load1@ex.com"})

    # 3. Проверка текущей нагрузки через GET
    response = client.get(f"/operators/")
    op_data = next(item for item in response.json() if item["id"] == op_id)
    assert op_data["current_load"] == 1

    # 4. Обновление (PATCH) - делаем неактивным
    response = client.patch(f"/operators/{op_id}", json={"is_active": False})
    assert response.status_code == 200
    assert response.json()["is_active"] == False
