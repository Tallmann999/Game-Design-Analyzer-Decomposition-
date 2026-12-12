"""Локальные тесты схем Tiled, ограничений и отбора кандидатов из PNG."""
import base64
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

TOOLS=Path(__file__).resolve().parent
sys.path.insert(0,str(TOOLS))
import mapfiles
from PIL import Image


class TestMaps(unittest.TestCase):
    def setUp(self):
        area=TOOLS.parent/"tmp"/"artwork-tests"
        area.mkdir(exist_ok=True,parents=True)
        tmp=tempfile.TemporaryDirectory(dir=area)
        self.addCleanup(tmp.cleanup)
        self.out=Path(tmp.name)
        (self.out/"text").mkdir()
        (self.out/"Ресурсы").mkdir()
        self.context={"max_levels":4}
        self.images=[]

    def source(self,doc,filename="assets/world.tmj",rel="text/file_000001.txt"):
        data=json.dumps(doc).encode()
        (self.out/rel).write_bytes(data)
        (self.out/"files.json").write_text(json.dumps([[filename,len(data),rel]]),encoding="utf-8")

    def image(self,name,color="green",size=300):
        uid=str(len(self.images))
        p=self.out/"Ресурсы"/(uid+".png")
        Image.new("RGB",(size,size),color).save(p)
        self.images.append(dict(name=name,path="assets/"+name,id=uid,w=size,h=size,file=p.name))
        return p

    def plans(self):
        rows=mapfiles.build(self.out,self.context,self.images)
        for r in rows:
            with Image.open(self.out/r["file"]) as im:
                self.assertEqual(im.size,(r["w"],r["h"]))
                im.verify()
        return rows

    def test_tiled(self):
        self.source(dict(width=2,height=2,layers=[
            dict(type="tilelayer",data=[1,0,0x80000001,0]),
            dict(type="group",layers=[dict(type="tilelayer",data=[0,2,0,0])]),
            dict(type="tilelayer",visible=False,data=[9,9,9,9])]))
        row,=self.plans()
        self.assertIn("3 из 4",row["note"])
        self.assertIn("тайлов — 2",row["note"])
        self.assertEqual(row["file"],"Планы зон/grid_001.png")
        self.assertFalse(self.context.get("issues"))

    def test_chunks(self):
        data=base64.b64encode(zlib.compress(struct.pack("<II",2,3))).decode()
        chunks=[dict(x=x,y=-4,width=2,height=1,data=data) for x in (-5,1)]
        self.source(dict(infinite=True,layers=[dict(type="tilelayer",encoding="base64",compression="zlib",chunks=chunks)]),"out/map.json")
        row,=self.plans()
        self.assertIn("4 из 8",row["note"])

    def test_candidates(self):
        self.image("WallNormalMap.png")
        self.image("mini_map_icon.png")
        self.image("Minimap_Atlas.png")
        self.image("map_small.png",size=96)
        src=self.image("WorldMap.png","red")
        self.image("world_map_duplicate.png","red")
        row,=self.plans()
        self.assertEqual(row["name"],"WorldMap.png")
        self.assertIn("Кандидат",row["note"])
        self.assertEqual((self.out/row["file"]).read_bytes(),src.read_bytes())

    def test_priority_and_limit(self):
        self.image("minimap.png")
        self.context["max_levels"]=1
        self.source(dict(width=2,height=2,layers=[dict(type="tilelayer",data=[1,2,2,1])]))
        row,=self.plans()
        self.assertIn("Tiled",row["method"])

    def test_reject_unknown_path_and_malformed(self):
        doc=dict(width=2,height=2,layers=[dict(type="tilelayer",data=[1])])
        self.source(doc,rel="text/other.txt")
        self.assertEqual(self.plans(),[])
        self.assertFalse(self.context.get("issues"))
        self.source(doc)
        self.assertEqual(self.plans(),[])
        self.assertTrue(self.context.get("issues"))


if __name__=="__main__":
    unittest.main()
