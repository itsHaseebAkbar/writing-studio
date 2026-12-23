import copy
import json
import os
import webbrowser
from datetime import date
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from .rich import ScriptEditor, html_document, open_preview, reference_context
from .store import Store, record, draft, now, encode, validate, voice, script, snapshot, atomic_write
from writing_studio.captures import attach_capture, capture_lock, load_captures
from writing_studio.research import attach_research_sources, load_boards, research_lock, linked_research_source_ids, source_origin_id
from writing_studio.icons import mark
from .workflow import STAGES, ACTIVE, SOURCE_TYPES, CHECKS, stage, public_url, live_documents, search_documents, import_dark_files
from writing_studio.theme import BODY, MONO, SELECT, INPUT_BORDER
from writing_studio.ui import BG, SURFACE, FIELD, BORDER, INK, MUTED, ACCENT, caption, button, clickable_card, create_control, popup_menu, hover_rows, focus_surface

def name(row):
    return row['title'].strip() or 'Untitled'

def heading(depth,row):
    title=' '.join(name(row).split())
    return '#' * depth+' '+title+'\n\n'+(row.get('description','').strip() or '_No description yet._')

def outline(p,group,season=None):
    parts=[heading(1,group)]
    for s in ([season] if season else [s for s in group['seasons'] if not s.get('deleted')]):
        parts.append(heading(2,s))
        parts.extend(heading(3,d) for d in p['documents'] if d.get('seasonId')==s['id'] and not d.get('deleted'))
    loose=[d for d in p['documents'] if d.get('seriesId')==group['id'] and not d.get('seasonId') and not d.get('deleted')]
    if not season and loose:parts.extend(['## Standalone drafts']+[heading(3,d) for d in loose])
    return '\n\n'.join(parts)+'\n'

def episode(d):
    parts=[heading(1,d),'## Script\n\n'+script(d)]
    if d['notes'].strip():parts.append('## Working notes\n\n'+d['notes'])
    if d['sources']:
        parts.extend(['## Sources']+['### '+(s['title'] or 'Source')+'\n\n'+reference_context(s, '\n\n') for s in d['sources']])
    return '\n\n'.join(parts)+'\n'

class Studio(tk.Frame):
    def __init__(self,parent,ctx):
        super().__init__(parent,bg=BG)
        self.ctx=ctx
        self.store=Store(ctx.data)
        try:self.data=self.store.load()
        except Exception:
            self.store.close()
            raise
        self.route=('desk',None,None,None)
        self.desk_stage='';self.desk_query='';self.desk_page=0
        self.idea_id=None;self.editor_tab=1
        self.dirty=False
        self.problem=''
        self.new_run=True
        self._save_timer=self.after(1000,self.tick)
        self.render()

    def groups(self):
        return self.data.setdefault('series',[])

    def get(self):
        _,g,s,d=self.route
        group=next((x for x in self.groups() if x['id']==g),None)
        season=next((x for x in (group['seasons'] if group else []) if x['id']==s),None)
        doc=next((x for x in self.data['documents'] if x['id']==d),None)
        return group,season,doc

    def nav(self,view,g=None,s=None,d=None):
        if view=='draft' and self.route[0]!='draft':self.editor_tab=1
        self.route=view,g,s,d
        self.render()

    def change(self,d=None):
        self.dirty=True
        self.data['updatedAt']=now()
        if d is not None:d['updatedAt']=self.data['updatedAt']
        self.show_status()

    def show_status(self):
        text=self.problem or ('Disk save pending' if self.dirty else ('Storage ready: '+str(self.store.root) if self.new_run else 'Saved to disk  /  '+str(self.store.root)))
        self.ctx.status(text,bool(self.problem))

    def save(self):
        if not self.dirty:return True
        try:
            self.store.save(self.data)
            self.dirty=False
            self.new_run=False
            self.problem=''
        except (OSError,ValueError) as exc:
            self.problem='Disk save failed: '+str(exc)
        self.show_status()
        return not self.dirty

    def tick(self):
        self.save()
        self._save_timer=self.after(1000,self.tick)

    def can_close(self):
        if self.save():return True
        messagebox.showerror('Changes could not be saved',self.problem+'\n\nThe app will stay open. Export a backup before closing.',parent=self)
        return False

    def on_close(self):
        if self._save_timer is not None:
            self.after_cancel(self._save_timer)
            self._save_timer=None
        self.store.close()

    def put(self,kind,group=None,season=None):
        title=simpledialog.askstring('New '+kind,'Title',parent=self)
        if not title or not title.strip():return
        title=title.strip()
        if kind=='project':
            row=record(title,seasons=[]);self.groups().append(row)
            self.change();self.nav('project',row['id'])
        elif kind=='season':
            row=record(title);group['seasons'].append(row)
            self.change();self.nav('season',group['id'],row['id'])
        else:
            row=draft(title,group['id'] if group else None,season['id'] if season else None)
            self.data['documents'].append(row);self.change(row)
            self.nav('draft',row.get('seriesId'),row.get('seasonId'),row['id'])

    def trash(self,row,label):
        if messagebox.askyesno('Move to Trash',f'Move {name(row)} to Trash? You can restore it later.',parent=self):
            row['deleted']=True;self.change()
            view,g,s,d=self.route
            if row['id']==d:self.nav('season',g,s) if s else self.nav('project',g) if g else self.nav('projects')
            elif row['id']==s:self.nav('project',g)
            elif row['id']==g:self.nav('projects')
            else:self.render()
            if self.save(): self.ctx.status(name(row)+' moved to Trash.')

    def restore(self,row):
        row.pop('deleted',None);self.change();self.render()
        if self.save():self.ctx.status(name(row)+' restored from Trash.')

    def file_out(self,title,content,ext='.md'):
        proposed=''.join(ch if ch.isalnum() or ch in '- _' else '-' for ch in title).strip()[:95] or 'Writing Studio'
        target=filedialog.asksaveasfilename(parent=self,initialfile=proposed+ext,defaultextension=ext)
        if target:
            try:
                path=Path(target).resolve()
                if path.is_relative_to(self.store.root):
                    raise ValueError('Export outside the live storage folder to avoid replacing a project file.')
                atomic_write(path,content)
                self.ctx.status('Exported '+path.name)
            except (OSError,ValueError) as exc:messagebox.showerror('Export failed',str(exc),parent=self)

    def download_backup(self):
        try:
            payload = {**self.data, 'captures': load_captures(self.store.root),
                       'researchBoards': load_boards(self.store.root)}
            self.file_out('Writing Studio backup', encode(validate(payload)), '.writing-studio.json')
        except (OSError, ValueError) as exc:
            messagebox.showerror('Export failed', str(exc), parent=self)

    def from_backup(self):
        if self.data.get('series') or self.data['documents'] or self.data.get('ideas'):
            messagebox.showinfo('Import backup','Import into an empty Writing Studio library to avoid overwriting work.',parent=self);return
        target=filedialog.askopenfilename(parent=self,filetypes=[('Writing Studio backup','*.json')])
        if not target:return
        try:
            path=Path(target)
            if path.stat().st_size>64*1024*1024:raise ValueError('This backup is larger than 64 MiB.')
            source=validate(json.loads(path.read_text(encoding='utf-8-sig')))
            if not messagebox.askyesno('Import backup','Copy this backup into Writing Studio? The original file will not change.',parent=self):return
            self.data = self.store.import_backup(source)
            self.dirty = self.new_run = False
            self.problem = ''
            self.show_status()
            self.nav('projects')
        except (OSError,ValueError,TypeError,KeyError) as exc:messagebox.showerror('Import failed',str(exc),parent=self)

    def open_storage(self):
        try:
            if os.name=='nt':os.startfile(str(self.store.root))
            else:self.ctx.status(str(self.store.root))
        except OSError as exc:messagebox.showerror('Storage folder',str(exc),parent=self)

    def render(self):
        for w in self.winfo_children():w.destroy()
        view,_,_,_=self.route
        group,season,doc=self.get()
        outer=tk.Frame(self,bg=BG,padx=25,pady=17);outer.pack(fill='both',expand=True)
        bar=tk.Frame(outer,bg=BG);bar.pack(fill='x',pady=(0,10))
        button(bar,'Desk',lambda:self.nav('desk'),text_only=True).pack(side='left',padx=(0,5))
        button(bar,'Projects',lambda:self.nav('projects')).pack(side='left',padx=(0,5))
        if group:button(bar,name(group)[:35],lambda:self.nav('project',group['id'])).pack(side='left',padx=(0,5))
        if season:button(bar,name(season)[:35],lambda:self.nav('season',group['id'],season['id'])).pack(side='left')
        button(bar,'Storage folder',self.open_storage).pack(side='right',padx=3)
        button(bar,'Save now',lambda:self.save(),text_only=True).pack(side='right',padx=3)
        if not group and not doc:
            button(bar,'Ideas',lambda:self.nav('ideas'),text_only=True).pack(side='left',padx=(0,5))
        if view=='desk':self.desk(outer);return
        if view=='ideas':self.idea_inbox(outer);return
        if doc:
            self.editor(outer,doc);return
        title='Trash' if view=='trash' else name(season or group) if group else 'Projects'
        cards=self.card_rows()
        hero=tk.Frame(outer,bg=SURFACE,padx=22,pady=16,highlightthickness=1,highlightbackground=BORDER)
        hero.pack(fill='x',pady=(0,13))
        lead=tk.Frame(hero,bg=SURFACE);lead.pack(fill='x')
        switch=tk.Frame(lead,bg=SURFACE);switch.pack(side='right',anchor='n')
        headline=caption(lead,title,29,INK,SURFACE,True,wraplength=580,justify='left');headline.pack(side='left',anchor='w')
        hero.bind('<Configure>',lambda e:headline.configure(wraplength=max(130,e.width-switch.winfo_reqwidth()-55)))
        if view=='projects':
            creator=create_control(switch,'New project or draft',entries=[
                ('New Project',lambda:self.put('project')),
                ('New Loose Draft',lambda:self.put('draft'))])
            creator.pack(side='right',padx=(8,0))
            button(switch,'Trash',lambda:self.nav('trash'),text_only=True).pack(side='right',padx=3)
            tools=ttk.Menubutton(switch,text='Library');tools.pack(side='right',padx=3)
            menu=popup_menu(tools);tools.configure(menu=menu)
            menu.add_command(label='Import backup',command=self.from_backup)
            menu.add_command(label='Import Dark Files JSON',command=self.import_archive)
            menu.add_command(label='Download backup',command=self.download_backup)
        elif group:
            if season:
                create_control(switch,'New Episode',action=lambda:self.put('episode',group,season)).pack(side='right',padx=(8,0))
            else:
                seasons=[row for row in group['seasons'] if not row.get('deleted')]
                if len(seasons)==1:
                    add_episode=lambda:self.put('episode',group,seasons[0])
                elif seasons:
                    add_episode=[(name(row),lambda s=row:self.put('episode',group,s)) for row in seasons]
                else:
                    add_episode=lambda:messagebox.showinfo('Add a season first','Episodes belong to a season. Choose New Season from the + menu first.',parent=self)
                create_control(switch,'New season or episode',entries=[
                    ('New Season',lambda:self.put('season',group)),
                    ('New Episode',add_episode)]).pack(side='right',padx=(8,0))
            tools=ttk.Menubutton(switch,text='Actions');tools.pack(side='right',padx=3)
            menu=popup_menu(tools);tools.configure(menu=menu)
            menu.add_command(label='Rename',command=lambda:self.rename(season or group))
            menu.add_command(label='Export outline',command=lambda:self.file_out(title+' outline',outline(self.data,group,season)))
            menu.add_separator()
            menu.add_command(label='Move to Trash',command=lambda:self.trash(season or group,'Season' if season else 'Project'))
        counts={kind:sum(label==kind for _,label,_ in cards) for kind in ('Project','Season','Episode','Draft')}
        summary='  ·  '.join(f'{count} {kind.lower()}'+('' if count==1 else 's') for kind,count in counts.items() if count)
        if summary:caption(hero,summary,9,MUTED,SURFACE,family=MONO).pack(anchor='w',pady=(3,0))
        if group:self.textbox(outer,'Description',(season or group).get('description',''),lambda v:self.patch(season or group,'description',v),2)
        search=tk.StringVar()
        filterbar=tk.Frame(outer,bg=BG);filterbar.pack(fill='x',pady=(0,10))
        mark(filterbar,'search',16,BG,MUTED).pack(side='left',padx=(2,7))
        caption(filterbar,'Search',10,MUTED,BG).pack(side='left',padx=(0,8))
        box=ttk.Entry(filterbar,textvariable=search,width=34);box.pack(side='left')
        visible_total=caption(filterbar,'',10,MUTED,BG);visible_total.pack(side='right',padx=4)
        wrapper=tk.Frame(outer,bg=BG);wrapper.pack(fill='both',expand=True)
        canvas=tk.Canvas(wrapper,bg=BG,highlightthickness=0)
        sb=ttk.Scrollbar(wrapper,orient='vertical',command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        grid=tk.Frame(canvas,bg=BG);window=canvas.create_window((0,0),window=grid,anchor='nw')
        tiles=[]
        card_width=0
        def arrange(width):
            nonlocal card_width
            card_width=width
            cols=max(1,min(4,width//260))
            for col in range(4):grid.grid_columnconfigure(col,weight=1 if col<cols else 0,uniform='library' if col<cols else '')
            for i,(tile,labels) in enumerate(tiles):
                tile.grid(row=i//cols,column=i%cols,sticky='nsew',padx=(0,12),pady=(0,12))
                for label in labels:label.configure(wraplength=max(155,width//cols-52))
        def resize(e):
            canvas.itemconfigure(window,width=e.width)
            arrange(e.width)
        canvas.bind('<Configure>',resize)
        grid.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        def scroll(e):canvas.yview_scroll(-1 if e.delta>0 else 1,'units')
        canvas.bind('<MouseWheel>',scroll)
        def bind_scroll(w):
            w.bind('<MouseWheel>',scroll,add='+')
            for child in w.winfo_children():bind_scroll(child)
        def fill(*_):
            for child in grid.winfo_children():child.destroy()
            tiles.clear()
            q=search.get().strip().casefold()
            shown=[c for c in cards if q in (name(c[0])+' '+c[0].get('description','')+' '+c[1]).casefold()]
            visible_total.configure(text=f'{len(shown)} of {len(cards)}' if q else '')
            if not shown:
                empty='No matching cards.' if q else {'projects':'Create a project using +.','project':'Use + to add the first season.','season':'Use + to add the first episode.','trash':'Trash is empty.'}[view]
                caption(grid,empty,12,MUTED,BG).grid(sticky='w',padx=5,pady=25)
            for item,label,action in shown:
                tile=tk.Frame(grid,bg=SURFACE,padx=16,pady=13,highlightthickness=1,highlightbackground=BORDER)
                top=tk.Frame(tile,bg=SURFACE);top.pack(fill='x')
                mark(top,{'Project':'project','Season':'season','Episode':'episode','Draft':'notes'}[label],22).pack(side='left')
                caption(top,label,9,ACCENT,SURFACE,family=MONO).pack(side='left',padx=(8,0))
                if action and 'body' in item:caption(top,stage(item),9,MUTED,SURFACE,family=MONO).pack(side='right')
                elif action:mark(top,'forward',17).pack(side='right')
                heading=caption(tile,name(item),15,INK,SURFACE,True,justify='left',anchor='w')
                heading.pack(fill='x',pady=(9,4))
                excerpt=item.get('description','').strip()
                if len(excerpt)>155:excerpt=excerpt[:152].rstrip()+'…'
                detail=caption(tile,excerpt,10,MUTED,SURFACE,justify='left',anchor='nw',height=2 if excerpt else 1)
                detail.pack(fill='x',pady=(0,6))
                actions=tk.Frame(tile,bg=SURFACE);actions.pack(fill='x',side='bottom')
                if view=='trash':button(actions,'Restore',lambda row=item:self.restore(row),text_only=True).pack(side='right')
                else:
                    button(actions,'Delete',lambda row=item,kind=label:self.trash(row,kind),text_only=True).pack(side='right')
                    clickable_card(tile,action)
                bind_scroll(tile)
                tiles.append((tile,(heading,detail)))
            arrange(card_width or max(620,self.winfo_width()-65))
            canvas.yview_moveto(0)
        search.trace_add('write',fill);fill()

    def import_archive(self):
        picked=filedialog.askopenfilename(parent=self,filetypes=[('Dark Files workspace','*.json')])
        if not picked:return
        try:
            target=Path(picked)
            if target.resolve().is_relative_to(self.store.root):
                raise ValueError('Choose a Dark Files export outside the active workspace.')
            if target.stat().st_size > 64*1024*1024:
                raise ValueError('The archive is larger than 64 MiB.')
            projects,docs,ideas=import_dark_files(json.loads(target.read_text(encoding='utf-8-sig')))
            candidate={**self.data,'series':self.groups()+projects,'documents':self.data['documents']+docs,
                       'ideas':self.data.get('ideas',[])+ideas}
            validate(candidate)
        except (OSError,ValueError,TypeError,KeyError,RecursionError) as exc:
            messagebox.showerror('Import failed',str(exc),parent=self);return
        label=f'Copy {len(projects)} project(s), {len(docs)} episode(s) and {len(ideas)} idea(s) into Writing Studio? The source file stays unchanged.'
        if not messagebox.askyesno('Import Dark Files',label,parent=self):return
        self.data=candidate;self.change();self.save();self.nav('desk')

    def open_document(self,d):
        self.nav('draft',d.get('seriesId'),d.get('seasonId'),d['id'])

    def desk(self,outer):
        docs=live_documents(self.data)
        header=tk.Frame(outer,bg=SURFACE,padx=18,pady=12,highlightthickness=1,highlightbackground=BORDER)
        header.pack(fill='x',pady=(0,12))
        caption(header,'Production Desk',27,INK,SURFACE,True).pack(anchor='w')
        project_count=sum(not p.get('deleted') for p in self.groups())
        caption(header,f'{project_count} projects  /  {len(docs)} episodes and drafts',10,MUTED,SURFACE,family=MONO).pack(anchor='w')
        tiles=tk.Frame(outer,bg=BG);tiles.pack(fill='x',pady=(0,12))
        selected=tk.StringVar(value=self.desk_stage)
        query=tk.StringVar(value=self.desk_query)
        stage_tiles=[]
        stage_cols=0
        for value in STAGES:
            n=sum(stage(d)==value for d in docs)
            tile=ttk.Radiobutton(tiles,text=f'{n}  {value}',variable=selected,value=value,style='Desk.Toolbutton')
            stage_tiles.append(tile)
        def arrange_stages(event=None):
            nonlocal stage_cols
            width=event.width if event else max(1,self.winfo_width()-50)
            cols=8 if width>=8*max(t.winfo_reqwidth()+4 for t in stage_tiles) else 4
            if cols==stage_cols:return
            stage_cols=cols
            for i,tile in enumerate(stage_tiles):
                tiles.grid_columnconfigure(i,weight=1 if i<cols else 0,uniform='stage' if i<cols else '')
                tile.grid(row=i//cols,column=i%cols,sticky='ew',padx=(0,4),pady=(0,3))
        tiles.bind('<Configure>',arrange_stages)
        arrange_stages()
        row=tk.Frame(outer,bg=BG);row.pack(fill='x',pady=(0,8))
        for label,value,gap in [('All','',4),('In production','Active',10)]:
            ttk.Radiobutton(row,text=label,value=value,variable=selected,style='Desk.Toolbutton').pack(side='left',padx=(0,gap))
        mark(row,'search',16,BG,MUTED).pack(side='left',padx=(0,6))
        box=ttk.Entry(row,textvariable=query,width=22);box.pack(side='left')
        box.bind('<Escape>',lambda _:query.set(''))
        info=caption(row,'',9,INK,BG,family=MONO);info.pack(side='right',padx=6)
        def page_by(delta):
            self.desk_page+=delta;fill()
        next_btn=button(row,'Forward',lambda:page_by(1));next_btn.pack(side='right')
        prev_btn=button(row,'Back',lambda:page_by(-1));prev_btn.pack(side='right',padx=4)
        area=tk.Frame(outer,bg=BG);area.pack(fill='both',expand=True)
        table=ttk.Treeview(area,columns=('episode','project','stage'),show='headings',selectmode='browse',style='Desk.Treeview')
        for col,title,width,minw in [('episode','Episode / draft',340,200),('project','Project / season',240,120),('stage','Stage',100,82)]:
            table.heading(col,text=title);table.column(col,width=width,minwidth=minw,stretch=col!='stage')
        scrollbar=ttk.Scrollbar(area,orient='vertical',command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y');table.pack(side='left',fill='both',expand=True)
        by_id={d['id']:d for d in docs}
        routes={(g['id'],None):name(g) for g in self.groups()}
        routes.update({(g['id'],s['id']):name(g)+' / '+name(s) for g in self.groups() for s in g['seasons']})
        footer=tk.Frame(outer,bg=BG);footer.pack(fill='x',pady=(8,0))
        empty=caption(footer,'',10);empty.pack(side='left')
        def open_row(_=None):
            ids=table.selection()
            if ids:self.open_document(by_id[ids[0]])
        opener=button(footer,'Open',open_row);opener.pack(side='right');opener.state(['disabled'])
        hover_rows(table)
        def open_pointed(e):
            key=table.identify_row(e.y)
            if key:self.open_document(by_id[key])
        table.bind('<Double-1>',open_pointed)
        table.bind('<Control-f>',lambda _:box.focus_set())
        table.bind('<Return>',open_row)
        table.bind('<<TreeviewSelect>>',lambda _:opener.state(['!disabled' if table.selection() else 'disabled']))
        def fill(*_):
            filt=selected.get()
            matches=search_documents(docs,query.get(),'' if filt=='Active' else filt)
            if filt=='Active':matches=[d for d in matches if stage(d) in ACTIVE]
            matches.sort(key=lambda d:d.get('updatedAt',''),reverse=True)
            self.desk_page=max(0,min(self.desk_page,(len(matches)-1)//30))
            a=self.desk_page*30
            table.delete(*table.get_children())
            for d in matches[a:a+30]:
                title='  /  '.join(filter(None,(d.get('code',''),name(d))))
                path=routes.get((d.get('seriesId'),d.get('seasonId')),'Loose draft')
                table.insert('','end',iid=d['id'],values=(title,path,stage(d)))
            info.configure(text=f'{a+1}-{min(a+30,len(matches))} / {len(matches)}' if matches else '0 results')
            empty.configure(text='' if matches else 'No matching episodes or drafts.' if docs else 'Create a project or import a Dark Files workspace from Projects > Library.')
            prev_btn.state(['!disabled' if a else 'disabled'])
            next_btn.state(['!disabled' if a+30<len(matches) else 'disabled'])
        def filter_changed(*_):
            self.desk_stage,self.desk_query=selected.get(),query.get()
            self.desk_page=0;fill()
        selected.trace_add('write',filter_changed);query.trace_add('write',filter_changed)
        fill()

    def idea_inbox(self,outer):
        top=tk.Frame(outer,bg=BG);top.pack(fill='x',pady=(0,8))
        caption(top,'Ideas',27,INK,BG,True).pack(side='left')
        ideas=self.data.setdefault('ideas',[])
        def add():
            value=simpledialog.askstring('New idea','Title',parent=self)
            if value and value.strip():
                item=record(value.strip());ideas.insert(0,item);self.change()
                self.idea_id=item['id'];self.render()
        create_control(top,'New idea',action=add).pack(side='right')
        split=tk.PanedWindow(outer,bg=BG,sashwidth=8);split.pack(fill='both',expand=True)
        left=tk.Frame(split,bg=SURFACE,padx=6,pady=6);right=tk.Frame(split,bg=BG,padx=8)
        split.add(left,minsize=180,width=235);split.add(right,minsize=300,stretch='always')
        listing=tk.Listbox(left,bg=SURFACE,fg=INK,selectbackground=SELECT,selectforeground=INK,bd=0,highlightthickness=1,highlightbackground=BORDER,highlightcolor=INK,exportselection=False,font=(BODY,11))
        sb=ttk.Scrollbar(left,command=listing.yview);sb.pack(side='right',fill='y')
        listing.configure(yscrollcommand=sb.set);listing.pack(fill='both',expand=True)
        live=[i for i in ideas if not i.get('deleted')]
        for item in live:listing.insert('end',name(item))
        def render_idea(_=None):
            for w in right.winfo_children():w.destroy()
            sel=listing.curselection()
            if not sel:
                caption(right,'Capture an idea before it becomes a project.',11).pack(anchor='w');return
            item=live[sel[0]];self.idea_id=item['id']
            caption(right,name(item),20,INK,wraplength=430,justify='left').pack(anchor='w')
            self.textbox(right,'Notes',item.get('description',''),lambda v:self.patch(item,'description',v),6,True)
            act=tk.Frame(right,bg=BG);act.pack(fill='x')
            def project():
                if item.get('seriesId'):
                    g=next((g for g in self.groups() if g['id']==item['seriesId']),None)
                    if g:
                        if g.get('deleted'):self.nav('trash')
                        else:self.nav('project',g['id'])
                        return
                g=record(name(item),seasons=[])
                g['description']=item.get('description','')
                self.groups().append(g);item['seriesId']=g['id'];self.change()
                self.nav('project',g['id'])
            button(act,'Open project' if item.get('seriesId') else 'Create project',project,text_only=True).pack(side='left')
            button(act,'Rename',lambda:self.rename(item),text_only=True).pack(side='left',padx=4)
        listing.bind('<<ListboxSelect>>',render_idea)
        if live:
            index=next((i for i,item in enumerate(live) if item['id']==self.idea_id),0)
            listing.selection_set(index);listing.see(index)
        render_idea()

    def card_rows(self):
        view,_,_,_=self.route;g,s,d=self.get();rows=[]
        groups=self.groups()
        live={x['id']:x for x in groups if not x.get('deleted')}
        if view=='trash':
            rows.extend((x,'Project',None) for x in groups if x.get('deleted'))
            rows.extend((c,'Season',None) for group in live.values() for c in group['seasons'] if c.get('deleted'))
            for row in self.data['documents']:
                parent=live.get(row.get('seriesId'))
                if row.get('deleted') and (not row.get('seriesId') or parent) and (not row.get('seasonId') or any(x['id']==row['seasonId'] and not x.get('deleted') for x in parent['seasons'])):
                    rows.append((row,'Episode' if row.get('seasonId') else 'Draft',None))
            return rows
        if not g:rows.extend((c,'Project',lambda k=c['id']:self.nav('project',k)) for c in live.values())
        if g and not s:rows.extend((c,'Season',lambda k=c['id']:self.nav('season',g['id'],k)) for c in g['seasons'] if not c.get('deleted'))
        for row in self.data['documents']:
            if not row.get('deleted') and row.get('seriesId')==(g['id'] if g else None) and row.get('seasonId')==(s['id'] if s else None):
                rows.append((row,'Episode' if s else 'Draft',lambda d=row:self.nav('draft',d.get('seriesId'),d.get('seasonId'),d['id'])))
        return rows

    def rename(self,row):
        title=simpledialog.askstring('Rename','Title',initialvalue=row['title'],parent=self)
        if title and title.strip():self.patch(row,'title',title.strip());self.render()

    def patch(self,row,key,value):
        if row.get(key,'')!=value:row[key]=value;self.change(row if 'body' in row else None)

    def textbox(self,parent,label,value,changed,height=3,expand=False,font=(BODY,11)):
        if label:caption(parent,label,10).pack(anchor='w',pady=(3,2))
        frame=tk.Frame(parent,bg=FIELD,highlightthickness=1,highlightbackground=INPUT_BORDER);frame.pack(fill='both' if expand else 'x',expand=expand,pady=(0,8))
        t=tk.Text(frame,height=height,bg=FIELD,fg=INK,insertbackground=ACCENT,selectbackground=SELECT,selectforeground=INK,
                  relief='flat',borderwidth=0,padx=12,pady=7,wrap='word',undo=True,font=font)
        if expand:
            sb=ttk.Scrollbar(frame,orient='vertical',command=t.yview);sb.pack(side='right',fill='y');t.configure(yscrollcommand=sb.set)
        t.pack(fill='both',expand=True)
        t.insert('1.0',value);t.edit_reset();t.edit_modified(False)
        def modified(_):
            if t.edit_modified():
                t.edit_modified(False)
                changed(t.get('1.0','end-1c'))
        focus_surface(t,frame)
        t.bind('<<Modified>>',modified)
        t.bind('<Button-3>',lambda _:'break')
        return t

    def editor(self,outer,d):
        top=tk.Frame(outer,bg=BG);top.pack(fill='x')
        caption(top,name(d),23,INK,BG,True,wraplength=max(300,self.winfo_width()-365),justify='left').pack(side='left')
        actions=ttk.Menubutton(top,text='Document')
        menu=popup_menu(actions);actions.configure(menu=menu);actions.pack(side='right',padx=3)
        menu.add_command(label='Formatted preview',command=lambda:open_preview(self,name(d),script(d),d.get('formatting',{})))
        menu.add_command(label='Rename',command=lambda:self.rename(d))
        menu.add_command(label='Export formatted document (HTML)',command=lambda:self.file_out(name(d),html_document(name(d),script(d),d.get('formatting',{}),d.get('description',''),d['notes'],d['sources']),'.html'))
        menu.add_command(label='Export full script (Markdown)',command=lambda:self.file_out(name(d),episode(d)))
        menu.add_command(label='Export narration (TXT)',command=lambda:self.file_out(name(d)+' voiceover',voice(d),'.txt'))
        menu.add_separator();menu.add_command(label='Move to Trash',command=lambda:self.trash(d,'Episode'))
        button(top,'Move to Trash',lambda:self.trash(d,'Episode'),text_only=True).pack(side='right',padx=3)
        steps=tk.Frame(outer,bg=BG);steps.pack(fill='x',pady=(5,7))
        siblings=[doc for doc in live_documents(self.data) if
                  (doc.get('seriesId'),doc.get('seasonId'))==(d.get('seriesId'),d.get('seasonId'))]
        if d in siblings:
            pos=siblings.index(d)
            if pos:button(steps,'Previous episode',lambda:self.open_document(siblings[pos-1]),text_only=True).pack(side='left',padx=(0,5))
            if pos+1<len(siblings):button(steps,'Next episode',lambda:self.open_document(siblings[pos+1]),text_only=True).pack(side='left')
        badge=caption(steps,'',9,ACCENT,BG,family=MONO);badge.pack(side='right')
        def badge_update():badge.configure(text='  /  '.join(filter(None,(d.get('code'),stage(d)))))
        badge_update()
        tabs=ttk.Notebook(outer);tabs.pack(fill='both',expand=True)
        panels={}
        for label in ('Outline','Script','References','Notes','Versions','Details'):
            frame=tk.Frame(tabs,bg=BG,padx=5,pady=8);tabs.add(frame,text=label);panels[label]=frame
        self.textbox(panels['Outline'],'',d.get('description',''),lambda v:(self.patch(d,'description',v),badge_update()),8,True)
        self.textbox(panels['Notes'],'',d['notes'],lambda v:self.patch(d,'notes',v),8,True)
        self.source_tab(panels['References'],d)
        self.version_tab(panels['Versions'],d)
        self.details_tab(panels['Details'],d,badge_update)
        self.script_tab(panels['Script'],d,badge_update)
        tabs.select(self.editor_tab)
        tabs.enable_traversal()
        tabs.bind('<<NotebookTabChanged>>',lambda _:setattr(self,'editor_tab',tabs.index('current')))

    def script_tab(self,left,d,refresh):
        tools=tk.Frame(left,bg=BG);tools.pack(fill='x',pady=(0,5))
        count=caption(tools,'',9,family=MONO);count.pack(side='right')
        def measure():
            words=len(voice(d).split());mins,seconds=divmod(round(words/145*60),60)
            count.configure(text=f'{words} words  /  ~{mins}:{seconds:02d} at 145 wpm')
        measure()
        for title,label in [('Sound','Sound'),('Visuals','Visuals'),('Production note','Notes')]:
            button(tools,title,lambda cue=label:insert(cue)).pack(side='left',padx=(0,4))
        button(tools,'Read aloud view',lambda:open_preview(self,name(d),voice(d),{}),text_only=True).pack(side='left',padx=3)
        def change_body(value,formatting):
            if 'scenes' in d:
                if value==script(d) and formatting==d.get('formatting',{}):return
                snapshot(d,'Before switching to continuous editor');d.pop('scenes')
            if value!=d['body'] or formatting!=d.get('formatting',{}):
                d['body']=value;d['formatting']=formatting;self.change(d)
            measure();refresh()
        editor=ScriptEditor(left,script(d),d.get('formatting',{}),change_body)
        editor.pack(fill='both',expand=True)
        field=editor.text
        def insert(key):
            index=field.index('insert lineend');line=field.get('insert linestart',index)
            cue=('\n\n' if line.strip() else '')+'> '+key+': '
            field.insert(index,cue);field.mark_set('insert',index+'+'+str(len(cue))+'c');field.see('insert');field.focus_set()

    def details_tab(self,target,d,refresh):
        form=tk.Frame(target,bg=SURFACE,padx=15,pady=12,highlightthickness=1,highlightbackground=BORDER)
        form.pack(fill='x')
        form.grid_columnconfigure(1,weight=1)
        stage_var=tk.StringVar(value=stage(d))
        for i,(label,key) in enumerate([('File label','code'),('Stage','status'),('Target date (YYYY-MM-DD)','due'),('Tags','tags')]):
            caption(form,label,10,MUTED,SURFACE).grid(row=i,column=0,sticky='w',padx=(0,12),pady=5)
            if key=='status':
                entry=ttk.Combobox(form,textvariable=stage_var,values=STAGES,state='readonly')
                entry.bind('<<ComboboxSelected>>',lambda _:(self.patch(d,'status',stage_var.get()),refresh()))
            else:
                var=tk.StringVar(value=d.get(key,''))
                entry=ttk.Entry(form,textvariable=var)
                if key=='due':
                    def commit(_,v=var):
                        raw=v.get().strip()
                        try:
                            if raw and date.fromisoformat(raw).isoformat()!=raw:raise ValueError()
                        except ValueError:
                            v.set(d.get('due',''));self.ctx.status('Use YYYY-MM-DD for the target date.',True);return
                        self.patch(d,'due',raw)
                    entry.bind('<FocusOut>',commit);entry.bind('<Return>',commit)
                else:var.trace_add('write',lambda *_,k=key,v=var:(self.patch(d,k,v.get()),refresh()))
            entry.grid(row=i,column=1,sticky='ew',pady=5)

    def source_tab(self,target,d,focus_index=None):
        for w in target.winfo_children():w.destroy()
        area=tk.Frame(target,bg=BG);area.pack(fill='both',expand=True)
        listing=ttk.Treeview(area,columns=('title','kind','check'),show='headings',style='Desk.Treeview',selectmode='browse')
        for col,label,width in [('title','Reference',340),('kind','Type',125),('check','Verification',120)]:
            listing.heading(col,text=label);listing.column(col,width=width,minwidth=90,stretch=col=='title')
        rail=ttk.Scrollbar(area,command=listing.yview);rail.pack(side='right',fill='y')
        listing.configure(yscrollcommand=rail.set);listing.pack(fill='both',expand=True)
        for i,ref in enumerate(d['sources']):
            listing.insert('','end',iid=str(i),values=(ref['title'] or ref['url'] or 'Untitled source',ref.get('type','Other'),ref.get('status','To check')))
        def selected():
            sel=listing.selection()
            return int(sel[0]) if sel else None
        def form(edit=False):
            i=selected()
            if edit and i is None:return
            source=d['sources'][i] if edit else record('',url='',notes='',type='Other',status='To check')
            win=tk.Toplevel(self);win.title('Edit reference' if edit else 'New reference')
            win.transient(self.winfo_toplevel());win.configure(bg=BG);win.minsize(510,350);win.grab_set()
            body=tk.Frame(win,bg=BG,padx=16,pady=12);body.pack(fill='both',expand=True)
            body.grid_columnconfigure(1,weight=1);body.grid_rowconfigure(4,weight=1)
            values={}
            for pos,(key,label,choices,default) in enumerate([
                 ('title','Title',None,''),('url','Public URL',None,''),('type','Type',SOURCE_TYPES,'Other'),
                 ('status','Verification',CHECKS,'To check')]):
                caption(body,label,10).grid(row=pos,column=0,sticky='w',padx=(0,10),pady=3)
                values[key]=tk.StringVar(value=source.get(key,default))
                field=ttk.Combobox(body,textvariable=values[key],values=choices,state='readonly') if choices else ttk.Entry(body,textvariable=values[key])
                field.grid(row=pos,column=1,sticky='ew',pady=3)
                if pos==0:field.focus_set()
            caption(body,'Evidence & limits',10).grid(row=4,column=0,sticky='nw',pady=6)
            notes=tk.Text(body,height=5,wrap='word',bg=FIELD,fg=INK,insertbackground=INK,selectbackground=SELECT,selectforeground=INK,font=(BODY,11),padx=7,pady=7,highlightthickness=1,highlightbackground=INPUT_BORDER,highlightcolor=INK)
            notes.grid(row=4,column=1,sticky='nsew',pady=4);notes.insert('1.0',source['notes'])
            def accept():
                update={k:v.get().strip() for k,v in values.items()}
                if not update['title'] and not update['url']:
                    messagebox.showerror('Missing reference','Enter a title or public URL.',parent=win);return
                if update['url'] and not public_url(update['url']):
                    messagebox.showerror('Invalid URL','Enter a complete HTTP or HTTPS URL.',parent=win);return
                source.update(update,notes=notes.get('1.0','end-1c'))
                if not edit:d['sources'].append(source)
                self.change(d);win.destroy();self.source_tab(target,d)
            bar=tk.Frame(body,bg=BG);bar.grid(row=5,column=1,sticky='e')
            button(bar,'Cancel',win.destroy,text_only=True).pack(side='left',padx=5)
            button(bar,'Save reference',accept,text_only=True).pack(side='left')
            win.bind('<Escape>',lambda _:win.destroy())
        def from_capture():
            try:
                captures = load_captures(self.store.root)
            except (OSError, ValueError) as exc:
                messagebox.showerror('Quick Capture', str(exc), parent=self)
                return
            linked = {ref.get('captureId', '').casefold() for ref in d['sources']}
            active = [row for row in captures if not row.get('deleted', False)]
            available = [row for row in reversed(active) if row['id'].casefold() not in linked]
            if not available:
                text = ('Every active capture is already attached to this draft.' if active
                        else 'No active captures. Save one in Quick Capture or restore one from Trash.')
                messagebox.showinfo('Quick Capture', text, parent=self)
                return
            win = tk.Toplevel(self)
            win.title('Add from Quick Capture')
            win.transient(self.winfo_toplevel())
            win.configure(bg=BG)
            win.minsize(480, 270)
            panel = tk.Frame(win, bg=BG, padx=16, pady=12)
            panel.pack(fill='both', expand=True)
            caption(panel, 'Choose a saved note or link', 11, fg=INK).pack(anchor='w', pady=(0,8))
            results = ttk.Treeview(panel, columns=('title','kind'), show='headings',
                                   style='Desk.Treeview', selectmode='browse', height=7)
            results.heading('title', text='Title')
            results.heading('kind', text='Kind')
            results.column('title', width=340)
            results.column('kind', width=70, stretch=False)
            rail = ttk.Scrollbar(panel, command=results.yview)
            results.configure(yscrollcommand=rail.set)
            rail.pack(side='right', fill='y')
            results.pack(fill='both', expand=True)
            for i, row in enumerate(available):
                results.insert('', 'end', iid=str(i), values=(row['title'], 'Link' if row['url'] else 'Note'))
            def accept(_=None):
                sel = results.selection()
                if not sel:
                    return
                ident = available[int(sel[0])]['id']
                try:
                    with capture_lock(self.store.root):
                        current = next((row for row in load_captures(self.store.root)
                                        if row['id'] == ident and not row.get('deleted', False)), None)
                        added = current is not None and attach_capture(d, current)
                    if current is None:
                        messagebox.showinfo('Quick Capture', 'This capture is no longer active.', parent=win)
                        win.destroy()
                        return
                    if added:
                        self.change(d)
                        self.save()
                except (OSError, ValueError) as exc:
                    messagebox.showerror('Quick Capture', str(exc), parent=win)
                    return
                win.destroy()
                self.source_tab(target, d, len(d['sources'])-1)
            actions = tk.Frame(panel, bg=BG)
            actions.pack(fill='x', pady=(10,0))
            button(actions, 'Add reference', accept, primary=True, text_only=True).pack(side='right')
            button(actions, 'Cancel', win.destroy, text_only=True).pack(side='right', padx=(0,8))
            win.bind('<Escape>', lambda _: win.destroy())
            results.bind('<Return>', accept)
            results.bind('<Double-1>', lambda event: accept() if results.identify_row(event.y) else None)
            results.selection_set('0')
            results.focus('0')
            win.grab_set()
            results.focus_set()
        def from_research():
            def eligible():
                used = linked_research_source_ids(d['sources'])
                captures = {row.get('captureId', '').casefold() for row in d['sources']}
                active_captures = {row['id'].casefold() for row in load_captures(self.store.root)
                                   if not row.get('deleted', False)}
                return {
                    source['id']: (board['title'], source)
                    for board in load_boards(self.store.root) if not board.get('deleted', False)
                    for source in board['sources']
                    if not source.get('deleted', False) and source['id'].casefold() not in used and
                    source_origin_id(source).casefold() not in used and
                    (not source.get('captureId') or
                     (source['captureId'].casefold() in active_captures and
                      source['captureId'].casefold() not in captures))
                }
            try:
                items = eligible()
            except (OSError, ValueError) as exc:
                messagebox.showerror('Research Desk', str(exc), parent=self)
                return
            if not items:
                messagebox.showinfo('Research Desk',
                                    'There are no unattached sources on active research boards.', parent=self)
                return
            win = tk.Toplevel(self)
            win.title('Add from Research Desk')
            win.transient(self.winfo_toplevel())
            win.configure(bg=BG)
            win.minsize(540, 330)
            panel = tk.Frame(win, bg=BG, padx=16, pady=12)
            panel.pack(fill='both', expand=True)
            caption(panel, 'Filter by board, source, author, DOI, or URL', 10, fg=INK).pack(anchor='w')
            query = tk.StringVar()
            search = ttk.Entry(panel, textvariable=query)
            search.pack(fill='x', pady=(3,8))
            caption(panel, 'Use Shift or Ctrl to select multiple sources.', 10).pack(anchor='w', pady=(0,6))
            report = caption(panel, '', 10)
            report.pack(anchor='w', side='bottom')
            actions = tk.Frame(panel, bg=BG)
            actions.pack(fill='x', side='bottom', pady=(8,0))
            pane = tk.Frame(panel, bg=BG)
            pane.pack(fill='both', expand=True)
            table = ttk.Treeview(pane, columns=('source','board'), show='headings',
                                 style='Desk.Treeview', selectmode='extended', height=8)
            for col, title, width in [('source','Source',300), ('board','Board',180)]:
                table.heading(col, text=title)
                table.column(col, width=width, minwidth=100)
            scroll = ttk.Scrollbar(pane, command=table.yview)
            table.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right', fill='y')
            table.pack(fill='both', expand=True)
            def accept(_=None):
                ids = table.selection()
                if not ids:
                    return
                try:
                    with capture_lock(self.store.root), research_lock(self.store.root):
                        current = eligible()
                        missing = any(key not in current for key in ids)
                        added = 0 if missing else attach_research_sources(d, [current[key][1] for key in ids])
                    if missing:
                        messagebox.showinfo('Research Desk', 'One or more selected sources are no longer available.', parent=win)
                        items.clear()
                        items.update(current)
                        filter_rows()
                        return
                    saved = False
                    if added:
                        self.change(d)
                        saved = self.save()
                except (OSError, ValueError) as exc:
                    messagebox.showerror('Research Desk', str(exc), parent=win)
                    return
                win.destroy()
                if added:
                    self.source_tab(target, d, len(d['sources'])-added)
                if saved:
                    noun = 'reference' if added == 1 else 'references'
                    skipped = len(ids)-added
                    detail = f'; skipped {skipped} already linked' if skipped else ''
                    self.ctx.status(f'Added {added} {noun}{detail}.')
            def cancel(_=None):
                win.destroy()
                research_button.focus_set()
            add = button(actions, 'Add selected (0)', accept, primary=True, text_only=True)
            add.pack(side='right')
            button(actions, 'Cancel', cancel, text_only=True).pack(side='right', padx=(0,8))
            def selection(_=None):
                count = len(table.selection())
                add.configure(text=f'Add selected ({count})', state='normal' if count else 'disabled')
            def filter_rows(*_):
                old = table.selection()
                for iid in table.get_children():
                    table.delete(iid)
                term = query.get().strip().casefold()
                for key, (board, source) in items.items():
                    if term in ' '.join((board, source['title'], source['url'], source.get('authors',''), source.get('doi',''), source.get('publisher',''), source.get('date',''))).casefold():
                        table.insert('', 'end', iid=key, values=(source['title'],board))
                surviving = [key for key in old if table.exists(key)]
                if surviving:
                    table.selection_set(*surviving)
                if table.get_children():
                    table.focus(table.get_children()[0])
                report.configure(text=f'{len(table.get_children())} sources shown')
                selection()
            query.trace_add('write', filter_rows)
            table.bind('<<TreeviewSelect>>', selection)
            table.bind('<Return>', accept)
            win.bind('<Escape>', cancel)
            win.protocol('WM_DELETE_WINDOW', cancel)
            filter_rows()
            win.grab_set()
            search.focus_set()
        def remove():
            i=selected()
            if i is not None and messagebox.askyesno('Remove reference','Remove this reference?',parent=self):
                d['sources'].pop(i);self.change(d);self.source_tab(target,d)
        def open_link():
            i=selected()
            if i is not None and public_url(d['sources'][i]['url']):webbrowser.open(d['sources'][i]['url'])
        summary=caption(target,'',10,wraplength=630,justify='left')
        summary.pack(fill='x',pady=(5,3))
        bar=tk.Frame(target,bg=BG);bar.pack(fill='x')
        button(bar,'Add',form).pack(side='left')
        button(bar,'Add from Quick Capture',from_capture,text_only=True).pack(side='left',padx=(5,0))
        research_button = button(bar,'Add from Research Desk',from_research,text_only=True)
        research_button.pack(side='left',padx=(5,0))
        edit_button=button(bar,'Edit',lambda:form(True));edit_button.pack(side='left',padx=4)
        remove_button=button(bar,'Delete',remove);remove_button.pack(side='left')
        open_button=button(bar,'Open source',open_link,text_only=True);open_button.pack(side='right')
        def details(_=None):
            i=selected()
            ref=d['sources'][i] if i is not None else None
            detail = (ref['notes'][:230] or ref['url'][:140]) if ref else ''
            if ref and ref.get('researchSourceId'):
                meta = ' / '.join(ref.get(k,'') for k in ('authors','date','publisher','doi') if ref.get(k))
                detail = ('From Research Desk  /  ' + '  /  '.join(v for v in (meta,detail) if v)).rstrip(' /')
            elif ref and ref.get('captureId'):
                detail = ('From Quick Capture  /  ' + detail).rstrip(' /')
            summary.configure(text=detail)
            for b in (edit_button,remove_button):b.state(['!disabled' if ref else 'disabled'])
            open_button.state(['!disabled' if ref and public_url(ref['url']) else 'disabled'])
        hover_rows(listing)
        listing.bind('<<TreeviewSelect>>',details)
        listing.bind('<Double-1>',lambda e:form(True) if listing.identify_row(e.y) else None)
        listing.bind('<Return>',lambda _:form(True))
        if focus_index is not None and listing.exists(str(focus_index)):
            item = str(focus_index)
            listing.selection_set(item)
            listing.focus(item)
            listing.see(item)
            listing.focus_set()
        details()

    def version_tab(self,target,d):
        for w in target.winfo_children():w.destroy()
        listing=tk.Listbox(target,bg=FIELD,fg=INK,selectbackground=SELECT,selectforeground=INK,bd=0,highlightthickness=1,highlightbackground=BORDER,highlightcolor=INK,exportselection=False)
        listing.pack(fill='both',expand=True,pady=4)
        for version in d['versions']:listing.insert('end',version['label']+'  /  '+version['at'][:10])
        listing.bind('<Button-3>',lambda _:'break')
        def add():
            label=simpledialog.askstring('Save version','Name',parent=self)
            if label and label.strip():snapshot(d,label.strip());self.change(d);self.version_tab(target,d)
        def restore():
            sel=listing.curselection()
            if not sel:return
            v=d['versions'][sel[0]]
            if not messagebox.askyesno('Restore version','Replace the current script? Writing Studio will keep the current script as a version.',parent=self):return
            snapshot(d,'Before restoring '+v['label'])
            d['body']=script(v);d.pop('scenes',None)
            d['formatting']=copy.deepcopy(v.get('formatting',{}))
            self.change(d);self.render()
        bar=tk.Frame(target,bg=BG);bar.pack(fill='x')
        def compare():
            sel=listing.curselection()
            if not sel:return
            current=d['versions'][sel[0]]
            win=tk.Toplevel(self);win.title('Compare versions');win.geometry('900x540')
            win.configure(bg=BG);win.transient(self.winfo_toplevel())
            panes=tk.PanedWindow(win,bg=BG,sashwidth=9);panes.pack(fill='both',expand=True,padx=14,pady=12)
            for title,value in [(current['label'],script(current)),('Current draft',script(d))]:
                frame=tk.Frame(panes,bg=BG);panes.add(frame,minsize=210,width=430,stretch='always')
                txt=self.textbox(frame,title,value,lambda _:None,7,True)
                txt.configure(state='disabled')
            win.bind('<Escape>',lambda _:win.destroy())
        button(bar,'Save version',add).pack(side='left')
        button(bar,'Compare',compare,text_only=True).pack(side='left',padx=4)
        button(bar,'Restore',restore).pack(side='left')
