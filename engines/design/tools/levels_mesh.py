"""Read bounded triangle arrays from packed and ordinary Unity meshes."""
import numpy as np
from UnityPy.helpers.MeshHelper import MeshHandler

MAX_VERTS=190000
MAX_INDEX=780000

def ints(field, count=None):
    n=field.m_NumItems if count is None else count
    bits=field.m_BitSize
    if not (0<=n<=MAX_INDEX and 0<=bits<=32 and n*bits<=len(field.m_Data)*8):
        raise ValueError('Недопустимый размер канала сетки')
    if not bits:return np.zeros(n,dtype='u4')
    data=bytes(field.m_Data)
    if bits in (8,16,32):
        return np.frombuffer(data,'<u%d'%(bits//8),n)
    arr=np.ndarray((len(data),),buffer=data+b'\0'*8,strides=(1,),dtype='<u8')
    offsets=np.arange(n,dtype='u8')*bits
    return (arr[offsets>>3]>>(offsets&7))&((1<<bits)-1)

def floats(field, count=None):
    scale=field.m_Range/((1<<field.m_BitSize)-1) if field.m_BitSize else 0
    return (ints(field,count).astype('f8')*scale+field.m_Start).astype('f4')

def read_mesh(reader):
    if reader.byte_size>24*1024**2:raise ValueError('Слишком крупная сетка')
    mesh=reader.read()
    c=getattr(mesh,'m_CompressedMesh',None)
    uv=None
    use_long=bool(getattr(mesh,'m_IndexFormat',0))
    if c and c.m_Vertices.m_NumItems:
        n=c.m_Vertices.m_NumItems//3
        if not 0<n<=MAX_VERTS:raise ValueError('Слишком много вершин')
        pos=floats(c.m_Vertices).reshape(-1,3)
        info=getattr(c,'m_UVInfo',0)
        if c.m_UV.m_NumItems>=2*n and (not info or info&4):
            dim=(1+(info&3)) if info else 2
            if dim>=2 and c.m_UV.m_NumItems>=n*dim:
                uv=floats(c.m_UV,n*dim).reshape(-1,dim)[:,:2]
        idx=ints(c.m_Triangles).astype('i4')
    else:
        vd=getattr(mesh,'m_VertexData',None)
        if not vd or not 0<vd.m_VertexCount<=MAX_VERTS:
            raise ValueError('Отсутствуют вершины или достигнут лимит')
        stream=getattr(mesh,'m_StreamData',None)
        if stream and stream.size>24*1024**2:raise ValueError('Слишком большой поток')
        if len(mesh.m_IndexBuffer or [])>4*MAX_INDEX:raise ValueError('Слишком много индексов')
        h=MeshHandler(mesh)
        h.process()
        pos=np.asarray(h.m_Vertices,dtype='f4')[:,:3].copy()
        n=len(pos)
        if h.m_UV0 and len(h.m_UV0)==n:uv=np.asarray(h.m_UV0,dtype='f4')[:,:2].copy()
        idx=np.asarray(h.m_IndexBuffer,dtype='i4')
        use_long=not h.m_Use16BitIndices
    if not n or not np.isfinite(pos).all() or abs(pos).max()>1e7:
        raise ValueError('Недопустимые координаты')
    if uv is not None and (uv.shape!=(n,2) or not np.isfinite(uv).all()):uv=None
    parts=[]
    if len(mesh.m_SubMeshes)>4096:raise ValueError('Слишком много частей')
    total=0
    for j,s in enumerate(mesh.m_SubMeshes):
        total+=s.indexCount
        if total>MAX_INDEX:raise ValueError('Слишком много индексов')
        start=s.firstByte//(4 if use_long else 2)
        if start<0 or s.indexCount<=0 or start+s.indexCount>len(idx):continue
        sub=idx[start:start+s.indexCount]+int(s.baseVertex or 0)
        if sub.min()<0 or sub.max()>=n:continue
        if s.topology==0 and len(sub)%3==0:sub=sub.reshape(-1,3)
        elif s.topology==2 and len(sub)%4==0:sub=sub.reshape(-1,4)[:,[0,1,2,2,3,0]].reshape(-1,3)
        elif s.topology==1 and len(sub)>2:
            sub=np.lib.stride_tricks.sliding_window_view(sub,3).copy()
            sub[1::2]=sub[1::2,::-1]
            sub=sub[(sub[:,0]!=sub[:,1])&(sub[:,0]!=sub[:,2])&(sub[:,1]!=sub[:,2])]
        else:continue
        if len(sub):parts.append((j,sub))
    if not parts:raise ValueError('Нет треугольников')
    return pos,uv,parts

def trs(t):
    p,q,s=t.m_LocalPosition,t.m_LocalRotation,t.m_LocalScale
    x,y,z,w=q.x,q.y,q.z,q.w
    a=2/max(x*x+y*y+z*z+w*w,1e-20)
    m=np.array([
        [1-a*(y*y+z*z),a*(x*y-z*w),a*(x*z+y*w),p.x],
        [a*(x*y+z*w),1-a*(x*x+z*z),a*(y*z-x*w),p.y],
        [a*(x*z-y*w),a*(y*z+x*w),1-a*(x*x+y*y),p.z],
        [0.,0.,0.,1.]])
    m[:3,:3]*=[s.x,s.y,s.z]
    return m

