"""Write the audit's portable Excel, Word and CSV presentation."""
import csv
from io import BytesIO
from pathlib import Path
import math
import re
import sys
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from audit_tables import GROUPS, display
from concept_document import W, R, RELS, link_url

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"vendor"))
import xlsxwriter

WORKBOOK="Таблицы аудита.xlsx"
DOCS="Справочники Word"
GUIDES=[
    ("01 Баланс, существа и развитие.docx","Баланс, существа и развитие",("#395486"),{"game","balance"}),
    ("02 Карта и настройки Studio.docx","Карта и настройки Studio",("#5A4782"),{"studio","config"}),
    ("03 Данные Roblox и покупки.docx","Данные Roblox и покупки",("#82491E"),{"roblox"}),
]
WORD_LIMIT=300


def safe_tab(title, names):
    base=re.sub(r"[\[\]:*?/\\\x00-\x1f]"," ",title).strip(" '.") or "Раздел"
    if base.lower()=="history":
        base="History Roblox"
    n=base[:31].rstrip(" '.")
    i=2
    while n.casefold() in names:
        postfix=f" {i}"
        n=base[:31-len(postfix)]+postfix
        i+=1
    names.add(n.casefold())
    return n


def xl_value(value, identifier=False):
    if value is None:
        return None
    if isinstance(value,bool) or isinstance(value,list):
        return display(value)
    if identifier or type(value) is int and abs(value)>=10**15:
        return str(value)
    if type(value) in (float,int):
        return value if math.isfinite(value) else None
    return str(value)


def width_for(header, index, table):
    values=[str(x[index]) for x in table.rows[:180] if x[index] is not None]
    longest=max((len(v) for v in values),default=0)
    if index in table.ids:
        return min(51,max(18,len(header)+4,min(longest,46)+2))
    if "Что" in header or "Описание" in header or "Назначение" in header:
        return 43
    return max(13,min(42,max(len(header)+4,min(longest,36)+2)))


def workbook_file(path, title, tables):
    names={"навигатор"}
    ordered=[t for group in GROUPS for t in tables if t.group==group]
    paths=[(safe_tab(t.title,names),t) for t in ordered]
    with xlsxwriter.Workbook(path,{"strings_to_formulas":False,"strings_to_urls":False,
                                 "strings_to_numbers":False}) as wb:
        wb.set_properties({"title":f"Аудит Roblox: {title}","subject":"Roblox Game Audit v2"})
        nav=wb.add_worksheet("Навигатор")
        nav.set_tab_color("#233B50")
        nav.hide_gridlines(2)
        nav.set_column(0,0,2.4)
        nav.set_column(1,1,29)
        nav.set_column(2,2,76)
        nav.set_column(3,3,14)
        title_fmt=wb.add_format({"font_name":"Calibri","font_size":18,"bold":True,"font_color":"#233B50","valign":"vcenter"})
        normal=wb.add_format({"font_name":"Calibri","font_size":10,"font_color":"#233B50","valign":"vcenter"})
        count=wb.add_format({"font_name":"Calibri","font_size":10,"align":"right","valign":"vcenter","num_format":"#,##0"})
        link=wb.add_format({"font_name":"Calibri","font_size":10,"underline":1,"bold":True,"font_color":"#145D8A","valign":"vcenter"})
        nav.set_zoom(95)
        nav.merge_range("B2:D2",title+" — справочник аудита",title_fmt)
        nav.set_row(1,27)
        nav.merge_range("B4:D4","Выберите раздел. Пустая ячейка означает, что исходное значение отсутствует.",normal)
        headers={}
        row=5
        for group,(label,color,pale) in GROUPS.items():
            items=[(name,t) for name,t in paths if t.group==group]
            if not items:
                continue
            band=wb.add_format({"font_name":"Calibri","bold":True,"bg_color":pale,"font_color":color,"valign":"vcenter"})
            nav.merge_range(row,1,row,3,label,band)
            nav.set_row(row,23)
            row+=1
            for name,t in items:
                nav.write_url(row,1,"internal:'"+name.replace("'","''")+"'!B2",link,name)
                nav.write_string(row,2,t.note[:122],normal)
                nav.write_number(row,3,len(t.rows),count)
                nav.set_row(row,16)
                row+=1
            row+=1
        nav.set_landscape()
        nav.fit_to_pages(1,1)
        nav.print_area(0,1,row-1,3)
        for name,t in paths:
            _,accent,pale=GROUPS[t.group]
            sh=wb.add_worksheet(name)
            sh.set_tab_color(accent)
            sh.hide_gridlines(2)
            sh.set_column(0,0,2.4)
            sh.set_zoom(90)
            cols=len(t.headers)
            widths=[width_for(h,i,t) for i,h in enumerate(t.headers)]
            for i,width in enumerate(widths,1):
                sh.set_column(i,i,width)
            sh.merge_range(1,1,1,cols,t.title,title_fmt)
            sh.set_row(1,26)
            sh.write_url(2,1,"internal:'Навигатор'!B2",link,"К навигатору")
            sh.merge_range(4,1,4,cols,t.note,wb.add_format({"font_name":"Calibri","font_size":10,"font_color":"#516477","italic":True,
                                               "text_wrap":True,"valign":"vcenter"}))
            sh.set_row(4,27 if len(t.note)>108 else 21)
            sh.freeze_panes(8,min(cols,3))
            sh.set_landscape()
            sh.set_paper(9)
            sh.set_margins(.25,.25,.25,.25)
            sh.fit_to_pages(1,0)
            sh.repeat_rows(7)
            header=headers.get(accent)
            if header is None:
                header=wb.add_format({"font_name":"Calibri","font_size":10,"bold":True,"bg_color":accent,
                    "font_color":"white","text_wrap":True,"align":"center","valign":"vcenter",
                    "right":1,"right_color":"#FFFFFF"})
                headers[accent]=header
            sh.set_row(7,28)
            if not t.rows:
                for i,label in enumerate(t.headers,1): sh.write_string(7,i,label,header)
                sh.write_string(8,1,"Нет подтверждённых записей.",normal)
                continue
            sh.add_table(7,1,7+len(t.rows),cols,{
                "name":f"AuditTable{len(wb.worksheets())}","style":"Table Style Light 1",
                "columns":[{"header":h,"header_format":header} for h in t.headers],
            })
            styles={}
            for q,row_values in enumerate(t.rows,8):
                multiline=1
                for j,raw in enumerate(row_values):
                    val=xl_value(raw,j in t.ids)
                    kind="integer" if type(val) is int else "decimal" if type(val) is float else "text"
                    color = pale if q%2==0 else "#FFFFFF"
                    k=(kind,color)
                    if k not in styles:
                        attrs={"font_name":"Calibri","font_size":10,"font_color":"#20303D","bg_color":color,
                               "valign":"vcenter","indent":1}
                        if kind=="text":
                            attrs.update(align="left",text_wrap=True)
                        else:
                            attrs.update(align="right",num_format="#,##0" if kind=="integer" else "#,##0.0#######")
                        styles[k]=wb.add_format(attrs)
                    fmt=styles[k]
                    if val is None:
                        sh.write_blank(q,j+1,None,fmt)
                    elif kind=="text":
                        sh.write_string(q,j+1,val,fmt)
                        multiline=max(multiline,*(max(1,math.ceil(len(line)/max(10,widths[j]-2))) for line in val.split("\n")))
                    else:
                        sh.write_number(q,j+1,val,fmt)
                sh.set_row(q,min(103,14*multiline))
            if t.title=="Карта" and "Объектов" in t.headers and len(t.rows)>1:
                # The Word guide carries the same counts as a printable table.
                chart=wb.add_chart({"type":"bar"})
                last=7+min(8,len(t.rows))
                chart.add_series({"categories":[name,8,1,last,1],
                    "values":[name,8,t.headers.index("Объектов")+1,last,t.headers.index("Объектов")+1],
                    "fill":{"color":accent},"border":{"none":True}})
                chart.set_title({"name":"Крупнейшие ветки карты"})
                chart.set_legend({"none":True})
                chart.set_x_axis({"name":"Число объектов","major_gridlines":{"visible":True}})
                chart.set_y_axis({"reverse":True})
                chart.set_size({"width":550,"height":330})
                sh.insert_chart(7,cols+2,chart)
    return paths


def element(p, local, attrs=None):
    e=ET.Element(f"{{{W}}}{local}",{f"{{{W}}}{k}":str(v) for k,v in (attrs or {}).items()})
    if p is not None:
        p.append(e)
    return e


def paragraph(parent, value, style=None, size=22, color="253545", bold=False, align=None, keep=False, after=95, before=0):
    p=element(parent,"p")
    prop=element(p,"pPr")
    if style: element(prop,"pStyle",{"val":style})
    if keep: element(prop,"keepNext")
    element(prop,"spacing",{"before":before,"after":after,"line":242,"lineRule":"auto"})
    if align: element(prop,"jc",{"val":align})
    r=element(p,"r")
    rp=element(r,"rPr")
    element(rp,"rFonts",{"ascii":"Calibri","hAnsi":"Calibri","cs":"Calibri"})
    if bold: element(rp,"b")
    element(rp,"color",{"val":color})
    element(rp,"sz",{"val":size})
    for i,line in enumerate(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]","",str(value)).split("\n")):
        if i: element(r,"br")
        text=element(r,"t")
        text.set("{http://www.w3.org/XML/1998/namespace}space","preserve")
        text.text=line
    return p,r


def word_table(parent, table, color, indices):
    headers=[table.headers[i] for i in indices]
    formatted=[tuple(display(row[i]) for i in indices) for row in table.rows[:WORD_LIMIT]]
    weights=[]
    for i,label in enumerate(headers):
        length=max((len(row[i]) for row in formatted[:60]),default=0)
        minimum=14 if label in ("ID","ID записи","Класс","Название","Включена") else 10
        weights.append(max(minimum,min(42,max(len(label),length)+1)))
    widths=[round(9620*w/sum(weights)) for w in weights]
    t=element(parent,"tbl")
    pr=element(t,"tblPr")
    element(pr,"tblW",{"type":"dxa","w":sum(widths)})
    borders=element(pr,"tblBorders")
    for side in ("top","bottom","insideH"):
        element(borders,side,{"val":"single","sz":"5","color":"D7E0E5"})
    element(pr,"tblLayout",{"type":"fixed"})
    margin=element(pr,"tblCellMar")
    for sd,n in (("top",44),("bottom",44),("left",94),("right",94)):
        element(margin,sd,{"type":"dxa","w":n})
    grid=element(t,"tblGrid")
    for width in widths: element(grid,"gridCol",{"w":width})
    for j,row in enumerate([headers,*formatted]):
        tr=element(t,"tr")
        trp=element(tr,"trPr")
        element(trp,"cantSplit")
        if j==0: element(trp,"tblHeader")
        for i,v in enumerate(row):
            tc=element(tr,"tc")
            tcpr=element(tc,"tcPr")
            element(tcpr,"tcW",{"type":"dxa","w":widths[i]})
            if j==0 or j%2==0: element(tcpr,"shd",{"fill":color if j==0 else "F1F5F6"})
            element(tcpr,"vAlign",{"val":"center"})
            src=table.rows[j-1][indices[i]] if j else None
            paragraph(tc,v,size=19,color="FFFFFF" if j==0 else "183449",bold=j==0,keep=j==0,
                      align="right" if type(src) in (float,int) else None,after=22)


def external(paragraph_node,run,rels,target):
    rid=f"auditLink{len(rels)+1}"
    ET.SubElement(rels,f"{{{RELS}}}Relationship",{"Id":rid,"Type":R+"/hyperlink",
        "Target":link_url(target),"TargetMode":"External"})
    h=ET.SubElement(paragraph_node,f"{{{W}}}hyperlink",{f"{{{R}}}id":rid})
    paragraph_node.remove(run)
    h.append(run)


def word_file(path,title,report,blocks,color,groups):
    document="word/document.xml"
    relations="word/_rels/document.xml.rels"
    with ZipFile(ROOT/"templates"/"concept.docx") as source:
        original=ET.fromstring(source.read(document))
        rels=ET.fromstring(source.read(relations))
        newdoc=element(None,"document")
        body=element(newdoc,"body")
        paragraph(body,title,"Title",size=44,bold=True,color=color,keep=True)
        paragraph(body,report["title"],"Heading2",size=28,bold=True,color="29475B",keep=True)
        scene=report.get("scene") or {}
        moment=(report["game"].get("as_of") or scene.get("captured_at") or (report.get("public") or {}).get("captured_at"))
        if moment: paragraph(body,"Срез данных: "+str(moment))
        p,r=paragraph(body,f"Открыть книгу «{WORKBOOK}» для поиска по ID, сортировки и фильтров.",size=20,color="145D8A")
        external(p,r,rels,"../"+WORKBOOK)
        if not blocks:
            paragraph(body,"Дополнительные данные для этого раздела не предоставлены.")
        for table in blocks:
            paragraph(body,table.title,"Heading1",size=30,bold=True,color=color,keep=True,before=155)
            paragraph(body,table.note,size=20,color="536778",keep=True)
            indices=table.word if table.word is not None else tuple(range(min(len(table.headers),7)))
            if indices and table.rows:
                word_table(body,table,color,indices)
                if len(table.rows)>WORD_LIMIT:
                    paragraph(body,f"Показано {WORD_LIMIT} из {len(table.rows)} записей. Полный реестр находится в книге Excel.",size=20)
            elif table.rows:
                paragraph(body,f"Полный реестр ({len(table.rows)} записей) находится в книге Excel.",size=20)
            else:
                paragraph(body,"Подтверждённых записей нет.",size=20)
        notes=["game","balance","concept"] if "balance" in groups else \
              ["scene"] if "studio" in groups else ["monetization"]
        for key in notes:
            if gap:=report["game"].get("gaps",{}).get(key): paragraph(body,gap,size=20,color="536778")
        if "roblox" in groups:
            p=report.get("public") or {}
            for gap in p.get("gaps",[]): paragraph(body,gap,size=20,color="536778")
            if report.get("roblox_url"):
                line,run=paragraph(body,"Страница игры в Roblox",size=20,color="145D8A")
                external(line,run,rels,report["roblox_url"])
            for label,url in p.get("sources",{}).items():
                if isinstance(url,str) and url.startswith(("https://apis.roblox.com/","https://games.roblox.com/")):
                    line,run=paragraph(body,label,size=20,color="145D8A")
                    external(line,run,rels,url)
        if "studio" in groups:
            for msg in scene.get("unresolved",[]):
                paragraph(body,"Ограничение проверки: "+msg,size=20,color="536778")
        if len(body) and body[-1].tag==f"{{{W}}}tbl":
            paragraph(body,"",size=2,after=0)
        section=original.find(f"{{{W}}}body/{{{W}}}sectPr")
        if section is not None: body.append(section)
        newparts={document:newdoc,relations:rels}
        with ZipFile(path,"w",compression=ZIP_DEFLATED) as out:
            for item in source.infolist():
                value=ET.tostring(newparts[item.filename],encoding="utf-8",xml_declaration=True) \
                    if item.filename in newparts else source.read(item)
                out.writestr(item,value)


def write_csv(folder, named):
    for name,t in named:
        filename=re.sub(r'[<>:"/\\|?*]'," ",name).strip().rstrip(".")
        if filename.upper() in {"CON","NUL","PRN","AUX",*(f"COM{i}" for i in range(1,10)),
                                *(f"LPT{i}" for i in range(1,10))}: filename+="_"
        with (folder/(filename+".csv")).open("w",encoding="utf-8-sig",newline="") as file:
            csvout=csv.writer(file,quoting=csv.QUOTE_ALL)
            def cell(v):
                if v is None: return ""
                if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")): return "'"+v
                return display(v) if isinstance(v,(bool,list)) else v
            csvout.writerow([cell(h) for h in t.headers])
            csvout.writerows([cell(v) for v in row] for row in t.rows)


def presentation(folder,report,tables):
    word=folder/DOCS
    csv_dir=folder/"Таблицы CSV"
    word.mkdir()
    csv_dir.mkdir()
    named=workbook_file(folder/WORKBOOK,report["title"],tables)
    write_csv(csv_dir,named)
    for filename,title,color,groups in GUIDES:
        blocks=[t for t in tables if t.group in groups]
        word_file(word/filename,title,report,blocks,color.removeprefix("#"),groups)
