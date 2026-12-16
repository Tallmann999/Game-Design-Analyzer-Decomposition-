"""Локальные проверки на синтетических примерах без сети."""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0,str(TOOLS))
import artwork
from PIL import Image

def picture(fmt="PNG",size=(8,12)):
    buf=io.BytesIO()
    Image.new("RGB",size,"#c67b3a").save(buf,fmt)
    return buf.getvalue()


def archive(**entries):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for key,data in entries.items():
            z.writestr(key,data)
    return buf.getvalue()


class TestArtwork(unittest.TestCase):
    def setUp(self):
        area=TOOLS.parent/"tmp"/"artwork-tests"
        area.mkdir(exist_ok=True,parents=True)
        tmp=tempfile.TemporaryDirectory(dir=area)
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.out=self.root/"вывод"
        self.out.mkdir()

    def run_build(self,data,name="пример.zip"):
        src=self.root/name
        src.write_bytes(data)
        self.ctx=dict(source=src,issues=[])
        self.rows=artwork.build(self.out,self.ctx)
        self.art=self.out/"Ресурсы"
        self.assertEqual(self.rows,json.loads((self.art/"images.json").read_text(encoding="utf-8")))
        self.assertEqual(src.read_bytes(),data)
        for row in self.rows:
            for key in ("file","thumb"):
                if not row[key]:
                    continue
                dest=(self.art/row[key]).resolve()
                self.assertTrue(dest.is_relative_to(self.art))
                with Image.open(dest) as im:
                    self.assertEqual(im.format,"PNG")
                    im.verify()

    def test_png_only_no_raw(self):
        self.run_build(picture(size=(600,120)),"изображение.png")
        self.assertEqual(self.ctx["issues"],[])
        self.assertEqual(len(self.rows),1)
        self.assertEqual(self.rows[0]["w"],600)
        with Image.open(self.art/self.rows[0]["thumb"]) as im:
            self.assertEqual(im.size,(224,45))

    def test_no_images(self):
        self.run_build(archive(**{"model.txt":"text","dummy.bin":b"abc"}))
        self.assertEqual(self.rows,[])
        self.assertEqual(self.ctx["issues"],[])

    def test_formats_and_names(self):
        inner=archive(**{"../../escape.png":picture(),"x.webp":picture("WEBP"),"a.jpg":picture("JPEG"),
                         "C:\\bad.gif":picture("GIF"),"icon.bin":picture(),"private/secret.png":picture()})
        self.run_build(archive(**{"base.apk":inner,"bad.png":b"bad","pic.bmp":picture("BMP")}))
        self.assertEqual(len(self.rows),6)
        self.assertEqual(len(self.ctx["issues"]),1)
        self.assertFalse((self.root/"escape.png").exists())
        self.assertTrue(all(x["file"].startswith("Картинки/img_") for x in self.rows))

    def test_limits(self):
        with patch.object(artwork,"MAX_COUNT",1):
            self.run_build(archive(**{"a.png":picture(),"b.png":picture()}))
        self.assertEqual(len(self.rows),1)
        self.assertEqual(len(self.ctx["issues"]),1)

    def test_old_sprites_and_preview(self):
        (self.out/"sprites.json").write_text(json.dumps([["a","UI",1,"-2","1_-2.png",120,180]]),encoding="utf-8")
        (self.out/"sprites.zip").write_bytes(archive(**{"1_-2.png":picture()}))
        (self.out/"preview").mkdir()
        (self.out/"preview/2_1.png").write_bytes(picture())
        (self.out/"objects.jsonl").write_text(json.dumps(["Texture2D","demo","",2,"1","preview/2_1.png"]),encoding="utf-8")
        (self.out/"containers.json").write_text(json.dumps([["a","1.bundle",""]]*3),encoding="utf-8")
        self.run_build(archive(**{"a.txt":b"a"}))
        self.assertEqual(len(self.rows),2)
        self.assertTrue(all(x["previewOnly"] for x in self.rows))

    def test_atlas_cache(self):
        import artwork_unity
        ns=SimpleNamespace
        cat=artwork.Catalog(self.out,{})
        group=artwork_unity.Group(ns(cat=cat,raw=self.out))
        target=ns()
        group.owners[id(target)]=4
        sf=ns(_cache={})
        calls=[]
        entries=[]
        for i in range(1,8):
            tex=ns(path_id=i,assets_file=target)
            ptr=ns(path_id=i,deref=lambda t=tex:t)
            cat.rows[f"4_{i}"]=dict(w=4,h=4,path=f"image{i}")
            entries.append((i,ns(texture=ptr,alphaTexture=None,textureRect=ns(width=4,height=4))))

        def read():
            calls.append(1)
            return ns(m_Name="UI",m_RenderDataMap=entries)

        atlas=ns(assets_file=target,path_id=8,read=read)
        class Panel:
            @property
            def image(self):
                entry,=self.m_SpriteAtlas.deref_parse_as_object().m_RenderDataMap
                k=entry[1].texture.path_id
                if k not in sf._cache:
                    sf._cache[k]=Image.new("RGB",(4,4),(k,0,0))
                return sf._cache[k].copy()

        for j in range(28):
            k=j%7+1
            panel=Panel()
            panel.m_RD=None
            panel.m_AtlasTags=[]
            panel.m_SpriteAtlas=ns(deref=lambda:atlas)
            panel.m_RenderDataKey=k
            panel.m_Name=f"test{k}"
            group.sprite(ns(assets_file=sf,read=lambda:panel),f"7_{j}","")
            row=cat.rows[f"7_{j}"]
            self.assertEqual(row["texture"],f"4_{k}")
            with Image.open(cat.root/row["file"]) as im:
                self.assertEqual(im.getpixel((0,0)),(k,0,0))
        self.assertEqual(len(calls),1)
        self.assertEqual(len(sf._cache),7)


if __name__=="__main__":
    unittest.main()
