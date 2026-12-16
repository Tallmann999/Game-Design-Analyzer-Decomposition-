"""Windows file picker. Pass CLI arguments for a non-interactive launch."""
import sys
from decompose import main

def choose():
    import tkinter as tk
    from tkinter import filedialog,ttk,messagebox
    w=tk.Tk()
    w.title('Game Decomposition Studio')
    w.columnconfigure(1,weight=1)
    w.minsize(630,260)
    ttk.Label(w,text='Анализ игры и видеозаписи',font=('Segoe UI',15,'bold')).grid(row=0,column=0,columnspan=4,padx=15,pady=14,sticky='w')
    rows=[('Игра','--game','*.apk *.apks *.xapk *.zip *.rbxl *.rbxlx *.obb *.ipa *.aab'),('Видео','--video','*.mp4 *.mov *.mkv *.webm *.avi *.m4v'),('Субтитры','--srt','*.srt'),('Ресурсы','--media','')]
    paths={};args=[]
    def browse(v,mask):
        f=filedialog.askopenfilename(filetypes=[('Файлы',mask),('Все','*')]) if mask else filedialog.askdirectory()
        if f:v.set(f)
    for i,(name,flag,mask) in enumerate(rows,1):
        v=paths[flag]=tk.StringVar()
        ttk.Label(w,text=name).grid(row=i,column=0,padx=14,sticky='w')
        ttk.Entry(w,textvariable=v,width=52).grid(row=i,column=1,sticky='ew',pady=6)
        ttk.Button(w,text='Файл' if mask else 'Папка',command=lambda v=v,m=mask:browse(v,m)).grid(row=i,column=2,padx=8)
        if i==1:ttk.Button(w,text='Папка',command=lambda v=v:browse(v,'')).grid(row=i,column=3,padx=(0,12))
    ttk.Label(w,text='Достаточно одного источника. Результат появится в output.').grid(row=5,column=0,columnspan=2,pady=15,padx=14,sticky='w')
    def start():
        if not any(paths[k].get().strip() for k in ('--game','--video','--media')):
            messagebox.showwarning('Источник','Добавьте игру, видео или папку медиа.');return
        for flag,v in paths.items():
            if v.get().strip():args.extend([flag,v.get().strip().strip('"')])
        w.destroy()
    ttk.Button(w,text='Собрать отчёт',command=start).grid(row=5,column=2,columnspan=2)
    w.mainloop()
    return args

if __name__=='__main__':
    args=sys.argv[1:] or choose()
    if args:main(['--open',*args])
