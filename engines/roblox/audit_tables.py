"""Build the same typed inventories for the Excel, Word and CSV outputs."""
from dataclasses import dataclass, field
import math
import re


GROUPS = {
    "game": ("Игра и развитие", "#285E51", "#E1F1E9"),
    "balance": ("Баланс и существа", "#395486", "#E8EEF9"),
    "studio": ("Карта и устройство Studio", "#5A4782", "#EFE9F8"),
    "config": ("Настройки", "#316069", "#E6F0F1"),
    "roblox": ("Roblox и покупки", "#82491E", "#F8EEE2"),
}

CATEGORIES = {
    "plot": ("Участок", "Участок для размещения игровых объектов или питомцев."),
    "zone": ("Зона", "Зона или секция игрового мира."),
    "shop": ("Магазин", "Ветка, связанная с магазином или торговым NPC."),
    "machine": ("Устройство", "Игровое устройство, станция или тренажёр."),
    "creature": ("Существо", "Модель или контейнер существ."),
    "vehicle": ("Транспорт", "Модель транспорта или ездового объекта."),
    "resource": ("Ресурс", "Ресурс, обозначенный в проекте."),
    "objective": ("Цель", "Игровая цель, обозначенная в проекте."),
    "reward": ("Награда", "Игровая награда, обозначенная в проекте."),
    "other": ("Объект", "Объект, обозначенный в проекте."),
}

OBJECT_FIELDS = {
    "Level": "Уровень", "Capacity": "Вместимость", "Count": "Занято или количество",
    "Banked": "Сохранённое количество", "Full": "Заполнено", "Price": "Цена из атрибута",
    "Income": "Доход из атрибута", "IncomePerSecond": "Доход за секунду", "Grip": "Grip",
    "GripRequired": "Требуется Grip", "GripPerRep": "Grip за повтор", "Health": "Здоровье",
    "Damage": "Урон", "Weight": "Вес выбора", "Speed": "Скорость", "Multiplier": "Множитель",
    "Unlocked": "Открыто", "Rarity": "Редкость", "Cooldown": "Время восстановления",
    "MaxPlayers": "Лимит игроков",
}

KNOWN_SETTINGS = {
    "StreamingEnabled": "Стриминг карты", "StreamingMinRadius": "Ближний радиус стриминга",
    "StreamingTargetRadius": "Целевой радиус стриминга", "StreamOutBehavior": "Выгрузка объектов",
    "StreamingIntegrityMode": "Режим целостности стриминга", "Gravity": "Гравитация",
    "ClockTime": "Время суток", "Brightness": "Яркость", "GlobalShadows": "Тени",
    "MaxPlayers": "Лимит игроков", "RespawnTime": "Время до возрождения",
    "CharacterAutoLoads": "Автоматическое появление игрока",
    "cap_count_activePets": "Активных питомцев в загоне",
    "cap_count_islandPenPets": "Активных питомцев в загоне острова",
    "rate_frac_offlineIncome": "Доля дохода вне игры",
    "maxHours_hours_offlineCap": "Лимит времени офлайн-выплаты",
    "income_mult_penIncome": "Множитель дохода питомца",
    "gripMult_mult_gripGain": "Множитель прироста Grip",
    "price_dollars_auraPrice": "Игровая цена ауры",
    "priceMult_sec_incomePerSale": "Коэффициент продажи в секундах дохода",
    **OBJECT_FIELDS,
}

UNITS = {"studs": "stud", "studsPerSec": "stud/с", "sec": "с", "hours": "ч",
         "min": "мин", "dollars": "игровые $", "count": "шт.", "mult": "×",
         "grip": "Grip", "weight": "вес", "deg": "°", "px": "px", "frac": "доля 0–1",
         "oneIn": "N в «1 из N»", "toggle": "да / нет", "rgb": "RGB",
         "StreamingMinRadius": "stud", "StreamingTargetRadius": "stud", "RespawnTime": "с",
         "Gravity": "stud/с²", "ClockTime": "час суток", "MaxPlayers": "игроков"}

GAME_CONFIG_NAMES = {"PenSlots": "Места в загонах", "PenUpgrade": "Улучшения загонов",
                     "IslandPenSlots": "Загоны острова", "Shop": "Магазин",
                     "Training": "Тренировка", "Auras": "Ауры", "Tame": "Приручение",
                     "SpecimenSizes": "Размеры существ", "SpecimenMutations": "Мутации",
                     "OfflineIncome": "Офлайн-доход", "FuseMachine": "Объединение существ",
                     "FlightShop": "Перелёты", "Graveyard": "Остров", "Dinos": "Существа",
                     "Weather": "Погодные события", "Tutorial": "Обучение", "Camera": "Камера",
                     "RarityText": "Редкость", "Inventory": "Инвентарь", "Herd": "Стадо"}

@dataclass
class Table:
    title: str
    group: str
    note: str
    headers: tuple[str, ...]
    rows: list = field(default_factory=list)
    ids: tuple[int, ...] = ()
    word: tuple[int, ...] | None = None


def number_or_none(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def display(value):
    if value is None:
        return "—"
    if type(value) is bool:
        return "Да" if value else "Нет"
    if isinstance(value, list):
        return " / ".join(display(item) for item in value)
    if type(value) in (int, float):
        number = f"{value:,}" if type(value) is int else f"{value:,.8f}".rstrip("0").rstrip(".")
        return number.replace(",", "\u202f").replace(".", ",")
    return str(value)


def describe(key):
    if key in KNOWN_SETTINGS:
        return KNOWN_SETTINGS[key]
    if match := re.match(r"^(?:level|price)(\d+)_", key):
        return f"Цена для позиции {match[1]}"
    # Preserve the exact key in a separate column. CamelCase labels are a readable fallback.
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", key.split("_")[-1]).strip() or key


def unit(key):
    return UNITS.get(key, UNITS.get(key.split("_")[1], "") if "_" in key else "")


def vector(value):
    if isinstance(value, list) and len(value) == 3:
        return tuple(number_or_none(v) for v in value)
    return (None, None, None)


def source_labels(row, evidence):
    return ", ".join(evidence["sources"][k]["label"] for k in row.get("sources", []))


def natural_id(identifier):
    return tuple(int(chunk) if i%2 else chunk.casefold()
                 for i,chunk in enumerate(re.split(r"(\d+)",identifier)))


def object_role(name, cls):
    norm = re.sub(r"[^a-z]", "", name.lower())
    if norm.endswith(("pens", "plots", "tycoons", "ranches")):
        return "Участки и размещение"
    if norm.endswith(("cliffs", "terrain", "rocks", "ground", "environment")):
        return "Окружение"
    if norm.endswith(("stages", "biomes", "zones", "islands", "rooms")):
        return "Зоны маршрута"
    if norm.endswith(("machines", "stations", "trainers")):
        return "Устройства"
    if "shop" in norm or "vendor" in norm:
        return "Торговля"
    if cls in {"ProximityPrompt", "SpawnLocation", "Seat", "VehicleSeat", "Camera", "Terrain"}:
        return {"ProximityPrompt": "Подсказка взаимодействия", "SpawnLocation": "Точка появления",
                "Seat": "Посадка", "VehicleSeat": "Управление транспортом",
                "Camera": "Камера", "Terrain": "Ландшафт"}[cls]
    return "Группа сцены" if cls in ("Model", "Folder") else "Объект сцены"


def main_tables(report):
    evidence = report["game"]
    tables = []
    if evidence.get("concept"):
        tables.append(Table("Механики", "game", "Описания из игровых фактов и наблюдений.",
            ("Система", "Что происходит", "Источник"),
            [(r["topic"], r["description"], source_labels(r, evidence)) for r in evidence["concept"]]))
    if evidence.get("balance"):
        tables.append(Table("Баланс", "balance", "Единицы указаны в каждой строке. Пустое значение означает отсутствие числа.",
            ("Название", "Категория", "Значение", "Единица", "Как читать", "Источник"),
            [(r["item"], r["category"], r.get("value"), r["unit"], r["detail"], source_labels(r, evidence))
             for r in sorted(evidence["balance"], key=lambda r: (r["category"].casefold(),r["item"].casefold()))],
             word=(0, 1, 2, 3, 4)))
    if evidence.get("monetization"):
        tables.append(Table("Модель покупок", "roblox", "Подборка из игровых фактов. Публичный каталог выводится отдельно.",
            ("Название", "Тип", "Robux", "Что даёт", "Польза", "Статус", "Источник"),
            [(r["offer"], r["type"], r.get("robux"), r["what_you_get"], r["player_value"], r["status"], source_labels(r, evidence))
             for r in sorted(evidence["monetization"], key=lambda r: (r["type"].casefold(),r["offer"].casefold()))],
             word=(0, 1, 2, 3, 5)))
    for register in evidence.get("registers", []):
        columns = list(register.get("columns", []))
        matrix = []
        for r in sorted(register["rows"], key=lambda r: (r["type"].casefold(),natural_id(r["id"]),r["name"].casefold())):
            matrix.append([r["name"], r["id"], r["type"], r["description"],
                           *(r.get("values", {}).get(c["key"]) for c in columns), source_labels(r, evidence)])
        if matrix:
            tables.append(Table(register["title"], register["group"],
                register.get("note", "Сведения о записях и ссылки на подтверждающие материалы."),
                ("Название", "ID", "Тип", "Что это", *(c["label"] for c in columns), "Источник"),
                matrix, (1,), tuple(range(min(7,4+len(columns))))))
    tables.extend(scene_tables(report.get("scene") or {}))
    tables.extend(public_tables(report))
    if play:=report.get("playtest"):
        observed=play.get("afterKeyboard",{}).get("observed",{})
        rows=[
            ("Режим",play.get("mode"),"Условия приложенного прогона."),
            ("Итоговое состояние Studio",play.get("endState"),"Режим после прогона."),
            ("Ввод",play.get("afterKeyboard",{}).get("sequence"),"Проверенная последовательность ввода."),
            ("Готовность профиля",observed.get("profileReady"),"Из файла наблюдений."),
            ("Интерфейс в клиенте",observed.get("gui"),"Сохранённые названия экранов."),
            ("Время замера, с",observed.get("time"),"Время от начала прогона до замера."),
        ]
        tables.append(Table("Плейтест","studio","Наблюдения из приложенного прогона. Полный журнал в данных отчёта.",
                            ("Проверка","Результат","Что означает"),[r for r in rows if r[1] is not None]))
    return tables


def scene_tables(scene):
    result = []
    d = scene.get("details", {})
    branches = d.get("map", [])
    if not branches:
        branches = [{"id": "Workspace."+name, "name": name, "class": None,
                     "total": sum(counts.values())} for name, counts in scene.get("workspace_groups", {}).items()]
    if branches:
        rows, bounds = [], []
        for v in sorted(branches,key=lambda r:(-r["total"],r["id"].casefold())):
            rows.append((v["name"],v["id"],v.get("class"),object_role(v["name"],v.get("class")),v["total"],
                         v.get("parts"),v.get("collide"),v.get("anchored"),v.get("invisible")))
            if v.get("bounds"):
                bounds.append((v["name"],v["id"],*vector(v["bounds"][0]),*vector(v["bounds"][1])))
        result.append(Table("Карта", "studio",
            "Число объектов включает корень ветки. Назначение по имени и классу ориентировочное.",
            ("Объект", "Путь в Studio", "Класс", "Назначение", "Объектов", "Деталей", "Коллизии", "Закреплены", "Прозрачность ≥0,99"),
            rows,(1,),(0,1,2,3,4,5)))
        if bounds:
            result.append(Table("Границы карты","studio","Координаты пространства в stud. Y — высота. Включены невидимые детали.",
                                ("Объект","Путь в Studio","X мин.","Y мин.","Z мин.","X макс.","Y макс.","Z макс."),
                                bounds,(1,), (0,1,2,3,4,5,6,7)))
    resources = [(service,sum(stats.get("classes",{}).values())-(1 if stats.get("classes",{}).get(service) else 0),
                  stats.get("classes",{}).get("MeshPart",0),stats.get("classes",{}).get("Sound",0),
                  sum(stats.get("effects_enabled",{}).values()))
                 for service,stats in scene.get("services",{}).items()]
    if resources:
        result.append(Table("Сервисы Roblox","studio",
            "Счётчики сохранённой сцены. Число объектов не измеряет FPS и память.",
            ("Сервис","Потомков","MeshPart","Sound","Активных эффектов"),sorted(resources,key=lambda r:(-r[1],r[0])),
            (0,)))
    for cat,(label,meaning) in CATEGORIES.items():
        subset=[o for o in d.get("objects",[]) if o["category"]==cat]
        if not subset:
            continue
        basic = [(o["name"],o["id"],o["class"],meaning) for o in subset]
        def prop(row,key):
            return row.get("properties",{}).get(key) if isinstance(row.get("properties"),dict) else None
        if cat=="plot":
            rows=[r+tuple(prop(o,k) for k in ("Level","Count","Capacity","Income"))+vector(o.get("position"))
                  for o,r in zip(subset,basic)]
            result.append(Table("Участки", "studio",
                "Уровень, заполнение и доход считываются из атрибутов найденного объекта. Пустое поле неизвестно.",
                ("Участок","ID или путь","Класс","Что это","Уровень","Занято","Вместимость","Доход из атрибута","X","Y","Z"),
                rows,(1,),(0,1,4,5,6,7)))
        else:
            title, group = {
                "zone":("Зоны","studio"), "machine":("Тренировки и устройства","balance"), "shop":("Точки торговли","studio"),
                "creature":("Существа и риги","balance"), "vehicle":("Транспорт","game"),
                "resource":("Ресурсы","game"), "objective":("Цели","game"), "reward":("Награды","game"),
                "other":("Другие объекты","studio"),
            }[cat]
            rows=[r+tuple(prop(o,k) for k in ("Level","Price","GripPerRep","Rarity","IncomePerSecond"))+
                  vector(o.get("position"))+vector(o.get("size")) for o,r in zip(subset,basic)]
            headers=("Название","ID или путь","Класс","Что это","Уровень","Цена из атрибута","Grip за повтор",
                     "Редкость","Доход за секунду","X","Y","Z","Ширина","Высота","Длина")
            keep=[i for i in range(len(headers)) if i<4 or any(row[i] is not None for row in rows)]
            word_indices=[i for i,c in enumerate(keep) if c in (0,1,2,4,5,6,7,8)]
            result.append(Table(title,group,
                f"{label} по имени контейнера либо атрибуту AuditCategory. Координаты и размеры в stud. Цена дана в единице исходного атрибута.",
                tuple(headers[i] for i in keep),[tuple(row[i] for i in keep) for row in rows],(1,),
                tuple(word_indices[:7])))
    if points:=d.get("points",[]):
        result.append(Table("Точки и подсказки","studio","Включение и координаты относятся к снимку Edit.",
            ("Название","ID или путь","Класс","Действие","Включена","Дальность, stud","Удержание, с","X","Y","Z"),
            [(r["name"],r["id"],r["class"],r.get("action"),r.get("enabled"),r.get("distance"),r.get("hold"),
              *vector(r.get("position"))) for r in points],(1,),(0,1,2,3,4,5)))
    settings = list(scene.get("settings",{}).items())+[("Lighting",scene.get("lighting",{}))]
    core_parms = [(section,describe(k),v,unit(k),section,k) for section,fields in settings
                  if isinstance(fields,dict) for k,v in sorted(fields.items())]
    if core_parms:
        result.append(Table("Настройки сцены","config","Настройки движка и света из исходной сцены.",
                            ("Блок","Параметр","Значение","Единица","Путь","Поле"),
                            core_parms,(4,5),(0,1,2,3,5)))
    if parameters := d.get("parameters",[]):
        def config_name(r):
            items=r["id"].split(".")
            for item in items[1:] if len(items)>1 else items:
                if item in GAME_CONFIG_NAMES:
                    return GAME_CONFIG_NAMES[item]
            return items[1] if len(items)>1 else r.get("service","")
        values=[]
        domain_counts={}
        capacities=[]
        capacity_keys={"cap_count_activePets","cap_count_islandPenPets","Capacity","MaxSlots","SlotCount"}
        for r in parameters:
            pairs = r.get("values", [[r.get("key"),r.get("value")]])
            for key, v in pairs:
                domain = config_name(r)
                values.append((domain,describe(key),v,unit(key),r["id"],key,r["class"]))
                domain_counts[domain] = domain_counts.get(domain,0)+1
                if key in capacity_keys and number_or_none(v) is not None:
                    capacities.append((r["name"],r["id"],domain,v,key))
        values.sort(key=lambda r:(r[0].casefold(),r[4].casefold(),r[5].casefold()))
        result.append(Table("Параметры Studio","config",
            "Числовые атрибуты, флаги и размеры. Исходный ключ и путь сохранены для повторного поиска.",
            ("Блок","Параметр","Значение","Единица","Путь в Studio","Ключ","Класс"), values,(4,5),()))
        result.append(Table("Указатель настроек","config",
            "Полные значения этих блоков доступны на листе «Параметры Studio».",
            ("Блок","Параметров"),sorted(domain_counts.items(),key=lambda x:x[0].casefold())))
        if capacities:
            result.append(Table("Уровни вместимости","balance",
                "Фактические поля вместимости. Цены или переходы между уровнями добавляются только по подтверждённым правилам.",
                ("Название","ID уровня или объекта","Блок","Мест","Ключ вместимости"),
                sorted(capacities,key=lambda r:(r[2],r[3],r[0])),(1,)))
    return result


def offer_category(name, kind):
    if kind == "Game Pass":
        return "Пропуски"
    for tokens,label in [
        (r"egg|advent|calendar","Сезон и коллекция"),(r"revive|continue","Продолжение игры"),
        (r"skin|outfit|cosmetic","Косметика"),(r"machine|train|stamina|grip|boost|luck","Ускорение"),
        (r"currency|gems|cash|coins|money|\$","Валюта и доход"),(r"travel|pteranodon|teleport","Перемещение"),
        (r"bundle|pack","Наборы"),(r"fuse","Объединение"),(r"summon|storm|meteor","События")]:
        if re.search(tokens,name,re.I):
            return label
    return "Другие предложения"


def public_tables(report):
    p=report.get("public") or {}
    scene=report.get("scene") or {}
    meta=p.get("game") or {}
    creator=meta.get("creator") or {}
    place_id = p.get("place_id") or meta.get("rootPlaceId") or scene.get("place_id")
    passport = [
        ("Название",meta.get("name") or report["title"],"Публичное название либо название из аудита."),
        ("Place ID",str(place_id) if place_id else None,"ID места Roblox."),
        ("Universe ID",str(p.get("universe_id") or meta.get("id") or scene.get("universe_id") or "") or None,"ID игры в Roblox."),
        ("Автор",creator.get("name"),"Группа или пользователь из Roblox Games API."),
        ("Макс. игроков",meta.get("maxPlayers"),"Лимит опубликованной игры."),
        ("Посещения",meta.get("visits"),"Публичный накопленный счётчик."),
        ("В игре",meta.get("playing"),"Онлайн на момент запроса."),
        ("В избранном",meta.get("favoritedCount"),"Публичный счётчик."),
        ("Создана, UTC",meta.get("created"),"Дата создания игры."),
        ("Обновлена, UTC",meta.get("updated"),"Дата обновления по API."),
        ("Снято, UTC",p.get("captured_at"),"Момент получения публичных данных."),
    ]
    outputs=[Table("Паспорт Roblox","roblox",
        "Публичная статистика относится к моменту замера. Пустые значения не предоставлены источником.",
        ("Поле","Значение","Что означает"),[r for r in passport if r[1] is not None])]
    offers = p.get("offers",[])
    if offers:
        items = []
        for r in offers:
            name=r["name"]
            typ=r["type"]
            desc = r.get("description") or (
                "Пропуск, описание не получено." if typ=="Game Pass" else "Товар, описание не получено.")
            items.append((name,r["id"],typ,offer_category(name,typ),r.get("price"),desc,
                          "В продаже" if r.get("for_sale") is True else "Снят с продажи" if r.get("for_sale") is False else None,
                          r.get("product_id"),r.get("updated")))
        items.sort(key=lambda r:(r[2]!="Game Pass",r[3],r[0].casefold(),r[1]))
        outputs.append(Table("Каталог Robux","roblox",
            "Цена базовая, статус из API. Видимость позиции в игровой витрине зависит от версии, игрока и события.",
            ("Название","ID записи","Тип","Категория","Robux","Что даёт","Статус API","Product ID","Обновлён, UTC"),
            items,(1,7),(0,1,2,4,5,6)))
    return outputs
