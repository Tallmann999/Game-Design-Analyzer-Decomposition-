"""Read typed audit inputs and retrieve optional public Roblox metadata."""
from datetime import datetime, timezone
import json
import re
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


def json_file(path):
    with path.open(encoding="utf-8-sig") as file:
        value = json.load(file, parse_constant=lambda v: invalid("Недопустимое число " + v))
    # Studio MCP transports an encoded JSON string in some clients.
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: ожидается объект JSON")
    return value


def invalid(message):
    raise ValueError(message)


def require_words(row, keys, label):
    if not isinstance(row,dict) or any(not isinstance(row.get(k),str) or not row[k].strip() for k in keys):
        raise ValueError(f"{label}: нужны текстовые поля {', '.join(keys)}")


def merge_details(scene, detail_paths):
    if not detail_paths:
        return
    if not scene or not scene.get("scene_key"):
        raise ValueError("--details требует основной снимок Studio версии 2")
    kinds = {"map","objects","points","parameters"}
    pages = {}
    metadata = {}
    for path in detail_paths:
        part=json_file(path)
        key=part.get("kind")
        if (part.get("schema_version")!=2 or part.get("source_context")!="studio_detail"
                or part.get("scene_key")!=scene["scene_key"] or key not in kinds):
            raise ValueError(f"{path.name}: раздел не относится к выбранному снимку Studio")
        n, count, total = (part.get(k) for k in ("page","pages","total"))
        if any(type(x) is not int for x in (n,count,total)) or not 1<=n<=count or total<0:
            raise ValueError(f"{path.name}: неверные номера страниц или число строк")
        if key in metadata and metadata[key]!=(count,total):
            raise ValueError(f"{key}: число страниц изменилось. Повторно снимите этот раздел целиком")
        metadata[key]=(count,total)
        data = part.get("rows")
        if not isinstance(data,list) or (key,n) in pages:
            raise ValueError(f"{path.name}: нет массива rows или страница дублируется")
        for row in data:
            require_words(row,("name","id","class"),path.name)
            if key=="map" and (type(row.get("total")) is not int or row["total"]<1):
                raise ValueError(f"{path.name}: неверный счётчик ветки")
            if key=="objects" and row.get("category") not in {"plot","zone","machine","shop","creature","vehicle","resource","objective","reward","other"}:
                raise ValueError(f"{path.name}: неизвестная категория объекта")
            if key=="parameters":
                values=row.get("values")
                if not isinstance(values,list) or any(not isinstance(pair,list) or len(pair)!=2
                       or not isinstance(pair[0],str) for pair in values):
                    raise ValueError(f"{path.name}: нужен список пар ключ–значение")
        pages[key,n]=data
    scene["details"]={}
    scene["detail_sections"]={}
    for key,(count,total) in metadata.items():
        missing=[n for n in range(1,count+1) if (key,n) not in pages]
        if missing:
            raise ValueError(f"{key}: загрузите страницы {', '.join(map(str,missing))}")
        rows=[row for i in range(1,count+1) for row in pages[key,i]]
        if len(rows)!=total:
            raise ValueError(f"{key}: сумма строк не совпадает с заявленным числом {total}")
        if key!="parameters" and len({row["id"] for row in rows})!=total:
            raise ValueError(f"{key}: повторные пути. Повторите съёмку неподвижной сцены")
        scene["details"][key]=rows
        scene["detail_sections"][key]={"pages":count,"rows":total}


def read_public(path):
    p=json_file(path)
    if p.get("schema_version")!=1 or not str(p.get("place_id","")).isdigit():
        raise ValueError(f"{path.name}: ожидается публичный снимок schema_version 1 с place_id")
    offers=p.get("offers",[])
    if not isinstance(offers,list) or not isinstance(p.get("game",{}),dict):
        raise ValueError(f"{path.name}: поля game и offers имеют неверный тип")
    seen=set()
    for r in offers:
        require_words(r,("name","id","type"),path.name)
        if r["type"] not in ("Developer Product","Game Pass") or not r["id"].isdigit():
            raise ValueError(f"{path.name}: неверный тип или ID товара")
        key=(r["type"],r["id"])
        if key in seen:
            raise ValueError(f"{path.name}: повторяется ID товара {r['id']}")
        seen.add(key)
        price=r.get("price")
        if price is not None and (type(price) is not int or price < 0):
            raise ValueError(f"{path.name}: цены в Robux должны быть целыми неотрицательными числами")
    return p


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def request_json(endpoint, query=None):
    if query:
        endpoint+="?"+urlencode(query)
    req=Request(endpoint,headers={"Accept":"application/json","User-Agent":"Roblox-Game-Audit/2.0"})
    with build_opener(NoRedirect).open(req, timeout=10) as response:
        payload = response.read(8_000_001)
    if len(payload)>8_000_000:
        raise ValueError("Ответ Roblox слишком большой")
    data=json.loads(payload)
    if isinstance(data,str):
        data=json.loads(data)
    if not isinstance(data,dict):
        raise ValueError("Неожиданный формат Roblox API")
    return data


def listing(endpoint, item_key, token_key, query):
    seen=set()
    cursor=None
    for _ in range(30):
        params=dict(query)
        if cursor:
            params["pageToken" if token_key=="nextPageToken" else "cursor"]=cursor
        p=request_json(endpoint,params)
        part=p.get(item_key)
        if not isinstance(part,list):
            raise ValueError(f"В ответе API отсутствует массив {item_key}")
        yield from part
        cursor=p.get(token_key)
        if not cursor:
            return
        if not isinstance(cursor,str) or cursor in seen:
            raise ValueError("API вернул неверный или повторный указатель страницы")
        seen.add(cursor)
    raise ValueError("API вернул больше 30 страниц")


def offer(row, kind):
    product = kind=="Developer Product"
    ident=row.get("DeveloperProductId" if product else "id")
    name=row.get("displayName") or row.get("Name" if product else "name")
    if not str(ident).isdigit() or not isinstance(name,str) or not name.strip():
        raise ValueError("Некорректная запись каталога")
    price = row.get("PriceInRobux" if product else "price")
    return {"id":str(ident),"type":kind,"name":name,
        "product_id":str(product_id) if (product_id:=row.get("ProductId" if product else "productId")) is not None else None,
        "price":price if type(price) is int and price>=0 else None,
        "for_sale":row.get("IsForSale" if product else "isForSale"),
        "description":row.get("displayDescription") or row.get("Description" if product else "description"),
        "updated":row.get("Updated" if product else "updated")}


def fetch_public(place_id):
    place_id=str(place_id)
    if not re.fullmatch(r"[1-9][0-9]{0,20}",place_id):
        raise ValueError("Для получения публичных данных нужен ненулевой Place ID")
    api="https://apis.roblox.com"
    base=f"{api}/universes/v1/places/{place_id}/universe"
    sources = {"Место и игра":base}
    result={"schema_version":1,"place_id":place_id,"captured_at":datetime.now(timezone.utc).isoformat(),
            "game":{},"offers":[],"sources":sources,"gaps":[]}
    try:
        uid=request_json(base).get("universeId")
        if not re.fullmatch(r"[1-9][0-9]{0,20}",str(uid)):
            raise ValueError("Roblox не вернул Universe ID")
        result["universe_id"]=str(uid)
    except (OSError,ValueError,TypeError) as exc:
        result["gaps"].append(f"Публичные данные недоступны: {exc}")
        return result

    endpoint="https://games.roblox.com/v1/games"
    sources["Паспорт игры"]=endpoint+"?"+urlencode({"universeIds":uid})
    try:
        rows=request_json(endpoint,{"universeIds":uid}).get("data",[])
        meta=next((x for x in rows if str(x.get("id"))==str(uid)),None)
        if meta is None:
            raise ValueError("Нет записи игры в Roblox API")
        result["game"]=meta
    except (OSError,ValueError,AttributeError,TypeError) as exc:
        result["gaps"].append(f"Паспорт Roblox недоступен: {exc}")

    catalogs=[
        ("Game Pass",f"{api}/game-passes/v1/universes/{uid}/game-passes","gamePasses","nextPageToken",
         {"passView":"Full","pageSize":50}),
        ("Developer Product",f"{api}/developer-products/v2/universes/{uid}/developerproducts",
         "developerProducts","nextPageCursor",{"limit":100}),
    ]
    for kind,endpoint,rows,cursor,params in catalogs:
        sources[kind]=endpoint+"?"+urlencode(params)
        try:
            values=[offer(row,kind) for row in listing(endpoint,rows,cursor,params)]
            if len({r["id"] for r in values})!=len(values):
                raise ValueError("API вернул дублирующиеся ID")
            result["offers"].extend(values)
        except (OSError,ValueError,AttributeError,TypeError) as exc:
            result["gaps"].append(f"Каталог {kind} недоступен: {exc}")
    return result
