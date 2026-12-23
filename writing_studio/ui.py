from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from .icons import bitmap, tooltip
from .theme import (BG, SURFACE, FIELD, BORDER, INK, MUTED, ACCENT, SELECT, DISABLED, PRESSED,
                    WARNING, DISPLAY, BODY, MONO, load_fonts, HOVER, SCROLL, INPUT_BORDER)

@dataclass
class Context:
    data: Path
    status: object

def caption(parent,text,size=11,fg=MUTED,bg=BG,bold=False,*,family=None,**kwargs):
    face=family or (DISPLAY if size>=14 else BODY)
    return tk.Label(parent,text=text,fg=fg,bg=bg,font=(face,size,'bold' if bold else 'normal'),**kwargs)

BUTTON_ICONS={'Home':'home','Back':'back','Forward':'forward','Open':'open','Projects':'project',
              'Storage folder':'project','New Project':'plus','New Season':'plus','New Episode':'plus',
              'New Draft':'plus','New Loose Draft':'plus','Add':'plus','Delete':'trash','Trash':'trash',
              'Restore':'restore','Backup':'version','Import backup':'import','Rename':'edit','Edit':'edit',
              'Export outline':'export','Export full script':'export','Voiceover':'voice',
              'Save version':'version','Sound':'sound','Visuals':'visuals','Production note':'notes',
              'Bold':'bold','Italic':'italic','Underline':'underline','Align left':'left','Align center':'center',
              'Align right':'right','Justify':'justify','Bulleted list':'bullets','Numbered list':'numbers','Clear formatting':'clear'}
def button(parent,text,action,primary=False,*,text_only=False):
    w=ttk.Button(parent,text=text,command=action,style='Accent.TButton' if primary else 'TButton')
    key=None if text_only else BUTTON_ICONS.get(text)
    if key:set_button_icon(w,key)
    return w

def set_button_icon(widget,key,size=18):
    inks=(INK,DISABLED,PRESSED,ACCENT)
    normal,disabled,pressed,hover=(bitmap(widget,key,size,color) for color in inks)
    widget.configure(image=(normal,'disabled',disabled,'pressed',pressed,'active',hover),compound='image',width=3)
    tooltip(widget,widget.cget('text'))

def popup_menu(parent):
    return tk.Menu(parent,tearoff=False,bg=SURFACE,fg=INK,disabledforeground=DISABLED,
                   activebackground=SURFACE,activeforeground=ACCENT,activeborderwidth=0)

def clickable_card(tile,action):
    """Make the entire card a target, except for independent action widgets."""
    tile.configure(takefocus=1,highlightcolor=INK)
    accents=[]
    controls=(tk.Button,ttk.Button,ttk.Menubutton,tk.Entry,ttk.Entry,tk.Text)
    def paint(hover):
        for node,option,normal,hot in accents:
            if node.winfo_exists():node.configure(**{option:hot if hover else normal})
    def enter(_=None):
        paint(True)
    def leave(_=None):
        def reset():
            if not tile.winfo_exists():return
            w=tile.winfo_containing(tile.winfo_pointerx(),tile.winfo_pointery())
            while w is not None and w is not tile:
                if isinstance(w,controls):break
                w=getattr(w,'master',None)
            if w is not tile:paint(False)
        tile.after_idle(reset)
    def open_card(_=None):
        action()
        return 'break'
    def attach(w):
        if isinstance(w,controls):
            w.bind('<Enter>',lambda _:paint(False),add='+')
            return
        w.config(cursor='hand2')
        if isinstance(w,tk.Label) and w.cget('text') and w.cget('fg')==INK:accents.append((w,'fg',INK,ACCENT))
        if hasattr(w,'_writing_hover_image'):accents.append((w,'image',w.cget('image'),w._writing_hover_image))
        w.bind('<ButtonRelease-1>',open_card,add='+')
        w.bind('<Enter>',enter,add='+')
        w.bind('<Leave>',leave,add='+')
        for child in w.winfo_children():attach(child)
    attach(tile)
    tile.bind('<Return>',open_card)
    tile.bind('<space>',open_card)

def create_control(parent,label,action=None,entries=()):
    """A single plus button: an immediate command or a contextual menu."""
    control=button(parent,label,lambda:None,True)
    set_button_icon(control,'plus',20)
    if action:
        control.configure(command=action)
    else:
        def populate(menu,items):
            for title,value in items:
                if callable(value):menu.add_command(label=title,command=value)
                else:
                    child=popup_menu(menu)
                    populate(child,value);menu.add_cascade(label=title,menu=child)
        menu=popup_menu(control)
        populate(menu,entries)
        def show():
            try:menu.tk_popup(control.winfo_rootx(),control.winfo_rooty()+control.winfo_height()+3)
            finally:menu.grab_release()
        control.configure(command=show)
        control.bind('<Down>',lambda e:show())
        control.creation_menu=menu
    return control

def configure(root):
    load_fonts()
    root.option_add('*Menu.font',(BODY,10))
    root.option_add('*Menu.background',SURFACE)
    root.option_add('*Menu.foreground',INK)
    root.option_add('*Menu.activeBackground',SURFACE)
    root.option_add('*Menu.activeForeground',ACCENT)
    # Combobox popdowns use a Tk Listbox, not the ttk Combobox style.
    root.option_add('*TCombobox*Listbox.background',SURFACE)
    root.option_add('*TCombobox*Listbox.foreground',INK)
    root.option_add('*TCombobox*Listbox.selectBackground',SELECT)
    root.option_add('*TCombobox*Listbox.selectForeground',INK)
    root.option_add('*TCombobox*Listbox.font',(BODY,10))
    style=ttk.Style(root)
    style.theme_use('clam')
    style.configure('.',font=(BODY,10),background=BG,foreground=INK,focuscolor=INK,
                    selectbackground=SELECT,selectforeground=INK)
    foreground=[('disabled',DISABLED),('pressed',PRESSED),('active',ACCENT)]
    surfaces=[('disabled',SURFACE),('pressed',SURFACE),('active',SURFACE)]
    def edge(neutral):
        return [('disabled',BORDER),('focus',INK),('!focus',neutral)]
    for control,border,padding in [('TButton',BORDER,(12,7)),('Accent.TButton',ACCENT,(12,7)),
                                   ('TMenubutton',BORDER,(10,7))]:
        style.configure(control,background=SURFACE,foreground=INK,padding=padding,
                        bordercolor=border,lightcolor=border,darkcolor=border,relief='flat',arrowcolor=INK)
        style.map(control,background=surfaces,foreground=foreground,arrowcolor=foreground,
                  bordercolor=edge(border),lightcolor=edge(border),darkcolor=edge(border))
    for control in ('TEntry','TCombobox'):
        style.configure(control,fieldbackground=FIELD,background=SURFACE,foreground=INK,
                        insertcolor=INK,arrowcolor=INK,bordercolor=INPUT_BORDER,lightcolor=INPUT_BORDER,
                        darkcolor=INPUT_BORDER,padding=6,selectbackground=SELECT,selectforeground=INK)
        style.map(control,fieldbackground=[('disabled',SURFACE),('!disabled',FIELD)],
                  background=surfaces,foreground=foreground[:1]+[('!disabled',INK)],
                  arrowcolor=foreground,bordercolor=edge(INPUT_BORDER),lightcolor=edge(INPUT_BORDER),
                  darkcolor=edge(INPUT_BORDER),selectbackground=[('!disabled',SELECT)],
                  selectforeground=[('!disabled',INK)])
    for direction in ('Vertical','Horizontal'):
        style.configure(direction+'.TScrollbar',background=SCROLL,troughcolor=BG,arrowcolor=INK,
                        bordercolor=BORDER,lightcolor=SCROLL,darkcolor=SCROLL)
        style.map(direction+'.TScrollbar',background=[('disabled',BORDER),('pressed',SELECT),('active',SCROLL)],
                  arrowcolor=foreground)
    style.configure('TNotebook',background=BG,borderwidth=0,lightcolor=BG,darkcolor=BG)
    style.configure('TNotebook.Tab',background=SURFACE,foreground=MUTED,padding=(9,7),
                    bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER)
    style.map('TNotebook.Tab',background=[('disabled',SURFACE),('selected',SELECT),('!selected',SURFACE)],
              foreground=[('disabled',DISABLED),('selected',INK),('active',ACCENT)],
              bordercolor=edge(BORDER),lightcolor=edge(BORDER),darkcolor=edge(BORDER))
    style.configure('Desk.Treeview',background=SURFACE,fieldbackground=SURFACE,foreground=INK,rowheight=31,
                    bordercolor=INPUT_BORDER,lightcolor=INPUT_BORDER,darkcolor=INPUT_BORDER)
    style.map('Desk.Treeview',background=[('selected',SELECT)],foreground=[('selected',INK)],
              bordercolor=edge(INPUT_BORDER),lightcolor=edge(INPUT_BORDER),darkcolor=edge(INPUT_BORDER))
    style.configure('Desk.Treeview.Heading',background=BG,foreground=INK,padding=6,
                    bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER,relief='flat')
    style.map('Desk.Treeview.Heading',background=[('active',BG),('pressed',BG)],foreground=[('active',INK)])
    style.configure('Desk.Toolbutton',padding=(6,7),background=SURFACE,foreground=INK,font=(BODY,9),
                    bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER)
    style.map('Desk.Toolbutton',background=[('disabled',SURFACE),('selected',SELECT),('!selected',SURFACE)],
              foreground=[('disabled',DISABLED),('pressed',PRESSED),('selected',INK),('active',ACCENT)],
              bordercolor=edge(BORDER),lightcolor=edge(BORDER),darkcolor=edge(BORDER))


def hover_rows(table):
    """Highlight the pointed row without changing its keyboard selection."""
    hovered=None
    tag='writing-hover'
    table.tag_configure(tag,background=HOVER)
    def update(row):
        nonlocal hovered
        if row==hovered:return
        if hovered and table.exists(hovered):
            table.item(hovered,tags=tuple(t for t in table.item(hovered,'tags') if t!=tag))
        if row:table.item(row,tags=(*table.item(row,'tags'),tag))
        hovered=row
    # Item IDs can be reused when a desk query refreshes the rows.
    def motion(e):
        row=table.identify_row(e.y)
        if row and row==hovered and tag not in table.item(row,'tags'):
            update(None)
        update(row)
    table.bind('<Motion>',motion,add='+')
    table.bind('<Leave>',lambda _:update(None),add='+')


def focus_surface(entry,frame,base=INPUT_BORDER):
    entry.bind('<FocusIn>',lambda _:frame.configure(highlightbackground=INK),add='+')
    entry.bind('<FocusOut>',lambda _:frame.configure(highlightbackground=base),add='+')
